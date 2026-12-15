from __future__ import annotations

from ..formatting import MONEY_RE, QUANTITY_RE, to_number, to_optional_number
from ..model import Charge
from ..months import period_from_receipt
from ..services import (
    HOUSING_GROUP,
    OTHER_GROUP,
    UTILITY_GROUP,
    canonical_service_group,
)
from .common import RECEIPT_SKIP_PREFIXES, normalized_lower, split_fields

RECEIPT_GROUPS = (
    ("жилищные", HOUSING_GROUP),
    ("коммунальные", UTILITY_GROUP),
    ("иные", OTHER_GROUP),
)

# Колонки таблицы ЕПД: название, объём, единица, тариф, начислено.
# Дальше идут необязательные колонки (перерасчёт, задолженность, оплачено) и итог.
VOLUME_INDEX = 1
UNIT_INDEX = 2
TARIFF_INDEX = 3
CHARGED_INDEX = 4
MIN_CHARGE_FIELDS = 7


def parse_epd_receipt_text(
    text: str,
    *,
    requested_month: str | None = None,
    supplier: str = "",
) -> list[Charge]:
    """ЕПД МосОблЕИРЦ: объём, тариф и колонка «Начислено по тарифу»."""
    period = period_from_receipt(text) or requested_month
    rows: list[Charge] = []
    current_group = "Прочие услуги"

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        lower = normalized_lower(stripped)
        if lower.startswith("начисления за"):
            for keyword, group in RECEIPT_GROUPS:
                if keyword in lower:
                    current_group = group
                    break
            continue

        fields = split_fields(stripped)
        if len(fields) < MIN_CHARGE_FIELDS:
            continue
        if not QUANTITY_RE.fullmatch(fields[VOLUME_INDEX]):
            continue
        if not MONEY_RE.fullmatch(fields[CHARGED_INDEX]):
            continue
        if not MONEY_RE.fullmatch(fields[-1]):
            continue

        name = fields[0]
        if name.upper().startswith(RECEIPT_SKIP_PREFIXES):
            continue

        charged = to_number(fields[CHARGED_INDEX])
        if charged <= 0:
            continue

        rows.append(
            Charge(
                month=period or "",
                service=name,
                supplier=supplier,
                group=canonical_service_group(name, current_group),
                unit=fields[UNIT_INDEX],
                volume=to_optional_number(fields[VOLUME_INDEX]),
                tariff=to_optional_number(fields[TARIFF_INDEX]),
                charged=charged,
            )
        )

    return rows
