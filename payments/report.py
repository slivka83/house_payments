from __future__ import annotations

import csv
import io
import json

from .formatting import format_amount, format_quantity, render_grid
from .model import Charge
from .services import (
    FALLBACK_GROUP,
    GROUP_ORDER,
    canonical_service_group,
    service_dependency,
)
from .suppliers import supplier_label

VALUE_FIELDS = {
    "charged": "charged",
    "volume": "volume",
}

ServiceAmounts = dict[str, dict[str, float]]
MonthTotals = dict[str, float]
AggregateResult = tuple[ServiceAmounts, MonthTotals, float]


def _aggregate_all(
    rows: list[Charge],
) -> tuple[list[str], dict[str, AggregateResult]]:
    """Считает все показатели за один проход по строкам."""
    months: set[str] = set()
    services_by_field: dict[str, ServiceAmounts] = {
        field: {} for field in VALUE_FIELDS.values()
    }
    totals_by_field: dict[str, MonthTotals] = {
        field: {} for field in VALUE_FIELDS.values()
    }
    grand_totals = {field: 0.0 for field in VALUE_FIELDS.values()}

    for row in rows:
        month = row.month
        months.add(month)
        for field in VALUE_FIELDS.values():
            amount = getattr(row, field) or 0.0
            services = services_by_field[field]
            by_month = services.setdefault(row.service, {})
            by_month[month] = by_month.get(month, 0.0) + amount
            totals = totals_by_field[field]
            totals[month] = totals.get(month, 0.0) + amount
            grand_totals[field] += amount

    sorted_months = sorted(months)
    aggregates: dict[str, AggregateResult] = {}
    for field in VALUE_FIELDS.values():
        ordered_services = dict(
            sorted(
                services_by_field[field].items(),
                key=lambda pair: sum(pair[1].values()),
                reverse=True,
            )
        )
        totals = totals_by_field[field]
        sorted_totals = {month: totals[month] for month in sorted_months}
        aggregates[field] = (ordered_services, sorted_totals, grand_totals[field])
    return sorted_months, aggregates


def aggregate(
    rows: list[Charge], value: str = "charged"
) -> tuple[list[str], ServiceAmounts, MonthTotals, float]:
    """Суммы по услугам и месяцам; услуги отсортированы по убыванию итога."""
    field = VALUE_FIELDS.get(value)
    if not field:
        raise ValueError(f"Неизвестный показатель: {value}")
    months, aggregates = _aggregate_all(rows)
    services, totals, grand_total = aggregates[field]
    return months, services, totals, grand_total


def _build_groups(
    services: dict[str, dict[str, float]],
    service_groups: dict[str, str],
) -> dict[str, list[str]]:
    extra_groups = list(
        dict.fromkeys(
            group for group in service_groups.values() if group not in GROUP_ORDER
        )
    )
    group_names = [*GROUP_ORDER, *extra_groups]
    groups: dict[str, list[str]] = {}
    for group_name in group_names:
        names = [
            service
            for service in services
            if service_groups.get(service, FALLBACK_GROUP) == group_name
        ]
        if names:
            groups[group_name] = names
    return groups


