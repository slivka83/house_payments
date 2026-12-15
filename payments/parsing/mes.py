from __future__ import annotations

import re

from ..formatting import MONEY_RE, to_number, to_optional_number
from ..model import Charge
from ..months import month_from_word
from ..services import canonical_service_group
from .common import split_fields

MES_HEADER_RE = re.compile(
    r"СЧЁТ\s+ЗА\s+ЭЛЕКТРОЭНЕРГИЮ\s*/\s*([А-ЯЁа-яё]+)\s+(\d{4})", re.I
)
MES_ZONE_RE = re.compile(r"^\(Т(\d+)\)\s*(.+)$", re.I)
MES_ZONE_LABELS = {"1": "ДЕНЬ", "2": "НОЧЬ"}


def is_mes_receipt(text: str) -> bool:
    return bool(MES_HEADER_RE.search(text) or MES_ZONE_RE.search(text))


def period_from_mes_receipt(text: str) -> str | None:
    match = MES_HEADER_RE.search(text)
    if not match:
        return None
    return month_from_word(match.group(1), match.group(2))


def parse_mes_receipt_text(
    text: str,
    *,
    requested_month: str | None = None,
    supplier: str = "",
) -> list[Charge]:
    """Счёт Мосэнергосбыта: (Т1)/(Т2) с показаниями, расходом, тарифом и суммой."""
    period = period_from_mes_receipt(text) or requested_month
    rows: list[Charge] = []

    for line in text.splitlines():
        stripped = line.strip()
        match = MES_ZONE_RE.match(stripped)
        if not match:
            continue
        fields = split_fields(stripped)
        if len(fields) < 5:
            continue
        if not (MONEY_RE.fullmatch(fields[-1]) and MONEY_RE.fullmatch(fields[-2])):
            continue

        charged = to_number(fields[-1])
        tariff = to_number(fields[-2])
        middle = fields[1:-2]
        volume = to_optional_number(middle[-1]) if len(middle) >= 3 else None
        reading_start = to_optional_number(middle[0]) if len(middle) >= 2 else None
        reading_end = to_optional_number(middle[1]) if len(middle) >= 2 else None
        if charged <= 0 and volume is None:
            continue

        zone = match.group(1)
        label = MES_ZONE_LABELS.get(zone) or match.group(2).strip().upper()
        service = f"ЭЛЕКТРОЭНЕРГИЯ (Т{zone}) {label}"
        rows.append(
            Charge(
                month=period or "",
                service=service,
                supplier=supplier,
                group=canonical_service_group(service),
                unit="кВт∙ч",
                volume=volume,
                tariff=tariff,
                charged=charged,
                reading_start=reading_start,
                reading_end=reading_end,
            )
        )

    return rows
