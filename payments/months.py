from __future__ import annotations

import re
from pathlib import Path

MONTH_FORMAT_RE = re.compile(r"^\d{4}-(?:0[1-9]|1[0-2])$")
MONTH_RE = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})(?!\d)")
MONTH_YEAR_RE = re.compile(r"(?<![А-ЯЁа-яё])([А-ЯЁа-яё]+)\s+(\d{4})(?!\d)")

MONTH_ROOTS = (
    ("январ", 1),
    ("феврал", 2),
    ("март", 3),
    ("апрел", 4),
    ("май", 5),
    ("мая", 5),
    ("июн", 6),
    ("июл", 7),
    ("август", 8),
    ("сентябр", 9),
    ("октябр", 10),
    ("ноябр", 11),
    ("декабр", 12),
)


def is_valid_month(month: str | None) -> bool:
    """Проверяет формат месяца YYYY-MM."""
    return bool(month and MONTH_FORMAT_RE.match(month))


def month_add(month: str, delta: int) -> str:
    """Сдвигает месяц формата YYYY-MM на delta месяцев."""
    year, mon = (int(part) for part in month.split("-"))
    total = year * 12 + (mon - 1) + delta
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def month_range(end_month: str, count: int) -> list[str]:
    """Возвращает count месяцев, заканчивая end_month включительно."""
    if count <= 0:
        return []
    return [month_add(end_month, offset) for offset in range(-count + 1, 1)]


def month_from_filename(name: str) -> str | None:
    """Ищет первый корректный ГГГГ-ММ в имени файла."""
    for match in MONTH_RE.finditer(Path(name).stem):
        month = int(match.group(2))
        if 1 <= month <= 12:
            return f"{int(match.group(1)):04d}-{month:02d}"
    return None


def month_from_word(word: str, year: str) -> str | None:
    """Преобразует название месяца («август») и год в YYYY-MM."""
    word = word.lower().replace("ё", "е")
    for root, number in MONTH_ROOTS:
        if word.startswith(root):
            return f"{int(year):04d}-{number:02d}"
    return None


def period_from_receipt(text: str) -> str | None:
    """Ищет месяц расчётного периода в тексте платёжки.

    Поддерживает варианты «за Август 2026» и «Август 2026»; слова без
    названия месяца пропускаются, поэтому «дом 2026» не даст ложного периода.
    """
    for match in MONTH_YEAR_RE.finditer(text):
        month = month_from_word(match.group(1), match.group(2))
        if month:
            return month
    return None
