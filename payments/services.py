from __future__ import annotations

import re

from .model import Charge

HOUSING_GROUP = "Жилищные услуги"
SHARED_GROUP = "Общедомовые нужды (КР на СОИ)"
UTILITY_GROUP = "Коммунальные услуги"
OTHER_GROUP = "Иные услуги"
FALLBACK_GROUP = "Услуги"

# Порядок разделов снизу вверх: жилищные → общедомовые → коммунальные → иные.
GROUP_ORDER = (HOUSING_GROUP, SHARED_GROUP, UTILITY_GROUP, OTHER_GROUP, FALLBACK_GROUP)

SUMMARY_SERVICE = "ЖКУ (ИТОГ ПО КВИТАНЦИИ)"

# Зависимость размера услуги от действий/бездействия жильца:
# variable — личное потребление по счётчику или нормативу (передача показаний);
# shared — общедомовые ресурсы (ОДН/КР на СОИ): считаются по ОДПУ и делятся
#          между собственниками, личные действия жильца на размер не влияют;
# fixed — тариф за площадь/месяц либо решение общего собрания;
# unknown — в платёжке нет расшифровки, классифицировать нельзя.
DEPENDENCY_VARIABLE = "variable"
DEPENDENCY_SHARED = "shared"
DEPENDENCY_FIXED = "fixed"
DEPENDENCY_UNKNOWN = "unknown"

VARIABLE_SERVICE_KEYWORDS = (
    "ХОЛОДН",
    "ГОРЯЧ",
    "ВОДООТВЕД",
    "ВОДОСНАБЖ",
    "ВОДОСН",
    "ВОДА",
    "В/С",
    "ГВС",
    "ХВС",
    "КАНАЛИЗ",
    "ГАЗ",
    "ЭЛЕКТРО",
    "ЭНЕРГ",
    "ТЕПЛ",
    "ОТОПЛ",
    "ПОДОГРЕВ",
)

WASTE_SERVICE_KEYWORDS = ("ТКО", "ОБРАЩЕН", "ОТХОД")

HOUSING_SERVICE_KEYWORDS = (
    "СОДЕРЖАН",
    "КАПИТАЛЬН",
    "КАПРЕМОНТ",
    "КАП.РЕМОНТ",
    "КАП. РЕМОНТ",
    "ТЕКУЩ",
    "РЕМОНТ",
    "УПРАВЛЕН",
    "ОХРАН",
    "КОНСЬЕРЖ",
    "ДОМОФОН",
    "ВАХТ",
    "ДИСПЕТЧЕР",
    "БЛАГОУСТР",
    "ПРИДОМОВ",
)

OTHER_SERVICE_KEYWORDS = (
    "СТРАХОВАН",
    "АНТЕНН",
    "РАДИОТОЧК",
    "КАБЕЛЬН",
    "ТЕЛЕФОН",
)

FIXED_SERVICE_KEYWORDS = (
    HOUSING_SERVICE_KEYWORDS + WASTE_SERVICE_KEYWORDS + OTHER_SERVICE_KEYWORDS
)

# Каноническая группа по названию услуги: одна и та же услуга должна попадать
# в один раздел у всех поставщиков, независимо от вёрстки платёжки.
GROUP_KEYWORDS = (
    (OTHER_GROUP, OTHER_SERVICE_KEYWORDS),
    (HOUSING_GROUP, HOUSING_SERVICE_KEYWORDS + ("ЛИФТ",)),
    (UTILITY_GROUP, VARIABLE_SERVICE_KEYWORDS + WASTE_SERVICE_KEYWORDS),
)

SHARED_TOKENS = {"ОДН", "СОИ", "КРСОИ", "КР"}


def is_summary_row(row: Charge) -> bool:
    """Сводная строка-итог без расшифровки по услугам."""
    return row.service == SUMMARY_SERVICE


def _is_shared_resource(name: str) -> bool:
    """ОДН/КР на СОИ: проверяем по словам, чтобы «холодное» не ловилось на «ОДН»."""
    tokens = re.split(r"[^0-9A-ZА-ЯЁ]+", name.upper())
    return any(
        token in SHARED_TOKENS or token.startswith("ОБЩЕДОМ") for token in tokens
    )


def canonical_service_group(name: str, fallback: str = "") -> str:
    """Определяет раздел услуги по её названию (ЖК РФ, ст. 154).

    ОДН/КР на СОИ — ресурсы на содержание общего имущества; в квитанциях идут
    отдельной строкой, поэтому показываем их отдельным разделом.
    """
    if _is_shared_resource(name):
        return SHARED_GROUP
    upper = name.upper()
    for group, keywords in GROUP_KEYWORDS:
        if any(keyword in upper for keyword in keywords):
            return group
    return fallback or UTILITY_GROUP


def service_dependency(name: str) -> str:
    """Зависит ли размер услуги от действий/бездействия жильца.

    «Зависят от меня» — личное потребление: вода, водоотведение, электричество,
    газ, отопление, подогрев воды — объём по счётчику или нормативу.
    «Общедомовые» — ОДН/КР на СОИ: расход по общедомовому счётчику, который
    распределяется между собственниками и не зависит от личных показаний.
    «Статичные» — плата за площадь/месяц или по решению общего собрания:
    содержание жилья, капремонт, охрана, консьерж, ТКО, страхование и т.п.
    """
    upper = name.upper()
    if "ИТОГ ПО КВИТАНЦИИ" in upper:
        return DEPENDENCY_UNKNOWN
    if _is_shared_resource(name):
        return DEPENDENCY_SHARED
    if any(keyword in upper for keyword in FIXED_SERVICE_KEYWORDS):
        return DEPENDENCY_FIXED
    if any(keyword in upper for keyword in VARIABLE_SERVICE_KEYWORDS):
        return DEPENDENCY_VARIABLE
    group = canonical_service_group(name)
    return DEPENDENCY_FIXED if group in (HOUSING_GROUP, OTHER_GROUP) else DEPENDENCY_VARIABLE
