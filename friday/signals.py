"""Универсальный каталог сигналов F.R.I.D.A.Y. для любой ниши российского рынка (36 сигналов).

Архитектурный принцип:
- Каждый собранный факт записывается строкой в `observations` с уровнем уверенности и `evidence_url`.
- Триггер `trg_observations_signal_known` в SQLite защищает от незарегистрированных кодов.
- В сбор идут только сигналы, имеющие статус `confirmed`.
"""

from __future__ import annotations

SIGNAL_CATALOG: list[dict] = [
    # ── DISCOVERY: HeadHunter (hh.ru), Яндекс Поиск, 2ГИС, Яндекс Карты ──
    {
        "code": "HH_HIRING_ROLE",
        "label": "Активная вакансия на HeadHunter (hh.ru)",
        "description": (
            "Компания прямо сейчас ищет сотрудника на сигнальную роль (`icp.hiring_signals`) на hh.ru — "
            "сильнейший признак роста и готовности инвестировать в B2B-решения."
        ),
        "category": "discovery",
        "value_type": "text",
        "collector": "hh_ru",
        "cost_note": "бесплатно (публичный API api.hh.ru без ключа)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "HH_OPEN_ROLES",
        "label": "Количество открытых вакансий компании на hh.ru",
        "description": "Общее число активных вакансий работодателя на hh.ru — индикатор масштаба и бюджета.",
        "category": "discovery",
        "value_type": "num",
        "collector": "hh_ru",
        "cost_note": "бесплатно (api.hh.ru)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "YANDEX_PAGE2_RANK",
        "label": "Позиция 11–30 в органике Яндекса (2–3 страница)",
        "description": "Сайт компании уже вложился в контент, но застрял в шаге от первой страницы Яндекса.",
        "category": "discovery",
        "value_type": "num",
        "collector": "yandex_search",
        "cost_note": "платно через Yandex Search API (~0.1–0.5 ₽ за запрос)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "TWOGIS_RATING",
        "label": "Рейтинг компании в 2ГИС",
        "description": "Средний рейтинг филиала или организации в справочнике 2ГИС.",
        "category": "discovery",
        "value_type": "num",
        "collector": "twogis",
        "cost_note": "включено в запрос 2ГИС / импорт",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "TWOGIS_REVIEWS",
        "label": "Количество отзывов в 2ГИС",
        "description": "Число отзывов в карточке 2ГИС.",
        "category": "discovery",
        "value_type": "num",
        "collector": "twogis",
        "cost_note": "включено в запрос 2ГИС / импорт",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "YANDEX_MAPS_RATING",
        "label": "Рейтинг организации в Яндекс Картах",
        "description": "Средняя оценка организации в Яндекс Картах.",
        "category": "discovery",
        "value_type": "num",
        "collector": "yandex_maps",
        "cost_note": "включено в запрос Яндекс Карт / импорт",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "LOW_MAP_RATING",
        "label": "Просадка рейтинга в геосервисах (< 4.3)",
        "description": "Оценка в 2ГИС или Яндекс Картах ниже 4.3 — потеря горячих локальных клиентов.",
        "category": "discovery",
        "value_type": "num",
        "collector": "twogis",
        "cost_note": "бесплатно (расчёт по карточке)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "NO_WEBSITE_ON_MAP",
        "label": "В карточке геосервиса отсутствует сайт",
        "description": "В карточке 2ГИС, Яндекс Карт или OpenStreetMap не привязан сайт организации.",
        "category": "discovery",
        "value_type": "text",
        "collector": "discover",
        "cost_note": "бесплатно (из карточки организации)",
        "is_free": True,
        "confidence_floor": 0.0,
    },

    # ── PROFILE: разбор сайта российской компании ($0 HTTP без расхода токенов) ──
    {
        "code": "NO_YANDEX_METRIKA",
        "label": "Не установлен счётчик Яндекс.Метрики",
        "description": "На главной странице не найден код Яндекс.Метрики — бизнес не измеряет конверсию сайта.",
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "YANDEX_DIRECT_ACTIVE",
        "label": "Активная реклама в Яндекс.Директе / РСЯ",
        "description": "На сайте обнаружены скрипты рекламной экосистемы Яндекса — компания уже тратит бюджет на трафик.",
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "VK_PIXEL_ACTIVE",
        "label": "Установлен пиксель VK Рекламы",
        "description": "Компания использует таргетированную рекламу и ретаргетинг ВКонтакте / VK Рекламы.",
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "CALLTRACKING_ACTIVE",
        "label": "Подключён коллтрекинг / сквозная аналитика (Calltouch, Roistat, UIS, Mango)",
        "description": "Признак зрелого отдела маркетинга и продаж с измеримым потоком обращений.",
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "CRM_WIDGET_ACTIVE",
        "label": "Установлен виджет CRM / чата / квиза (Битрикс24, amoCRM, Jivo, Marquiz, Envybox)",
        "description": "Показывает текущий стек захвата и обработки лидов на сайте.",
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "ONLINE_BOOKING_ACTIVE",
        "label": "Виджет онлайн-записи / бронирования (YCLIENTS, DIKIDI, MedFlex, Bnovo)",
        "description": "Характерный маркер сферы услуг, медицины, бьюти и гостеприимства.",
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "TECH_STACK_RU",
        "label": "Реальная CMS / платформа сайта (одна, по маркерам HTML и заголовкам)",
        "description": (
            "Одна достоверная платформа сайта клиента (Tilda, 1С-Битрикс, WordPress, MODX, InSales, OpenCart и др.), "
            "определённая по наиболее специфичным маркерам и HTTP-заголовкам, а не список всех совпавших паттернов."
        ),
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы + HTTP-заголовки)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "LANDING_PAGE",
        "label": "Сайт является лендингом (одностраничник)",
        "description": (
            "Главная страница собрана как одностраничный лендинг: нет меню разделов и отдельных посадочных "
            "под услуги/товары, весь контент на одной странице с одним призывом к действию."
        ),
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (структура HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "STALE_SITE",
        "label": "Сайт давно не обновлялся (нет свежих дат и новостей)",
        "description": (
            "Последние датированные упоминания на сайте (копирайт, новости, даты) относятся к прошлым годам — "
            "сайтом давно не занимались, контент устарел."
        ),
        "category": "profile",
        "value_type": "num",
        "collector": "profile",
        "cost_note": "бесплатно (даты в HTML + заголовок Last-Modified)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "BROKEN_LINKS",
        "label": "На сайте обнаружены битые ссылки (404/410)",
        "description": "Проверка внутренних ссылок главной страницы выявила страницы с ошибкой 404/410.",
        "category": "profile",
        "value_type": "num",
        "collector": "profile",
        "cost_note": "бесплатно (HTTP-проверка внутренних ссылок)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "BROKEN_LINKS_MANY",
        "label": "Много битых ссылок (3 и более страниц с ошибкой 404/410)",
        "description": "Сайт запущен: массово битые внутренние ссылки, разделы ведут в ошибку.",
        "category": "profile",
        "value_type": "num",
        "collector": "profile",
        "cost_note": "бесплатно (HTTP-проверка внутренних ссылок)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "NO_PRIVACY_POLICY",
        "label": "Нет политики обработки персональных данных (152-ФЗ)",
        "description": (
            "На сайте не найдена политика обработки персональных данных, что нарушает ст. 18.1 152-ФЗ "
            "и создаёт риск претензий Роскомнадзора."
        ),
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "NO_CONSENT_ON_FORMS",
        "label": "Формы собирают данные без согласия на обработку ПДн (152-ФЗ)",
        "description": (
            "На сайте есть формы захвата заявок, но нигде нет формулировки согласия на обработку "
            "персональных данных (ст. 6 и 9 152-ФЗ)."
        ),
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "NO_COOKIE_NOTICE",
        "label": "Нет уведомления об обработке cookies (149-ФЗ, с 01.09.2025)",
        "description": (
            "На сайте нет уведомления об использовании cookies и информировании пользователя, "
            "требование действует с 1 сентября 2025 года (п. 10 ч. 1 ст. 8 149-ФЗ)."
        ),
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "RISKY_LEGAL_PROMISES",
        "label": "Гарантии результата на сайте (риск по ст. 17 КПЭА)",
        "description": (
            "На сайте найдены обещания гарантированного результата или процента выигранных дел, "
            "что нарушает ст. 17 Кодекса профессиональной этики адвоката."
        ),
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "NO_ONLINE_CAPTURE",
        "label": "Нет онлайн-захвата заявок (форм, квиза, чата и кнопок мессенджеров)",
        "description": "Клиентам приходится только звонить вручную — нерабочие часы и мобильный трафик теряются.",
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "NO_MESSENGER_WIDGET",
        "label": "Нет быстрого перехода в Telegram / WhatsApp и онлайн-чата",
        "description": "Потеря мобильной аудитории, предпочитающей написать в мессенджер вместо звонка.",
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "THIN_SERVICE_STRUCTURE",
        "label": "Узкая структура сайта без отдельных посадочных под услуги/товары",
        "description": "Мало внутренних разделов — сайт недобирает коммерческий спрос в поиске Яндекса.",
        "category": "profile",
        "value_type": "num",
        "collector": "profile",
        "cost_note": "бесплатно (внутренние ссылки главной)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "NO_MOBILE_VIEWPORT",
        "label": "Отсутствует мобильная адаптация (viewport)",
        "description": "Сайт неудобен со смартфонов и теряет позиции в мобильной выдаче.",
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML главной страницы)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "NO_HTTPS_REDIRECT",
        "label": "HTTP-версия не перенаправляет на HTTPS",
        "description": "Техническая ошибка индексации и безопасности соединения.",
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTTP-запрос)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "SSL_ISSUE",
        "label": "Проблема с SSL-сертификатом",
        "description": "Браузеры предупреждают посетителей о небезопасном соединении.",
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (TLS-соединение)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "SLOW_SITE",
        "label": "Медленный ответ сайта (> 3.5 сек)",
        "description": "Высокий показатель отказов на платном и мобильном трафике.",
        "category": "profile",
        "value_type": "num",
        "collector": "profile",
        "cost_note": "бесплатно (замер TTFB)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "OUTDATED_COPYRIGHT",
        "label": "Устаревший год копирайта в подвале сайта",
        "description": "Косвенный признак того, что сайтом давно не занимались.",
        "category": "profile",
        "value_type": "num",
        "collector": "profile",
        "cost_note": "бесплатно (HTML подвала)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "SITE_UNREACHABLE",
        "label": "Сайт недоступен (ошибка сети или HTTP 4xx/5xx)",
        "description": "Домен компании не открывается.",
        "category": "profile",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTTP-ответ)",
        "is_free": True,
        "confidence_floor": 0.0,
    },

    # ── PEOPLE & CONTACTS: ЛПР и прямые каналы связи ──
    {
        "code": "TELEGRAM_PUBLIC",
        "label": "Публичный рабочий Telegram на сайте / в карточке",
        "description": "Доступен прямой канал для деликатного делового сообщения в Telegram.",
        "category": "people",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML / карточка)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "WHATSAPP_PUBLIC",
        "label": "Публичный рабочий WhatsApp",
        "description": "На сайте размещена прямая ссылка wa.me / api.whatsapp.com.",
        "category": "people",
        "value_type": "text",
        "collector": "profile",
        "cost_note": "бесплатно (HTML / карточка)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "DECISION_MAKER_FOUND",
        "label": "Найдены ФИО и должность ЛПР",
        "description": "Извлечены Фамилия Имя Отчество и должность руководителя / собственника / профильного директора.",
        "category": "people",
        "value_type": "text",
        "collector": "people",
        "cost_note": "бесплатно (страницы «О компании / Команда / Реквизиты»)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
    {
        "code": "PERSONAL_EMAIL_FOUND",
        "label": "Найден персональный корпоративный e-mail ЛПР",
        "description": "Адрес электронной почты руководителя (не общий info@/sales@).",
        "category": "people",
        "value_type": "text",
        "collector": "people",
        "cost_note": "бесплатно (HTML сайта)",
        "is_free": True,
        "confidence_floor": 0.0,
    },
]

