"""Клиент Firecrawl v2 API — рендеринг страниц и веб-поиск для конвейера F.R.I.D.A.Y.

Firecrawl (github.com/firecrawl/firecrawl, AGPL-3.0) подключается как внешний сервис,
а не как код в репозитории: лицензионных обязательств на наш код это не накладывает.

Режимы (env `FIRECRAWL_MODE`):
- `auto`   (по умолчанию) — прямой запрос сайта сначала, Firecrawl как усиление:
            когда сайт отдал «JS-пустышку» или недоступен, а также как догоняющий
            поиск в `discover`, если дешёвых источников мало.
- `always` — Firecrawl идёт первым (для сайтов с тяжёлым JavaScript).
- `off`    — не использовать вовсе.

Ключ (env `FIRECRAWL_API_KEY`) необязателен: у Firecrawl есть keyless-уровень
(лимит по IP в сутки), а с ключом — выше лимиты и 1000 кредитов/мес бесплатно.
Self-host: `FIRECRAWL_API_URL` можно направить на собственный инстанс
(docker-compose или бинарник `firecrawl-local`, который отдаёт тот же v2 API на localhost).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx

from friday.gate import normalize_domain_idna

FIRECRAWL_DEFAULT_BASE_URL = "https://api.firecrawl.dev"


@dataclass
class FirecrawlPage:
    """Страница, полученная через Firecrawl: совместима по атрибутам с httpx.Response."""

    text: str
    url: str
    status_code: int = 200
    headers: dict = field(default_factory=dict)
    markdown: str = ""
    via_firecrawl: bool = True


def firecrawl_settings() -> tuple[str, str, str]:
    """(base_url, api_key, mode) из окружения. mode: auto | always | off."""
    base_url = (os.getenv("FIRECRAWL_API_URL") or FIRECRAWL_DEFAULT_BASE_URL).strip().rstrip("/")
    api_key = (os.getenv("FIRECRAWL_API_KEY") or "").strip()
    mode = (os.getenv("FIRECRAWL_MODE") or "auto").strip().lower()
    if mode not in ("auto", "always", "off"):
        mode = "auto"
    return base_url, api_key, mode


def firecrawl_enabled() -> bool:
    return firecrawl_settings()[2] != "off"


def firecrawl_prefers_first() -> bool:
    return firecrawl_settings()[2] == "always"


def _is_public_target(url: str) -> bool:
    """Лёгкая проверка цели перед отправкой её во внешний сервис (без SSRF-сюрпризов)."""
    try:
        p = urlparse(url if "://" in url else f"https://{url}")
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    if p.scheme not in ("http", "https") or not host:
        return False
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
        return False
    if not "." in host and host != "localhost":
        return False
    return True


def _auth_headers(api_key: str) -> dict:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def parse_scrape_payload(payload: dict) -> FirecrawlPage | None:
    """Извлекает страницу из ответа POST /v2/scrape (html предпочтительнее markdown)."""
    if not isinstance(payload, dict) or payload.get("success") is not True:
        return None
    data = payload.get("data") or {}
    if not isinstance(data, dict):
        return None
    html = (data.get("html") or "").strip()
    markdown = (data.get("markdown") or "").strip()
    body = html or markdown
    if not body:
        return None
    meta = data.get("metadata") or {}
    status = int(meta.get("statusCode") or 200)
    url = (meta.get("url") or meta.get("sourceURL") or "").strip()
    return FirecrawlPage(text=body, url=url, status_code=status, markdown=markdown)


def parse_search_payload(payload: dict) -> list[dict]:
    """Извлекает веб-результаты из ответа POST /v2/search."""
    if not isinstance(payload, dict) or payload.get("success") is not True:
        return []
    data = payload.get("data") or {}
    if isinstance(data, list):  # совместимость со старым v1-форматом
        return [x for x in data if isinstance(x, dict)]
    web = data.get("web") or []
    return [x for x in web if isinstance(x, dict)]


async def scrape_page(url: str, *, formats: tuple[str, ...] = ("markdown", "html")) -> FirecrawlPage | None:
    """Получить страницу через Firecrawl (с JS-рендерингом). None при любом сбое."""
    if not firecrawl_enabled() or not _is_public_target(url):
        return None
    base_url, api_key, _mode = firecrawl_settings()
    body = {"url": url, "formats": list(formats)}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=8.0), trust_env=False) as client:
            resp = await client.post(f"{base_url}/v2/scrape", json=body, headers=_auth_headers(api_key))
        if resp.status_code >= 400:
            return None
        return parse_scrape_payload(resp.json())
    except (httpx.HTTPError, ValueError, OSError):
        return None


async def search_web(query: str, *, limit: int = 10) -> list[dict]:
    """Веб-поиск Firecrawl: [{"url", "title", "description"}]. Пустой список при сбое."""
    if not firecrawl_enabled() or not (query or "").strip():
        return []
    base_url, api_key, _mode = firecrawl_settings()
    body = {"query": query[:400], "limit": max(1, min(int(limit), 50))}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=8.0), trust_env=False) as client:
            resp = await client.post(f"{base_url}/v2/search", json=body, headers=_auth_headers(api_key))
        if resp.status_code >= 400:
            return []
        return parse_search_payload(resp.json())
    except (httpx.HTTPError, ValueError, OSError):
        return []
