from __future__ import annotations

from collections.abc import Callable
from io import BytesIO

from ..model import Charge
from .common import normalized_lower
from .epd import parse_epd_receipt_text
from .mes import is_mes_receipt, parse_mes_receipt_text
from .uk import parse_uk_receipt_text

# Увеличивать при изменениях парсеров: кэш в БД будет перечитан при следующем ⟳.
PARSER_VERSION = 6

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


def parse_receipt_text(
    text: str,
    *,
    requested_month: str | None = None,
    supplier: str = "",
) -> list[Charge]:
    """Разбирает текст платёжки, автоматически определяя формат."""
    parser = PARSERS.get(detect_receipt_format(text))
    if parser is None:
        return []
    return parser(text, requested_month=requested_month, supplier=supplier)


def parse_receipt_document(
    data: bytes,
    *,
    requested_month: str | None = None,
    supplier: str = "",
) -> tuple[list[Charge], str]:
    """Разбирает PDF и возвращает (строки, формат): формат пустой, если платёжка не распознана."""
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    text = "\n".join(
        page.extract_text(extraction_mode="layout") or "" for page in reader.pages
    )
    receipt_format = detect_receipt_format(text)
    parser = PARSERS.get(receipt_format)
    rows = (
        parser(text, requested_month=requested_month, supplier=supplier)
        if parser
        else []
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
