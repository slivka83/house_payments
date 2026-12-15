from __future__ import annotations

import re

# Строки-заголовки, которые не являются начислениями.
RECEIPT_SKIP_PREFIXES = (
    "НАЧИСЛЕНИЯ",
    "ВСЕГО",
    "ИТОГО",
    "ВИДЫ",
    "РАСЧЕТ",
    "ЕДИНЫЙ",
    "ПОЛУЧАТЕЛЬ",
    "ЛИЦЕВОЙ",
    "ВАША",
)


def split_fields(line: str) -> list[str]:
    """Делит строку таблицы по двум и более пробелам (layout-текст PDF)."""
    return [field.strip() for field in re.split(r"\s{2,}", line.strip()) if field.strip()]


def normalized_lower(text: str) -> str:
    """Нижний регистр с унификацией «ё» — для поиска заголовков и форматов."""
    return text.lower().replace("ё", "е")


def normalized_upper(text: str) -> str:
    """Верхний регистр с унификацией «Ё» — для поиска заголовков."""
    return text.upper().replace("Ё", "Е")
