from __future__ import annotations

import re

from ..formatting import MONEY_RE, QUANTITY_RE, to_number
from ..model import Charge
from ..months import month_from_word, period_from_receipt
from ..services import SUMMARY_SERVICE, UTILITY_GROUP, canonical_service_group
from .common import RECEIPT_SKIP_PREFIXES, normalized_upper, split_fields

UK_UNITS = ("Гк", "Гкал", "м3", "м³", "кВт∙ч", "кВт·ч", "м2", "м²")
UK_TOTAL_RE = re.compile(
    r"(?:К оплате за|Начислено за)\s+([А-ЯЁа-яё]+)\s+(\d{4})[^\d]{0,40}?([\d\s\u00a0]+[.,]\d{2})",
    re.I,
)


def parse_uk_receipt_text(
    text: str,
    *,
    requested_month: str | None = None,
    supplier: str = "",
) -> list[Charge]:
    """Квитанция УК: таблица «Расчёт размера платы» с колонкой «Начислено».

    Если таблица пустая (сводная квитанция без расшифровки) — возвращается одна
    строка с итоговой суммой (SUMMARY_SERVICE).
    """
    period = period_from_receipt(text) or requested_month
    rows: list[Charge] = []
    in_table = False

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        upper = normalized_upper(stripped)
        if "РАСЧЕТ РАЗМЕРА ПЛАТЫ" in upper:
            in_table = True
            continue
        if not in_table:
            continue
        if (
            upper.startswith("ИТОГО")
            or upper.startswith("ЛИЧНЫЙ КАБИНЕТ")
            or "СПРАВОЧНАЯ" in upper
        ):
            break

        fields = split_fields(stripped)
        if len(fields) < 6:
            continue
        unit_index = next(
            (index for index, field in enumerate(fields) if field in UK_UNITS), None
        )
        if unit_index is None or unit_index == 0 or unit_index + 2 >= len(fields):
            continue

        volume_text = fields[unit_index - 1]
        if not QUANTITY_RE.fullmatch(volume_text):
            continue
        if not (
            MONEY_RE.fullmatch(fields[unit_index + 1])
            and MONEY_RE.fullmatch(fields[unit_index + 2])
        ):
            continue

        charged = to_number(fields[unit_index + 2])
        if charged <= 0:
            continue

        name = fields[0]
        if name.upper().startswith(RECEIPT_SKIP_PREFIXES):
            continue

        rows.append(
            Charge(
                month=period or "",
                service=name,
                supplier=supplier,
                group=canonical_service_group(name),
                unit=fields[unit_index],
                volume=to_number(volume_text),
                tariff=to_number(fields[unit_index + 1]),
                charged=charged,
            )
        )

    if rows:
        return rows

    match = UK_TOTAL_RE.search(text)
    if not match:
        return []
    total = to_number(match.group(3))
    if total <= 0:
        return []
    return [
        Charge(
            month=month_from_word(match.group(1), match.group(2)) or period or "",
            service=SUMMARY_SERVICE,
            supplier=supplier,
            group=UTILITY_GROUP,
            charged=total,
        )
    ]
