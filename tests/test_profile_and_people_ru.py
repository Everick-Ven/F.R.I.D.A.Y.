"""Тесты профайлера стека Рунета и извлечения русских ФИО/ЛПР для любой ниши."""

from __future__ import annotations

from friday.collectors.people import extract_people_from_html
from friday.collectors.profile import inspect_company_html
from friday.models.company import Company


def test_inspect_company_html_detects_ru_marketing_crm_and_booking_stack():
    html = """
    <html>
      <head><title>Сеть клиник «МедСфера»</title></head>
      <body>
        <script src="https://an.yandex.ru/system/context.js"></script>
        <script>VK.Retargeting.Init("VK-RTRG-123");</script>
        <script src="https://mod.calltouch.ru/init.js"></script>
        <script src="https://w123.yclients.com/widgetJS"></script>
        <link href="/bitrix/templates/med/styles.css" rel="stylesheet" />
        <a href="https://t.me/medsfera_clinic">Telegram</a>
        <p>ООО «МедСфера», ИНН 7714998877, тел. +7 (495) 900-12-34</p>
        <footer>© 2021 ООО МедСфера</footer>
      </body>
    </html>
    """
    info = inspect_company_html(
        html,
        final_url="https://medsfera-test.ru/",
        elapsed_ms=4100.0,
        had_https_redirect=False,
        current_year=2026,
    )
    codes = {o["signal_code"] for o in info["observations"]}
    assert "SLOW_SITE" in codes
    assert "NO_HTTPS_REDIRECT" in codes
    assert "NO_MOBILE_VIEWPORT" in codes
    assert "NO_YANDEX_METRIKA" in codes
    assert "YANDEX_DIRECT_ACTIVE" in codes
    assert "VK_PIXEL_ACTIVE" in codes
    assert "CALLTRACKING_ACTIVE" in codes
    assert "ONLINE_BOOKING_ACTIVE" in codes
    assert "TECH_STACK_RU" in codes
    assert "TELEGRAM_PUBLIC" in codes
    assert "OUTDATED_COPYRIGHT" in codes
    assert "THIN_SERVICE_STRUCTURE" in codes
    assert info["inn"] == "7714998877"
    assert "1С-Битрикс" in info["tech_stack"]
    assert "YCLIENTS" in info["tech_stack"]
    assert "Calltouch" in info["tech_stack"]


def test_inspect_company_html_detects_no_online_capture():
    html = "<html><head><meta name='viewport' content='width=device-width'></head><body><h1>Завод деталей</h1></body></html>"
    info = inspect_company_html(html, final_url="https://zavod.ru/", elapsed_ms=300.0)
    codes = {o["signal_code"] for o in info["observations"]}
    assert "NO_ONLINE_CAPTURE" in codes
    assert "NO_MESSENGER_WIDGET" in codes


def test_inspect_company_html_detects_single_real_cms_not_list():
    """CMS/Платформа: реальная ОДНА платформа, а не список всех совпавших паттернов."""
    html = """
    <html>
      <head><title>Клиника «Здоровье»</title></head>
      <body>
        <script src="https://static.tildacdn.com/js/tilda.js"></script>
        <div class="t-records"></div>
        <link href="/wp-content/themes/main/style.css" rel="stylesheet" />
        <p>О клинике и врачей</p>
      </body>
    </html>
    """
    info = inspect_company_html(html, final_url="https://zdorovie-test.ru/", elapsed_ms=120.0, current_year=2026)
    codes = {o["signal_code"] for o in info["observations"]}
    assert "TECH_STACK_RU" in codes
    # В стеке ровно одна CMS, а не WordPress + Tilda вместе
    cms_names = {s for s in info["tech_stack"] if s in ("Tilda", "WordPress", "1С-Битрикс", "MODX", "Next.js")}
    assert len(cms_names) == 1
    assert cms_names == {"Tilda"}
    # В наблюдении тоже одна платформа
    tech_obs = [o for o in info["observations"] if o["signal_code"] == "TECH_STACK_RU"]
    assert len(tech_obs) == 1
    assert "Tilda" in tech_obs[0]["value_text"]
    assert "WordPress" not in tech_obs[0]["value_text"]
    assert info["cms"] == "Tilda"
    assert info["cms_confidence"]


def test_inspect_company_html_flags_landing_and_stale_site():
    """Новые критерии: одностраничный лендинг + сайт давно не обновлялся."""
    body_blocks = "".join(
        f"<p>Блок {i}: описание услуг клиники, оборудование и специализации врачей категории {i}.</p>"
        for i in range(14)
    )
    html = f"""
    <html>
      <head>
        <meta name="viewport" content="width=device-width" />
        <title>Лендинг «Стоматология Улыбка»</title>
      </head>
      <body>
        <nav><a href="/about">О нас</a> <a href="/prices">Цены</a> <a href="#cta">Записаться</a></nav>
        <h1>Стоматология «Улыбка» — лечение без боли</h1>
        {body_blocks}
        <form action="/lead" method="post"><input name="phone" /><button type="submit">Оставить заявку</button></form>
        <p>Новости: <a href="/about">подробнее</a></p>
        <footer>© 2022 Стоматология Улыбка</footer>
      </body>
    </html>
    """
    info = inspect_company_html(html, final_url="https://ulibka-test.ru/", elapsed_ms=150.0, current_year=2026)
    codes = {o["signal_code"] for o in info["observations"]}
    assert "LANDING_PAGE" in codes
    landing_obs = [o for o in info["observations"] if o["signal_code"] == "LANDING_PAGE"][0]
    assert "лендинг" in landing_obs["value_text"].lower()
    assert "STALE_SITE" in codes
    stale_obs = [o for o in info["observations"] if o["signal_code"] == "STALE_SITE"][0]
    assert stale_obs["value_num"] == 2022.0
    assert "2022" in stale_obs["value_text"]
    assert info["is_landing"] is True
    assert info["stale_year"] == 2022
    # Свежий многостраничный сайт не должен помечаться как лендинг или устаревший
    fresh_html = html.replace("© 2022", "© 2026") + "".join(
        f'<p>Раздел {i}: <a href="/service{i}">услуга {i}</a></p>' for i in range(10)
    )
    info2 = inspect_company_html(fresh_html, final_url="https://ulibka-test.ru/", elapsed_ms=150.0, current_year=2026)
    codes2 = {o["signal_code"] for o in info2["observations"]}
    assert "STALE_SITE" not in codes2
    assert "LANDING_PAGE" not in codes2