def build_category_payload(
    rows: list[Charge],
    *,
    value: str,
    error: str | None = None,
    warning: str | None = None,
) -> dict:
    """Собирает блок categories для веб-страницы из выбранных начислений."""
    field = VALUE_FIELDS.get(value)
    if not field:
        raise ValueError(f"Неизвестный показатель: {value}")
    months, aggregates = _aggregate_all(rows)
    services, totals, grand_total = aggregates[field]
    charged_services = aggregates["charged"][0]
    volume_services = aggregates["volume"][0]

    fallback_groups: dict[str, str] = {}
    service_suppliers: dict[str, list[str]] = {}
    service_suppliers_raw: dict[str, list[str]] = {}
    units: dict[str, str] = {}
    service_readings: dict[str, dict[str, dict]] = {}

    for row in rows:
        # группу определяем по названию услуги, а не по разделу конкретной платёжки:
        # так одна и та же услуга у разных поставщиков попадает в один раздел
        fallback_groups.setdefault(row.service, row.group or FALLBACK_GROUP)
        label = supplier_label(row.supplier)
        labels = service_suppliers.setdefault(row.service, [])
        if label and label not in labels:
            labels.append(label)
        keys = service_suppliers_raw.setdefault(row.service, [])
        if row.supplier and row.supplier not in keys:
            keys.append(row.supplier)
        if row.unit:
            units.setdefault(row.service, row.unit)
        if row.reading_start is not None or row.reading_end is not None:
            service_readings.setdefault(row.service, {})[row.month] = {
                "start": row.reading_start,
                "end": row.reading_end,
            }

    service_groups = {
        service: canonical_service_group(
            service, fallback_groups.get(service, FALLBACK_GROUP)
        )
        for service in services
    }
    service_kinds = {service: service_dependency(service) for service in services}
    groups = _build_groups(services, service_groups)
    order = [service for names in groups.values() for service in names]
    suppliers_list = sorted(
        {name for names in service_suppliers.values() for name in names}
    )

    return {
        "months": months,
        "services": services,
        "charged": charged_services,
        "volumes": volume_services,
        "groups": groups,
        "order": order,
        "kinds": service_kinds,
        "totals": totals,
        "grandTotal": grand_total,
        "units": units,
        "suppliers": service_suppliers,
        "supplierKeys": service_suppliers_raw,
        "suppliersList": suppliers_list,
        "readings": service_readings,
        "value": value,
        "source": "receipts",
        "error": error,
        "warning": warning,
    }


def render_table(rows: list[Charge], value: str = "charged") -> str:
    months, services, totals, grand_total = aggregate(rows, value)
    if not months:
        return "Нет данных"

    formatter = format_quantity if value == "volume" else format_amount
    units: dict[str, str] = {}
    for row in rows:
        if row.unit:
            units.setdefault(row.service, row.unit)
    headers = ["Категория", *months, "Итого"]
    table: list[list[str]] = []

    for service, by_month in services.items():
        service_total = sum(by_month.values())
        label = (
            f"{service} ({units[service]})"
            if value == "volume" and service in units
            else service
        )
        table.append(
            [
                label,
                *[formatter(by_month.get(month)) for month in months],
                formatter(service_total),
            ]
        )

    if value != "volume":
        table.append(
            [
                "ИТОГО",
                *[formatter(totals.get(month)) for month in months],
                formatter(grand_total),
            ]
        )

    return render_grid(headers, table)


def _sorted_rows(rows: list[Charge]) -> list[Charge]:
    return sorted(rows, key=lambda item: (item.month, item.supplier, item.service))


def render_csv(rows: list[Charge]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\n")
    writer.writerow(
        [
            "month",
            "supplier",
            "service",
            "unit",
            "volume",
            "tariff",
            "charged",
            "reading_start",
            "reading_end",
        ]
    )
    for row in _sorted_rows(rows):
        writer.writerow(
            [
                row.month,
                supplier_label(row.supplier),
                row.service,
                row.unit,
                "" if row.volume is None else row.volume,
                "" if row.tariff is None else row.tariff,
                row.charged,
                "" if row.reading_start is None else row.reading_start,
                "" if row.reading_end is None else row.reading_end,
            ]
        )
    return buffer.getvalue()


def render_json(rows: list[Charge], value: str = "charged") -> str:
    months, services, totals, grand_total = aggregate(rows, value)
    payload = {
        "value": value,
        "months": months,
        "services": services,
        "totals": totals,
        "grandTotal": grand_total,
        "charges": [
            {
                "month": row.month,
                "supplier": supplier_label(row.supplier),
                "service": row.service,
                "unit": row.unit,
                "volume": row.volume,
                "tariff": row.tariff,
                "charged": row.charged,
                "readingStart": row.reading_start,
                "readingEnd": row.reading_end,
            }
            for row in _sorted_rows(rows)
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)
