from __future__ import annotations

from collections.abc import Callable
from io import BytesIO

from ..model import Charge
from .common import normalized_lower
from .epd import parse_epd_receipt_text
from .mes import is_mes_receipt, parse_mes_receipt_text
from .uk import parse_uk_receipt_text

# Увеличивать при изменениях парсеров: кэш в БД будет перечитан при следующем ⟳.
PARSER_VERSION = 7

ReceiptParser = Callable[..., list[Charge]]

PARSERS: dict[str, ReceiptParser] = {
    "epd": parse_epd_receipt_text,
    "uk": parse_uk_receipt_text,
    "mes": parse_mes_receipt_text,
}


def detect_receipt_format(text: str) -> str:
    """Формат платёжки: mes (Мосэнергосбыт), epd (ЕПД), uk (квитанция УК) или пустая строка."""
    if is_mes_receipt(text):
        return "mes"
    lower = normalized_lower(text)
    if "единый платежный документ" in lower or "мособлеирц" in lower:
        return "epd"
    if (
        "расчет размера платы за жилое помещение" in lower
        or "жилищно-коммунальные и иные услуги" in lower
        or "расшифровка счета" in lower
    ):
        return "uk"
    if "виды услуг" in lower or "расчет размера платы" in lower:
        return "epd"
    return ""


def _parse_with_format(
    receipt_format: str,
    text: str,
    *,
    requested_month: str | None,
    supplier: str,
) -> list[Charge]:
    parser = PARSERS.get(receipt_format)
    if parser is None:
        return []
    return parser(text, requested_month=requested_month, supplier=supplier)


def parse_receipt_text(
    text: str,
    *,
    requested_month: str | None = None,
    supplier: str = "",
) -> list[Charge]:
    """Разбирает текст платёжки, автоматически определяя формат."""
    receipt_format = detect_receipt_format(text)
    return _parse_with_format(
        receipt_format, text, requested_month=requested_month, supplier=supplier
    )


def extract_pdf_text(data: bytes) -> str:
    """Извлекает текстовый слой PDF в layout-режиме (по страницам)."""
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    return "\n".join(
        page.extract_text(extraction_mode="layout") or "" for page in reader.pages
    )


def parse_receipt_document(
    data: bytes,
    *,
    requested_month: str | None = None,
    supplier: str = "",
) -> tuple[list[Charge], str]:
    """Разбирает PDF и возвращает (строки, формат): формат пустой, если платёжка не распознана."""
    text = extract_pdf_text(data)
    receipt_format = detect_receipt_format(text)
    rows = _parse_with_format(
        receipt_format, text, requested_month=requested_month, supplier=supplier
    )
    return rows, receipt_format


def parse_receipt_pdf(
    data: bytes,
    *,
    requested_month: str | None = None,
    supplier: str = "",
) -> list[Charge]:
    rows, _ = parse_receipt_document(
        data, requested_month=requested_month, supplier=supplier
    )
    return rows


def pdf_support_available() -> bool:
    try:
        import pypdf  # noqa: F401
    except ImportError:
        return False
    return True
