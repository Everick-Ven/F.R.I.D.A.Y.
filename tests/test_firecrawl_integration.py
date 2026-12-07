"""Тесты интеграции Firecrawl v2 (скрейп страниц и веб-поиск) в конвейер F.R.I.D.A.Y."""

from __future__ import annotations

from friday.public_http import PublicHttpError

from friday.firecrawl_client import (
    FirecrawlPage,
    _is_public_target,
    firecrawl_settings,
    parse_scrape_payload,
    parse_search_payload,
)


class AlwaysFailClient:
    async def get(self, url):
        raise PublicHttpError("network unreachable")


def test_parse_scrape_payload_extracts_html_and_markdown():
    payload = {
        "success": True,
        "data": {
            "markdown": "# Клиника «МедСфера»",
            "html": "<html><body><h1>Клиника «МедСфера»</h1><p>О клинике и врачах</p></body></html>",
            "metadata": {"statusCode": 200, "url": "https://medsfera-test.ru/"},
        },
    }
    page = parse_scrape_payload(payload)
    assert page is not None
    assert "МедСфера" in page.text
    assert page.status_code == 200
    assert page.url == "https://medsfera-test.ru/"
    assert page.via_firecrawl is True

    # HTML предпочтительнее markdown
    assert "<html>" in page.text
    assert page.markdown.startswith("#")

    # Ошибка API и пустые данные безопасно дают None
    assert parse_scrape_payload({"success": False, "error": "Forbidden"}) is None
    assert parse_scrape_payload({"success": True, "data": {"markdown": ""}}) is None
    assert parse_scrape_payload(None) is None
    assert parse_scrape_payload("not a dict") is None


def test_parse_search_payload_extracts_web_results():
    payload_v2 = {
        "success": True,
        "data": {
            "web": [
                {
                    "url": "https://ka-format-test.ru/",
                    "title": "РОКА «Формат» - адвокатские услуги Ростов-на-Дону",
                    "description": "Адвокатское бюро в Ростове-на-Дону",
                    "position": 1,
                },
                {
                    "url": "https://kiap-test.ru/",
                    "title": "Адвокатское бюро «КИАП»",
                    "description": "СПб",
                    "position": 2,
                },
            ],
            "images": [{"url": "https://img.example/1.png"}],
        },
    }
    results = parse_search_payload(payload_v2)
    assert len(results) == 2
    assert results[0]["url"] == "https://ka-format-test.ru/"

    # Совместимость со старым v1-форматом (список под data)
    payload_v1 = {"success": True, "data": [{"url": "https://old-test.ru/", "title": "Старый формат"}]}
    assert len(parse_search_payload(payload_v1)) == 1

    assert parse_search_payload({"success": False}) == []
    assert parse_search_payload(None) == []


def test_firecrawl_settings_from_env(monkeypatch):
    monkeypatch.setenv("FIRECRAWL_API_KEY", "fc-test-123")
    monkeypatch.setenv("FIRECRAWL_API_URL", "http://localhost:3002/")
    monkeypatch.setenv("FIRECRAWL_MODE", "always")
    base, key, mode = firecrawl_settings()
    assert base == "http://localhost:3002"
    assert key == "fc-test-123"
    assert mode == "always"

    # Некорректный режим безопасно приводится к auto
    monkeypatch.setenv("FIRECRAWL_MODE", "bogus")
    assert firecrawl_settings()[2] == "auto"

    monkeypatch.delenv("FIRECRAWL_MODE")
    monkeypatch.delenv("FIRECRAWL_API_KEY")
    monkeypatch.delenv("FIRECRAWL_API_URL")
    base, key, mode = firecrawl_settings()
    assert base == "https://api.firecrawl.dev"
    assert key == ""
    assert mode == "auto"


def test_is_public_target_blocks_internal_hosts():
    assert _is_public_target("https://ka-format.ru/") is True
    assert _is_public_target("https://192.168.1.1/") is True  # публичная схема; IP-фильтр на стороне fetch
    assert _is_public_target("http://localhost:3002") is False
    assert _is_public_target("http://app.local/") is False
    assert _is_public_target("ftp://example.com/") is False
    assert _is_public_target("") is False


