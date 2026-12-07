"""Детерминированный HTTP-профайлер сайтов российских компаний ($0, SSRF-safe, любой рынок).

Проверяет и записывает в `observations` универсальные сигналы Рунета:
- Доступность, скорость ответа, HTTPS/SSL и мобильный `viewport`
- Яндекс.Метрика, Яндекс.Директ, Пиксель VK Рекламы
- Коллтрекинг и сквозная аналитика (Calltouch, Roistat, CoMagic/UIS, Mango Office)
- Виджеты захвата, онлайн-записи и CRM (Битрикс24, amoCRM, Jivo, Marquiz, Envybox, YCLIENTS, DIKIDI, Bnovo)
- Реальная CMS / платформа сайта (ОДНА, по самым специфичным маркерам HTML, meta generator и HTTP-заголовкам)
- Одностраничный лендинг (`LANDING_PAGE`), давность обновления (`STALE_SITE`), битые ссылки (`BROKEN_LINKS`)
- Наличие онлайн-захвата (`NO_ONLINE_CAPTURE`), мессенджеров (Telegram, WhatsApp, VK, TenChat)
- Развитость структуры разделов (`THIN_SERVICE_STRUCTURE`), год копирайта и ИНН компании
"""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from html import unescape
from urllib.parse import urlparse

import httpx

from friday.firecrawl_client import FirecrawlPage, firecrawl_enabled, firecrawl_prefers_first, scrape_page
from friday.models.company import Company
from friday.public_http import PublicHttpError, SafePublicHttpClient
from friday.state import StateManager

METRIKA_RE = re.compile(r"mc\.yandex\.ru/metrika|ym\(\s*\d{5,10}", re.IGNORECASE)
YANDEX_DIRECT_RE = re.compile(r"yandex_context|yaContextCb|an\.yandex\.ru/system/context", re.IGNORECASE)
VK_PIXEL_RE = re.compile(r"vk\.com/js/api/openapi\.js|VK\.Retargeting|top-fwz1\.mail\.ru", re.IGNORECASE)

CALLTRACKING_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("Calltouch", re.compile(r"calltouch\.ru|mod\.calltouch", re.IGNORECASE)),
    ("Roistat", re.compile(r"cloud\.roistat\.com|roistat_visit", re.IGNORECASE)),
    ("CoMagic/UIS", re.compile(r"comagic\.ru|uiscom\.ru", re.IGNORECASE)),
    ("Mango Office", re.compile(r"widgets\.mango-office\.ru|mangotele\.com", re.IGNORECASE)),
]

CRM_WIDGET_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("Битрикс24", re.compile(r"cdn-ru\.bitrix24\.ru|bitrix24\.ru/b\d+", re.IGNORECASE)),
    ("amoCRM", re.compile(r"amocrm\.ru|amoforms\.ru|gso\.amocrm", re.IGNORECASE)),
    ("Jivo", re.compile(r"code\.jivo\.ru|jivosite\.com", re.IGNORECASE)),
    ("Marquiz", re.compile(r"marquiz\.ru", re.IGNORECASE)),
    ("Envybox", re.compile(r"envybox\.io|callbackkiller", re.IGNORECASE)),
    ("Carrot quest", re.compile(r"carrotquest\.io", re.IGNORECASE)),
    ("Talk-Me", re.compile(r"talk-me\.ru", re.IGNORECASE)),
]

ONLINE_BOOKING_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("YCLIENTS", re.compile(r"yclients\.com", re.IGNORECASE)),
    ("DIKIDI", re.compile(r"dikidi\.net|dikidi\.ru", re.IGNORECASE)),
    ("ПроДокторов / MedFlex", re.compile(r"medflex\.ru|prodoctorov\.ru/widgets", re.IGNORECASE)),
    ("Bnovo / TravelLine", re.compile(r"bnovo\.ru|travelline\.ru", re.IGNORECASE)),
]