def test_extract_internal_links_absolute_and_filtered():
    from friday.collectors.profile import _extract_internal_links

    html = """
    <html><body>
      <a href="/about">О нас</a>
      <a href="/team/team.html">Команда</a>
      <a href="https://outsourcing-ads.ru/banner">Реклама</a>
      <a href="mailto:info@firm.ru">Почта</a>
      <a href="tel:+74951112233">Телефон</a>
      <a href="/docs/presentation.pdf">Презентация</a>
      <a href="/about">Дубль</a>
      <a href="#top">Наверх</a>
    </body></html>
    """
    links = _extract_internal_links(html, "https://firm-test.ru/", cap=12)
    assert "https://firm-test.ru/about" in links
    assert "https://firm-test.ru/team/team.html" in links
    # Внешние, mailto/tel, файлы и дубли отфильтрованы
    assert all("outsourcing-ads.ru" not in u for u in links)
    assert all(not u.endswith(".pdf") for u in links)
    assert len(links) == len(set(links))
    assert len(links) == 2


def _make_fake_client(routes: dict):
    from friday.public_http import PublicHttpError

    class FakeResp:
        def __init__(self, url, status_code=200, text="", headers=None):
            self.url = url
            self.status_code = status_code
            self.text = text
            self.headers = headers or {}

    class FakeClient:
        async def get(self, url):
            r = routes.get(url)
            if r is None:
                raise PublicHttpError("connection refused")
            return r

    return FakeClient()


async def test_profile_single_company_flags_broken_links(state):
    """Битые внутренние ссылки: реальная HTTP-проверка, 3+ ошибок → BROKEN_LINKS_MANY."""
    from friday.collectors.profile import profile_single_company
    from friday.models.company import Company

    html = """
    <html>
      <head><meta name="viewport" content="width=device-width" /><title>Бюро «Право и Дело»</title></head>
      <body>
        <h1>Юридическое бюро</h1>
        <nav><a href="/about">О бюро</a> <a href="/team">Команда</a> <a href="/prices">Цены</a></nav>
        <p>Арбитраж, банкротство, споры</p>
        <footer>© 2026 Бюро Право и Дело</footer>
      </body>
    </html>
    """
    base = "https://pravo-delo-test.ru"
    routes = {
        "http://pravo-delo-test.ru": FakeRespLike(f"{base}/", status_code=200, text=html),
        base: FakeRespLike(f"{base}/", status_code=200, text=html),
        f"{base}/": FakeRespLike(f"{base}/", status_code=200, text=html),
        f"{base}/about": FakeRespLike(f"{base}/about", status_code=404, text="404"),
        f"{base}/team": FakeRespLike(f"{base}/team", status_code=404, text="404"),
        f"{base}/prices": FakeRespLike(f"{base}/prices", status_code=404, text="404"),
    }
    company = Company(id="c-brk", name="Бюро «Право и Дело»", domain="pravo-delo-test.ru", city="Москва")
    await state.upsert_company(company)
    company = await state.get_company("c-brk")

    client = _make_fake_client(routes)
    res = await profile_single_company(state, company, client, run_id="r1")
    assert res["ok"] is True

    obs = await state.get_observations(company_id="c-brk")
    codes = {o["signal_code"] for o in obs}
    assert "BROKEN_LINKS_MANY" in codes
    many = [o for o in obs if o["signal_code"] == "BROKEN_LINKS_MANY"][0]
    assert "404" in many["value_text"]
    assert "3" in many["value_text"]

    comp_after = await state.get_company("c-brk")
    # CMS не найдена в этом HTML — стек пуст, а не список гипотез
    assert comp_after.tech_stack == []


class FakeRespLike:
    def __init__(self, url, status_code=200, text="", headers=None):
        self.url = url
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}


def test_extract_people_from_html_across_russian_niches():
    comp = Company(id="c1", name="ТД СпецПоставка", industry="Дистрибуция", city="Новосибирск")
    html = """
    <html><body>
      <h2>Руководство компании</h2>
      <div class="person">
        Коммерческий директор — Соколов Артём Сергеевич.
        Прямая почта: sokolov@spec-postavka.ru, общая: info@spec-postavka.ru
      </div>
      <div class="person">
        Директор по закупкам — Захарова Наталья Игоревна.
        Почта: zakharova@spec-postavka.ru
      </div>
      <footer>Реквизиты: ИП Белов Денис Олегович</footer>
    </body></html>
    """
    people = extract_people_from_html(
        html,
        page_url="https://spec-postavka.ru/about",
        company=comp,
        custom_titles=["директор по закупкам", "коммерческий директор"],
    )
    assert len(people) == 3
    names = {p.full_name for p in people}
    assert "Соколов Артём Сергеевич" in names
    assert "Захарова Наталья Игоревна" in names
    assert "Белов Денис Олегович" in names
    # Проверяем, что не назначили общую почту info@ при наличии персональных
    emails = {p.email for p in people if p.email}
    assert "info@spec-postavka.ru" not in emails