FREE_SIGNAL_CODES: frozenset[str] = frozenset(
    sig["code"] for sig in SIGNAL_CATALOG if sig.get("is_free", True)
)
ALL_SIGNAL_CODES: frozenset[str] = frozenset(sig["code"] for sig in SIGNAL_CATALOG)

SIGNAL_LABELS_RU: dict[str, str] = {
    sig["code"]: sig["label"] for sig in SIGNAL_CATALOG
}
SIGNAL_LABELS_RU.update(
    {
        "ICP_FIT": "Соответствие целевому профилю",
        "HH_HIRING_ROLE+NO_ONLINE_CAPTURE": "Активный найм на hh.ru + нет захвата заявок на сайте",
    }
)

CATEGORY_LABELS_RU: dict[str, str] = {
    "hiring": "Найм и рост команды",
    "marketing": "Маркетинг и реклама",
    "website": "Сайт и конверсия",
    "profile": "Технический аудит сайта",
    "seo": "Поисковая видимость",
    "maps": "Карты и геосервисы",
    "people": "Руководители и контакты",
    "contacts": "Контакты и мессенджеры",
    "tech": "Технологический стек",
    "company": "Профиль организации",
}


def signal_label_ru(code: str) -> str:
    raw = (code or "").strip()
    if not raw:
        return ""
    if raw in SIGNAL_LABELS_RU:
        return SIGNAL_LABELS_RU[raw]
    if "+" in raw:
        parts = [SIGNAL_LABELS_RU.get(p.strip(), "") for p in raw.split("+")]
        parts = [p for p in parts if p]
        if parts:
            return " + ".join(parts)
    return SIGNAL_LABELS_RU.get(raw.upper(), "Фактор аудита")


def category_label_ru(cat: str) -> str:
    raw = (cat or "").strip().lower()
    return CATEGORY_LABELS_RU.get(raw, "Аудит")


async def ensure_signal_catalog(state, auto_confirm_core: bool = True) -> int:
    """Зарегистрировать универсальный каталог сигналов РФ в БД без перезаписи решений пользователя."""
    for sig in SIGNAL_CATALOG:
        await state.upsert_signal_code(
            sig["code"],
            label=sig["label"],
            description=sig["description"],
            category=sig["category"],
            value_type=sig["value_type"],
            collector=sig["collector"],
            cost_note=sig["cost_note"],
            confidence_floor=sig.get("confidence_floor", 0.0),
        )
    if auto_confirm_core:
        for code in FREE_SIGNAL_CODES:
            cur = await state.get_signal_code(code)
            if cur and cur.get("status") == "proposed":
                await state.set_signal_status(code, "confirmed")
    return len(SIGNAL_CATALOG)


seed_signal_catalog = ensure_signal_catalog
