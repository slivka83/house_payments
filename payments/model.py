from __future__ import annotations

from dataclasses import dataclass

from .formatting import to_number, to_optional_number


@dataclass(slots=True)
class Charge:
    """Одна строка начисления из платёжного документа."""

    month: str
    service: str
    supplier: str = ""
    group: str = ""
    unit: str = ""
    volume: float | None = None
    tariff: float | None = None
    charged: float = 0.0
    reading_start: float | None = None
    reading_end: float | None = None


def charge_to_dict(row: Charge) -> dict:
    """Сериализует начисление для кэша и JSON-ответов."""
    return {
        "month": row.month,
        "service": row.service,
        "supplier": row.supplier,
        "group": row.group,
        "unit": row.unit,
        "volume": row.volume,
        "tariff": row.tariff,
        "charged": row.charged,
        "readingStart": row.reading_start,
        "readingEnd": row.reading_end,
    }


def charge_from_dict(data: dict, *, supplier: str = "") -> Charge:
    """Восстанавливает начисление из кэша и JSON-ответов."""
    return Charge(
        month=str(data.get("month") or ""),
        service=str(data.get("service") or "Без названия"),
        supplier=str(data.get("supplier") or supplier),
        group=str(data.get("group") or ""),
        unit=str(data.get("unit") or ""),
        volume=to_optional_number(data.get("volume")),
        tariff=to_optional_number(data.get("tariff")),
        charged=to_number(data.get("charged")),
        reading_start=to_optional_number(data.get("readingStart")),
        reading_end=to_optional_number(data.get("readingEnd")),
    )