# Реальная CMS определяется ОДНОЙ платформой: правила отсортированы по специфичности,
# побеждает правило с наибольшим числом независимых маркеров (HTML + meta generator + заголовки).
# Общие паттерны вида "assets/components/" без привязки к конкретному движку убраны,
# чтобы не плодить ложные срабатывания и не писать в карточку список всех совпавших шаблонов.
CMS_RULES: list[dict] = [
    {
        "name": "Tilda",
        "html": [re.compile(r"tildacdn\.com|tilda\.ws|data-tilda|t-records|tilda-publish", re.IGNORECASE)],
        "headers": [re.compile(r"tilda", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "1С-Битрикс",
        "html": [
            re.compile(r"/bitrix/templates/|/bitrix/js/|/bitrix/modules/|bx-core|bx\.ajax|bitrix24", re.IGNORECASE),
            re.compile(r"BITRIX_SM_|BITRIX_SEF_", re.IGNORECASE),
        ],
        "headers": [re.compile(r"bitrix", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "WordPress",
        "html": [
            re.compile(r"/wp-content/|/wp-includes/|wp-json|wp-admin|wp-login", re.IGNORECASE),
            re.compile(r"wordpress", re.IGNORECASE),
        ],
        "headers": [re.compile(r"wordpress|wp-", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "InSales",
        "html": [re.compile(r"insales\.ru|assets\.insales|insales_theme|shop_id.*insales", re.IGNORECASE)],
        "headers": [re.compile(r"insales", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "OpenCart",
        "html": [re.compile(r"catalog/view/theme/|index\.php\?route=product|oc-shop|opencart", re.IGNORECASE)],
        "headers": [re.compile(r"opencart", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "CS-Cart",
        "html": [re.compile(r"design/themes/|var/cache/misc|cs-cart|storefront.*cs-cart", re.IGNORECASE)],
        "headers": [re.compile(r"cs-cart", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "MODX",
        "html": [re.compile(r"assets/components/mgr|modx|assets/templates/.*modx|modx\.js", re.IGNORECASE)],
        "headers": [re.compile(r"modx", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "Joomla",
        "html": [re.compile(r"/media/jui/|com_content|joomla|tmpl_system", re.IGNORECASE)],
        "headers": [re.compile(r"joomla", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "Drupal",
        "html": [re.compile(r"drupalSettings|/sites/default/files|drupal\.js|drupal\.css", re.IGNORECASE)],
        "headers": [re.compile(r"drupal|x-drupal", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "Ucoz",
        "html": [re.compile(r"ucoz\.ru|uCoz|utg\.js|_utg\.js", re.IGNORECASE)],
        "headers": [re.compile(r"ucoz", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "Wix",
        "html": [re.compile(r"wixstatic\.com|wix\.com|static\.wixstatic|_wix", re.IGNORECASE)],
        "headers": [re.compile(r"wix", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "Shopify",
        "html": [re.compile(r"cdn\.shopify\.com|Shopify\.theme|shopify\.js|myshopify\.com", re.IGNORECASE)],
        "headers": [re.compile(r"shopify", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "Webflow",
        "html": [re.compile(r"webflow\.com|w-webflow-badge|assets\.website-files\.com", re.IGNORECASE)],
        "headers": [re.compile(r"webflow", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "Next.js",
        "html": [re.compile(r"/_next/static/|__NEXT_DATA__", re.IGNORECASE)],
        "headers": [re.compile(r"x-powered-by:\s*next", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "Nuxt",
        "html": [re.compile(r"/_nuxt/|__NUXT__", re.IGNORECASE)],
        "headers": [re.compile(r"x-powered-by:\s*nuxt", re.IGNORECASE)],
        "strong": True,
    },
    {
        "name": "Squarespace",
        "html": [re.compile(r"squarespace\.com|static1\.squarespace|images\.squarespace-cdn", re.IGNORECASE)],
        "headers": [re.compile(r"squarespace", re.IGNORECASE)],
        "strong": True,
    },
]

GENERATOR_META_RE = re.compile(
    r'<meta[^>]+name=["\']generator["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
NAV_BLOCK_RE = re.compile(r"<(?:nav|header)\b[^>]*>(.*?)</(?:nav|header)>", re.IGNORECASE | re.DOTALL)
ANY_YEAR_RE = re.compile(r"\b(20\d{2})\b")
HREF_RE = re.compile(r'<a[^>]+href=["\']([^"\']+)["\']', re.IGNORECASE)
CTA_TEXT_RE = re.compile(
    r"(оставить заявку|заказать звонок|записаться|обратный звонок|отправить заявку|"
    r"получить консультацию|онлайн-запись|рассчитать стоимость|заказать|купить|оформить)",
    re.IGNORECASE,
)

# ── Соответствие законодательству РФ: 152-ФЗ (персональные данные), 149-ФЗ (cookies), КПЭА ──

PRIVACY_POLICY_RE = re.compile(
    r"политик\w*\s+(?:о\s+)?(?:конфиденциальности|обработке\s+персональных|персональных)|"
    r"положение\s+(?:о|об)\s+персональных\s+данных|"
    r"согласие\s+на\s+обработку\s+персональных\s+данных|"
    r"обработка\s+персональных\s+данных|"
    r"href=[\"'][^\"']*(?:privacy|/policy|personal-data|/pd/|soglashenie|soglasie)[^\"']*[\"']",
    re.IGNORECASE,
)
CONSENT_FORM_RE = re.compile(
    r"согласие\s+на\s+обработку\s+персональных\s+данных|"
    r"согласи\w+\s+(?:с|на)\s+обработк\w+|"
    r"даю\s+согласие|даю\s+своё\s+согласие|принимаю\s+(?:условия|политику)|"
    r"ознакомлен\w*\s+с\s+политикой|подтверждаю\s+своё\s+согласие|"
    r"type=[\"']checkbox[\"'][^>]*соглас|соглас[^>]*type=[\"']checkbox[\"']",
    re.IGNORECASE,
)
COOKIE_NOTICE_RE = re.compile(
    r"\bcookie|куки|файл[оаы]?х?\s+cookie|использован\w+\s+cookie|"
    r"cookieconsent|js-cookie|cookie-banner|cookie_banner|cookiePolicy",
    re.IGNORECASE,
)
RISKY_PROMISE_RE = re.compile(
    r"гаранти\w*[^\n.;]{0,60}(?:результат|решение|побед\w*|успех\w*|выигрыш\w*|100\s*%)|"
    r"(?:100\s*%|стопроцент\w*)\s*(?:гаранти\w*|результат|выигрыш\*)|"
    r"верн\w+\s+деньги|деньги\s+(?:не\s+)?верн\w+|"
    r"\d{2,3}\s*%\s*(?:выигран\w*|выигрыш\w*|побед\w*|успешн\w*\s+дел|дел\s+в\s+пользу)|"
    r"(?:выигрыва\w+|побеждаем)\s+(?:в\s+)?(?:\d{2,3}\s*%|все\s+дела|любые\s+дела)",
    re.IGNORECASE,
)

VIEWPORT_RE = re.compile(r'<meta[^>]+name=["\']viewport["\']', re.IGNORECASE)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
META_DESC_RE = re.compile(
    r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
FORM_RE = re.compile(r"<form\b", re.IGNORECASE)

TELEGRAM_LINK_RE = re.compile(
    r"https?://(?:t\.me|telegram\.me)/([a-zA-Z0-9_]{4,32})(?![a-zA-Z0-9_])",
    re.IGNORECASE,
)
WHATSAPP_LINK_RE = re.compile(
    r"https?://(?:wa\.me|api\.whatsapp\.com/send\?phone=)(\+?\d{10,15})",
    re.IGNORECASE,
)
VK_LINK_RE = re.compile(r"https?://(?:m\.)?vk\.com/([a-zA-Z0-9_.-]{3,40})", re.IGNORECASE)
TENCHAT_LINK_RE = re.compile(r"https?://tenchat\.ru/([a-zA-Z0-9_.-]{3,40})", re.IGNORECASE)

RU_PHONE_RE = re.compile(r"(?:\+7|8)[\s\-()]*\d{3}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}")
INN_RE = re.compile(r"ИНН[\s:№\-]*([0-9]{10}(?:[0-9]{2})?)\b", re.IGNORECASE)
COPYRIGHT_YEAR_RE = re.compile(r"(?:©|&copy;|copyright)\s*(?:20\d{2}\s*[-–—]\s*)?(20\d{2})", re.IGNORECASE)
INTERNAL_HREF_RE = re.compile(r'<a[^>]+href=["\'](/[^"\'#?]{2,80})["\']', re.IGNORECASE)

EXCLUDED_TG_HANDLES = {"share", "joinchat", "s", "iv", "proxy", "addstickers"}
EXCLUDED_VK_HANDLES = {"share.php", "widget", "js", "login", "feed", "im"}


def _detect_single_cms(html: str, headers: dict | None = None) -> tuple[str, str, str]:
    """Определяет ОДНУ реальную CMS/платформу сайта.

    Возвращает (cms_name, confidence, evidence): confidence — «высокая» / «средняя» / «низкая».
    Побеждает правило с наибольшим числом независимых маркеров; при равенстве — более специфичное.
    """
    headers_blob = ""
    if headers:
        try:
            headers_blob = " ".join(f"{k}: {v}" for k, v in dict(headers).items())
        except Exception:
            headers_blob = str(headers)

    gen_m = GENERATOR_META_RE.search(html or "")
    generator_text = gen_m.group(1) if gen_m else ""
    haystacks = [html or "", generator_text, headers_blob]

    best: tuple[int, int, str, str, str] | None = None  # (score, strong_flag, name, confidence, evidence)
    for rule in CMS_RULES:
        hits: list[str] = []
        score = 0
        for group_idx, pat in enumerate(rule.get("html", [])):
            if pat.search(haystacks[0]) or (generator_text and pat.search(generator_text)):
                score += 1
                hits.append(f"html:{pat.pattern[:28]}")
        for pat in rule.get("headers", []):
            if headers_blob and pat.search(headers_blob):
                score += 1
                hits.append(f"headers:{pat.pattern[:28]}")
        if score == 0:
            continue
        strong_flag = 1 if rule.get("strong") else 0
        confidence = "высокая" if (score >= 2 or strong_flag) else "средняя"
        evidence = ", ".join(hits[:3])
        candidate = (score, strong_flag, rule["name"], confidence, evidence)
        if best is None or (candidate[0], candidate[1]) > (best[0], best[1]):
            best = candidate

    if best is None:
        return "", "", ""
    return best[2], best[3], best[4]


def _extract_internal_links(html: str, final_url: str, *, cap: int = 12) -> list[str]:
    """Внутренние ссылки главной страницы (абсолютные URL) для проверки на битые."""
    parsed_base = urlparse(final_url or "")
    base_host = (parsed_base.hostname or "").lower().removeprefix("www.")
    base_scheme = parsed_base.scheme or "https"
    seen: list[str] = []
    seen_set: set[str] = set()
    for m in HREF_RE.finditer(html or ""):
        href = (m.group(1) or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:", "data:")):
            continue
        p = urlparse(href)
        if p.scheme in ("http", "https"):
            host = (p.hostname or "").lower().removeprefix("www.")
            if base_host and host != base_host:
                continue
            abs_url = href
        elif href.startswith("/"):
            abs_url = f"{base_scheme}://{parsed_base.netloc}{href}"
        else:
            continue
        abs_url = abs_url.split("#", 1)[0]
        if abs_url in seen_set:
            continue
        if abs_url.lower().endswith((".jpg", ".png", ".svg", ".pdf", ".css", ".js", ".ico", ".woff", ".woff2")):
            continue
        seen_set.add(abs_url)
        seen.append(abs_url)
        if len(seen) >= cap:
            break
    return seen


def inspect_company_html(
    html: str,
    *,
    final_url: str,
    elapsed_ms: float,
    had_https_redirect: bool = True,
    current_year: int | None = None,
    headers: dict | None = None,
) -> dict:
    """Чистая детерминированная функция разбора HTML-страницы любой российской компании."""
    year_now = current_year or datetime.now(timezone.utc).year
    tech_stack: list[str] = []
    observations: list[dict] = []

    if elapsed_ms > 3500:
        observations.append(
            {
                "signal_code": "SLOW_SITE",
                "value_num": round(elapsed_ms, 0),
                "value_text": f"Время ответа главной страницы {int(elapsed_ms)} мс",
                "evidence_url": final_url,
            }
        )

    if not had_https_redirect:
        observations.append(
            {
                "signal_code": "NO_HTTPS_REDIRECT",
                "value_text": "HTTP-версия не перенаправляет на HTTPS",
                "evidence_url": final_url,
            }
        )

    if not VIEWPORT_RE.search(html):
        observations.append(
            {
                "signal_code": "NO_MOBILE_VIEWPORT",
                "value_text": "Отсутствует мета-тег viewport (сайт не адаптирован под смартфоны)",
                "evidence_url": final_url,
            }
        )

    if METRIKA_RE.search(html):
        tech_stack.append("Яндекс.Метрика")
    else:
        observations.append(
            {
                "signal_code": "NO_YANDEX_METRIKA",
                "value_text": "На главной странице не обнаружен счётчик Яндекс.Метрики",
                "evidence_url": final_url,
            }
        )

    if YANDEX_DIRECT_RE.search(html):
        tech_stack.append("Яндекс.Директ")
        observations.append(
            {
                "signal_code": "YANDEX_DIRECT_ACTIVE",
                "value_text": "Обнаружены скрипты рекламной сети Яндекса / Директа",
                "evidence_url": final_url,
            }
        )

    if VK_PIXEL_RE.search(html):
        tech_stack.append("VK Реклама")
        observations.append(
            {
                "signal_code": "VK_PIXEL_ACTIVE",
                "value_text": "Установлен пиксель ретаргетинга VK Рекламы",
                "evidence_url": final_url,
            }
        )

    calltrackers: list[str] = []
    for label, pat in CALLTRACKING_PATTERNS:
        if pat.search(html):
            calltrackers.append(label)
            tech_stack.append(label)
    if calltrackers:
        observations.append(
            {
                "signal_code": "CALLTRACKING_ACTIVE",
                "value_text": ", ".join(calltrackers),
                "evidence_url": final_url,
            }
        )

    crm_widgets: list[str] = []
    for label, pat in CRM_WIDGET_PATTERNS:
        if pat.search(html):
            crm_widgets.append(label)
            tech_stack.append(label)
    if crm_widgets:
        observations.append(
            {
                "signal_code": "CRM_WIDGET_ACTIVE",
                "value_text": ", ".join(crm_widgets),
                "evidence_url": final_url,
            }
        )

    booking_widgets: list[str] = []
    for label, pat in ONLINE_BOOKING_PATTERNS:
        if pat.search(html):
            booking_widgets.append(label)
            tech_stack.append(label)
    if booking_widgets:
        observations.append(
            {
                "signal_code": "ONLINE_BOOKING_ACTIVE",
                "value_text": ", ".join(booking_widgets),
                "evidence_url": final_url,
            }
        )

    # Реальная CMS: только ОДНА платформа с уверенностью, а не список всех совпавших паттернов
    cms_name, cms_confidence, cms_evidence = _detect_single_cms(html, headers)
    if cms_name:
        tech_stack.append(cms_name)
        observations.append(
            {
                "signal_code": "TECH_STACK_RU",
                "value_text": f"{cms_name} (уверенность: {cms_confidence})",
                "evidence_url": final_url,
            }
        )

    telegram = ""
    for m in TELEGRAM_LINK_RE.finditer(html):
        handle = m.group(1)
        if handle.lower() not in EXCLUDED_TG_HANDLES:
            telegram = f"https://t.me/{handle}"
            break

    whatsapp = ""
    wm = WHATSAPP_LINK_RE.search(html)
    if wm:
        whatsapp = f"https://wa.me/{wm.group(1).lstrip('+')}"

    vk = ""
    for m in VK_LINK_RE.finditer(html):
        handle = m.group(1)
        if handle.lower() not in EXCLUDED_VK_HANDLES:
            vk = f"https://vk.com/{handle}"
            break

    tenchat = ""
    tm = TENCHAT_LINK_RE.search(html)
    if tm:
        tenchat = f"https://tenchat.ru/{tm.group(1)}"

    if telegram:
        observations.append(
            {
                "signal_code": "TELEGRAM_PUBLIC",
                "value_text": telegram,
                "evidence_url": final_url,
            }
        )
    if whatsapp:
        observations.append(
            {
                "signal_code": "WHATSAPP_PUBLIC",
                "value_text": whatsapp,
                "evidence_url": final_url,
            }
        )
    if not telegram and not whatsapp and not crm_widgets:
        observations.append(
            {
                "signal_code": "NO_MESSENGER_WIDGET",
                "value_text": "На главной странице нет ссылок на Telegram/WhatsApp и онлайн-чата",
                "evidence_url": final_url,
            }
        )

    has_form = bool(FORM_RE.search(html))
    if not has_form and not crm_widgets and not booking_widgets and not telegram and not whatsapp:
        observations.append(
            {
                "signal_code": "NO_ONLINE_CAPTURE",
                "value_text": "На главной нет форм заявки, квиза, онлайн-чата и кнопок мессенджеров",
                "evidence_url": final_url,
            }
        )

    years = [int(y) for y in COPYRIGHT_YEAR_RE.findall(html) if 2005 <= int(y) <= year_now]
    if years and max(years) <= year_now - 2:
        observations.append(
            {
                "signal_code": "OUTDATED_COPYRIGHT",
                "value_num": float(max(years)),
                "value_text": f"В футере указан устаревший © {max(years)} год",
                "evidence_url": final_url,
            }
        )

    # Проверяем глубину структуры разделов (каталог / услуги / направления)
    unique_paths = {
        m.group(1).rstrip("/").lower()
        for m in INTERNAL_HREF_RE.finditer(html)
        if not m.group(1).lower().endswith((".jpg", ".png", ".svg", ".pdf", ".css", ".js"))
    }
    if len(unique_paths) < 3:
        observations.append(
            {
                "signal_code": "THIN_SERVICE_STRUCTURE",
                "value_num": float(len(unique_paths)),
                "value_text": f"Одностраничная или узкая структура ({len(unique_paths)} внутренних ссылок) без отдельных посадочных под услуги/товары",
                "evidence_url": final_url,
            }
        )

    # Лендинг: одностраничник без меню разделов, но с призывом к действию
    nav_links_count = 0
    for nav_m in NAV_BLOCK_RE.finditer(html):
        nav_links_count += len(re.findall(r"<a\b", nav_m.group(1), re.IGNORECASE))
    has_cta = bool(FORM_RE.search(html) or CTA_TEXT_RE.search(html) or "tel:" in html.lower() or "t.me/" in html.lower())
    is_landing = len(unique_paths) <= 2 and nav_links_count <= 3 and has_cta and len(html) > 1500
    if is_landing:
        observations.append(
            {
                "signal_code": "LANDING_PAGE",
                "value_text": (
                    f"Одностраничный лендинг: {len(unique_paths)} внутренних разделов, "
                    f"{nav_links_count} ссылок в меню, один призыв к действию"
                ),
                "evidence_url": final_url,
            }
        )

    # Давность: последние датированные упоминания на сайте относятся к прошлым годам
    all_years = [int(y) for y in ANY_YEAR_RE.findall(html) if 2005 <= int(y) <= year_now]
    stale_year = max(all_years) if all_years else 0
    if not stale_year and headers:
        try:
            lm = ""
            for hk, hv in dict(headers).items():
                if str(hk).lower() == "last-modified":
                    lm = str(hv)
                    break
            lm_m = re.search(r"\b(20\d{2})\b", lm)
            if lm_m:
                stale_year = int(lm_m.group(1))
        except Exception:
            pass
    if stale_year and stale_year <= year_now - 2:
        observations.append(
            {
                "signal_code": "STALE_SITE",
                "value_num": float(stale_year),
                "value_text": f"Сайт давно не обновлялся: последние даты на сайте относятся к {stale_year} году",
                "evidence_url": final_url,
            }
        )

    internal_links = _extract_internal_links(html, final_url)

    # Соответствие законодательству РФ: 152-ФЗ (ПДн), 149-ФЗ (cookies), КПЭА (гарантии результата)
    has_privacy_policy = bool(PRIVACY_POLICY_RE.search(html))
    if not has_privacy_policy:
        observations.append(
            {
                "signal_code": "NO_PRIVACY_POLICY",
                "value_text": "Политика обработки персональных данных на сайте не найдена (ст. 18.1 152-ФЗ)",
                "evidence_url": final_url,
            }
        )

    if has_form and not CONSENT_FORM_RE.search(html):
        observations.append(
            {
                "signal_code": "NO_CONSENT_ON_FORMS",
                "value_text": "Формы заявок собирают данные без формулировки согласия на обработку ПДн (ст. 6, 9 152-ФЗ)",
                "evidence_url": final_url,
            }
        )

    has_cookie_notice = bool(COOKIE_NOTICE_RE.search(html))
    if not has_cookie_notice:
        observations.append(
            {
                "signal_code": "NO_COOKIE_NOTICE",
                "value_text": "Нет уведомления об обработке cookies (обязательно с 1 сентября 2025, п. 10 ч. 1 ст. 8 149-ФЗ)",
                "evidence_url": final_url,
            }
        )

    risky_m = RISKY_PROMISE_RE.search(html)
    if risky_m:
        frag = re.sub(r"\s+", " ", (risky_m.group(0) or "")).strip()[:140]
        observations.append(
            {
                "signal_code": "RISKY_LEGAL_PROMISES",
                "value_text": f"Гарантии результата на сайте (ст. 17 КПЭА): «{frag}»",
                "evidence_url": final_url,
            }
        )

    title_m = TITLE_RE.search(html)
    title = re.sub(r"\s+", " ", unescape(title_m.group(1))).strip()[:180] if title_m else ""
    desc_m = META_DESC_RE.search(html)
    description = re.sub(r"\s+", " ", unescape(desc_m.group(1))).strip()[:300] if desc_m else ""

    phone_m = RU_PHONE_RE.search(html)
    phone = phone_m.group(0).strip() if phone_m else ""

    inn_m = INN_RE.search(html)
    inn = inn_m.group(1) if inn_m else ""

    return {
        "title": title,
        "description": description,
        "phone": phone,
        "inn": inn,
        "telegram": telegram,
        "whatsapp": whatsapp,
        "vk": vk,
        "tenchat": tenchat,
        "tech_stack": list(dict.fromkeys(tech_stack)),
        "cms": cms_name,
        "cms_confidence": cms_confidence,
        "cms_evidence": cms_evidence,
        "is_landing": is_landing,
        "stale_year": stale_year,
        "internal_links": internal_links,
        "has_privacy_policy": has_privacy_policy,
        "has_cookie_notice": has_cookie_notice,
        "observations": observations,
    }


async def profile_single_company(
    state: StateManager,
    company: Company,
    client: SafePublicHttpClient,
    *,
    run_id: str = "",
) -> dict:
    raw_url = company.website or (f"https://{company.domain}" if company.domain else "")
    if not raw_url:
        await state.mark_profile_checked(company.id)
        return {"company_id": company.id, "ok": False, "reason": "no_url"}

    parsed = urlparse(raw_url if "://" in raw_url else f"https://{raw_url}")
    host = parsed.netloc or parsed.path
    https_url = f"https://{host}"
    http_url = f"http://{host}"

    # Firecrawl (v2 API): JS-рендеринг и чистый HTML для сайтов, которые прямой запрос не осилил.
    # auto: прямой запрос первым, Firecrawl как усиление; always: Firecrawl первым; off: не используем.
    resp: FirecrawlPage | httpx.Response | None = None
    via_firecrawl = False
    elapsed_ms = 0.0
    had_https_redirect = True

    if firecrawl_prefers_first():
        fc_page = await scrape_page(https_url)
        if fc_page and fc_page.status_code < 400:
            resp = fc_page
            via_firecrawl = True
            had_https_redirect = fc_page.url.startswith("https://")

    if resp is None:
        try:
            http_resp = await client.get(http_url)
            had_https_redirect = str(http_resp.url).startswith("https://")
        except PublicHttpError:
            pass

        start = asyncio.get_running_loop().time()
        try:
            resp = await client.get(https_url)
            elapsed_ms = (asyncio.get_running_loop().time() - start) * 1000.0
        except PublicHttpError as https_err:
            err_str = str(https_err).lower()
            if "ssl" in err_str or "certificate" in err_str or "tls" in err_str:
                await state.record_observation(
                    signal_code="SSL_ISSUE",
                    company_id=company.id,
                    collector="profile",
                    value_text=f"Ошибка SSL/HTTPS: {str(https_err)[:140]}",
                    evidence_url=https_url,
                    run_id=run_id,
                )
                try:
                    resp = await client.get(http_url)
                    had_https_redirect = False
                    elapsed_ms = (asyncio.get_running_loop().time() - start) * 1000.0
                except PublicHttpError:
                    resp = None
            else:
                resp = None

        if resp is None:
            # Прямой запрос не прошёл: пробуем Firecrawl (обход блокировок ботов и JS-пустышек)
            fc_page = await scrape_page(https_url)
            if fc_page and fc_page.status_code < 400:
                resp = fc_page
                via_firecrawl = True
                had_https_redirect = fc_page.url.startswith("https://")

        if resp is None:
            await state.record_observation(
                signal_code="SITE_UNREACHABLE",
                company_id=company.id,
                collector="profile",
                value_text="Сайт недоступен по сети",
                evidence_url=https_url,
                run_id=run_id,
            )
            await state.mark_profile_checked(company.id)
            return {"company_id": company.id, "ok": False, "reason": "unreachable"}

        if resp.status_code >= 400:
            fc_page = await scrape_page(https_url)
            if fc_page and fc_page.status_code < 400:
                resp = fc_page
                via_firecrawl = True
            else:
                await state.record_observation(
                    signal_code="SITE_UNREACHABLE",
                    company_id=company.id,
                    collector="profile",
                    value_num=float(resp.status_code),
                    value_text=f"HTTP статус {resp.status_code}",
                    evidence_url=str(resp.url),
                    run_id=run_id,
                )
                await state.mark_profile_checked(company.id)
                return {"company_id": company.id, "ok": False, "reason": f"http_{resp.status_code}"}

    html = resp.text[:350_000]

    # JS-пустышка (SPA без текста в статики): досматриваем через Firecrawl
    if not via_firecrawl and firecrawl_enabled() and len(html) < 2500:
        fc_page = await scrape_page(https_url)
        if fc_page and fc_page.status_code < 400 and len(fc_page.text) > len(html):
            resp = fc_page
            via_firecrawl = True
            html = fc_page.text[:350_000]
    try:
        resp_headers = dict(resp.headers)
    except Exception:
        resp_headers = {}
    info = inspect_company_html(
        html,
        final_url=str(resp.url),
        elapsed_ms=elapsed_ms,
        had_https_redirect=had_https_redirect,
        headers=resp_headers,
    )

    # Проверка битых внутренних ссылок (реальные HTTP-статусы 404/410/5xx)
    broken_urls: list[str] = []
    checked_links = 0
    for link_url in (info.get("internal_links") or [])[:8]:
        checked_links += 1
        try:
            link_resp = await client.get(link_url)
            if link_resp.status_code >= 400:
                broken_urls.append(f"{link_url} (HTTP {link_resp.status_code})")
        except PublicHttpError:
            continue
    if broken_urls:
        broken_count = len(broken_urls)
        code = "BROKEN_LINKS_MANY" if broken_count >= 3 else "BROKEN_LINKS"
        info["observations"].append(
            {
                "signal_code": code,
                "value_num": float(broken_count),
                "value_text": (
                    f"Битые ссылки: {broken_count} из {checked_links} проверенных "
                    f"(например: {broken_urls[0]})"
                ),
                "evidence_url": str(resp.url),
            }
        )

    sig_codes = [o["signal_code"] for o in info["observations"]]
    await state.update_company_profile_fields(
        company.id,
        name=info["title"] if not company.name or "." in company.name else "",
        inn=info["inn"],
        description=info["description"],
        phone=info["phone"],
        telegram=info["telegram"],
        whatsapp=info["whatsapp"],
        vk=info["vk"],
        tenchat=info["tenchat"],
        tech_stack=info["tech_stack"],
        signals=sig_codes,
    )

    recorded = 0
    for obs in info["observations"]:
        oid = await state.record_observation(
            signal_code=obs["signal_code"],
            company_id=company.id,
            collector="profile",
            value_num=obs.get("value_num"),
            value_text=obs.get("value_text", ""),
            evidence_url=obs.get("evidence_url", str(resp.url)),
            run_id=run_id,
        )
        if oid:
            recorded += 1

    return {"company_id": company.id, "ok": True, "observations": recorded}


async def run_profile(
    state: StateManager,
    *,
    limit: int = 50,
    concurrency: int = 8,
    stale_days: int = 90,
) -> dict:
    companies = await state.companies_needing_profile(limit=limit, stale_days=stale_days)
    if not companies:
        return {"checked": 0, "ok": 0, "observations": 0}

    run_id = await state.start_run(
        stage="profile",
        provider="http_ru",
        params={"limit": limit, "count": len(companies)},
    )
    sem = asyncio.Semaphore(max(1, concurrency))
    client = SafePublicHttpClient(timeout=12.0)

    async def _worker(comp: Company) -> dict:
        async with sem:
            return await profile_single_company(state, comp, client, run_id=run_id)

    try:
        results = await asyncio.gather(*(_worker(c) for c in companies))
        ok_count = sum(1 for r in results if r.get("ok"))
        obs_count = sum(int(r.get("observations", 0)) for r in results)
        await state.finish_run(run_id, status="completed", records=ok_count)
        return {"checked": len(results), "ok": ok_count, "observations": obs_count}
    except Exception as exc:
        await state.finish_run(run_id, status="failed", error=str(exc))
        raise
    finally:
        await client.close()