async def test_profile_falls_back_to_firecrawl_when_direct_fails(state, monkeypatch):
    """Прямой запрос не прошёл: Firecrawl отдаёт страницу, сигналы записываются."""
    import friday.collectors.profile as profile_mod
    from friday.models.company import Company

    async def _fake_scrape(url, *, formats=("markdown", "html")):
        return FirecrawlPage(
            text=(
                "<html><head><title>Бюро «Феникс»</title>"
                '<meta name="viewport" content="width=device-width" /></head><body>'
                "<h1>Юридическое бюро «Феникс»</h1>"
                "<nav><a href='/about'>О бюро</a> <a href='/team'>Команда</a> <a href='/cases'>Дела</a></nav>"
                "<p>Мы используем cookie для работы сайта.</p>"
                "<a href='/privacy'>Политика конфиденциальности</a>"
                "<p>Ростов-на-Дону, ул. Пушкинская.</p>"
                "</body></html>"
            ),
            url="https://feniks-test.ru/",
            status_code=200,
        )

    monkeypatch.setattr(profile_mod, "scrape_page", _fake_scrape)

    company = Company(id="c-fc", name="Бюро «Феникс»", domain="feniks-test.ru", city="Ростов-на-Дону")
    await state.upsert_company(company)
    company = await state.get_company("c-fc")

    res = await profile_mod.profile_single_company(state, company, AlwaysFailClient(), run_id="r-fc")
    assert res["ok"] is True

    obs = await state.get_observations(company_id="c-fc")
    codes = {o["signal_code"] for o in obs}
    assert "NO_MOBILE_VIEWPORT" not in codes
    assert "THIN_SERVICE_STRUCTURE" not in codes
    assert "NO_COOKIE_NOTICE" not in codes
    assert "SITE_UNREACHABLE" not in codes

    comp_after = await state.get_company("c-fc")
    assert comp_after.profile_checked_at


class FakeRespLike:
    def __init__(self, url, status_code=200, text="", headers=None):
        self.url = url
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}


async def test_profile_direct_success_skips_firecrawl(state, monkeypatch):
    """Когда прямой запрос успешен и страница полная, Firecrawl не тратится (режим auto)."""
    import friday.collectors.profile as profile_mod
    from friday.models.company import Company

    calls = {"firecrawl": 0}

    async def _fake_scrape(url, *, formats=("markdown", "html")):
        calls["firecrawl"] += 1
        return None

    monkeypatch.setattr(profile_mod, "scrape_page", _fake_scrape)
    monkeypatch.setenv("FIRECRAWL_MODE", "off")

    html = (
        "<html><head><meta name='viewport' content='width=device-width' /><title>Бюро «Квант»</title></head>"
        "<body><h1>Бюро «Квант»</h1>"
        "<nav><a href='/s1'>Услуга 1</a> <a href='/s2'>Услуга 2</a> <a href='/s3'>Услуга 3</a></nav>"
        "<p>Мы используем cookie для корректной работы сайта и соблюдаем требования законодательства.</p>"
        "<p>Адрес: Москва, ул. Тверская, д. 1. Реквизиты и лицензии бюро, полный перечень услуг.</p>"
        "<p>" + ("Факт работы бюро. " * 60) + "</p>"
        "</body></html>"
    )
    routes = {
        "https://kvant-test.ru": FakeRespLike("https://kvant-test.ru/", status_code=200, text=html),
        "https://kvant-test.ru/": FakeRespLike("https://kvant-test.ru/", status_code=200, text=html),
        "http://kvant-test.ru": FakeRespLike("https://kvant-test.ru/", status_code=200, text=html),
    }

    class RoutesClient:
        def __init__(self, routes):
            self.routes = routes

        async def get(self, url):
            r = self.routes.get(url)
            if r is None:
                raise PublicHttpError("no route")
            return r

    company = Company(id="c-kv", name="Бюро «Квант»", domain="kvant-test.ru", city="Москва")
    await state.upsert_company(company)
    company = await state.get_company("c-kv")

    client = RoutesClient(routes)
    res = await profile_mod.profile_single_company(state, company, client, run_id="r-kv")
    assert res["ok"] is True
    assert calls["firecrawl"] == 0


async def test_discover_firecrawl_parses_results_and_persists(state, monkeypatch):
    """discover_firecrawl превращает v2 /search результаты в компании в базе."""
    import friday.collectors.discover as discover_mod

    results = [
        {
            "url": "https://buro-a-test.ru/",
            "title": "Адвокатское бюро «Аргумент» — официальный сайт",
            "description": "Адвокаты Ростова-на-Дону",
        },
        {
            "url": "https://buro-b-test.ru/kollegiya",
            "title": "Коллегия адвокатов «Кредо»",
            "description": "СПб",
        },
        {"url": "https://zoon.ru/junk", "title": "Junk aggregator card"},  # мусорный домен отсеется
    ]

    async def _fake_search(query, *, limit=10):
        return results

    monkeypatch.setattr(discover_mod, "search_web", _fake_search)

    items = await discover_mod.discover_firecrawl("адвокатское бюро", "Ростов-на-Дону", limit=10)
    assert len(items) == 2
    assert {it.website for it in items} == {"https://buro-a-test.ru", "https://buro-b-test.ru"}
    assert items[0].source == "firecrawl"
    assert "официальный сайт" not in items[0].name.lower()

    stats = await discover_mod.persist_discovered_items(
        state,
        [(it, None) for it in items],
        run_id="",
    )
    assert stats["inserted_companies"] == 2
