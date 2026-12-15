from __future__ import annotations

import re

# Денежное значение с копейками: «1 234,56», «1234.56», «-12,30».
MONEY_RE = re.compile(r"-?\d[\d\s\u00a0]*[.,]\d{2}")

# Объём/количество: «4.33», «5.6806667», «1 234,5».
QUANTITY_RE = re.compile(r"[\d\s\u00a0]+[.,]?\d*")


def to_number(value) -> float:
    """Приводит значение из PDF/JSON к числу; мусор превращается в 0."""
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = str(value).replace("\u00a0", "").replace(" ", "").replace(",", ".")
    cleaned = re.sub(r"[^0-9.\-]", "", cleaned)
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def to_optional_number(value) -> float | None:
    """Как to_number, но пустое значение остаётся None."""
    if value is None or value == "":
        return None
    return to_number(value)


def format_amount(value: float | None) -> str:
    return f"{value or 0.0:,.2f}".replace(",", " ")


def format_quantity(value: float | None) -> str:
    text = f"{value or 0.0:,.4f}".replace(",", " ").replace("\u00a0", " ")
    return text.rstrip("0").rstrip(".") if "." in text else text


def render_grid(headers: list[str], table: list[list[str]]) -> str:
    """Рисует простую текстовую таблицу для консоли."""
    widths = [len(header) for header in headers]
    for line in table:
        for index, cell in enumerate(line):
            widths[index] = max(widths[index], len(cell))

    def render_line(line: list[str]) -> str:
        cells = [line[0].ljust(widths[0])]
        cells.extend(
            cell.rjust(widths[index]) for index, cell in enumerate(line[1:], start=1)
        )
        return "  ".join(cells).rstrip()

    separator = "-" * (sum(widths) + 2 * (len(widths) - 1))
    lines = [render_line(headers), separator]
    lines.extend(render_line(line) for line in table)
    return "\n".join(lines)
