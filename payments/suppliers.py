from __future__ import annotations

from pathlib import Path

from .months import month_from_filename

SUPPLIER_LABELS = {
    "mosobleirc": "МосОблЕИРЦ",
}


def supplier_label(name: str | None) -> str:
    if not name:
        return ""
    return SUPPLIER_LABELS.get(name, name)


def iter_supplier_dirs(directory: Path | str | None) -> list[Path]:
    """Папки поставщиков в корневом каталоге платёжек."""
    if not directory:
        return []
    root = Path(directory)
    if not root.is_dir():
        return []
    return sorted(
        child
        for child in root.iterdir()
        if child.is_dir() and not child.name.startswith(".")
    )


def iter_supplier_pdfs(supplier_dir: Path) -> list[Path]:
    """PDF внутри папки поставщика, отсортированные по пути."""
    return sorted(
        item
        for item in supplier_dir.rglob("*")
        if item.is_file() and item.suffix.lower() == ".pdf"
    )


def find_supplier_receipt(
    directory: Path | str | None, month: str, supplier: str | None = None
) -> Path | None:
    """Квитанция за месяц; при указании supplier ищем только в его папке."""
    for supplier_dir in iter_supplier_dirs(directory):
        if supplier and supplier_dir.name != supplier:
            continue
        for pdf_path in iter_supplier_pdfs(supplier_dir):
            if month_from_filename(pdf_path.name) == month:
                return pdf_path
    return None


def scan_suppliers(directory: Path | str | None) -> list[dict]:
    """Краткая сводка по папкам поставщиков без разбора PDF."""
    return [_scan_supplier_dir(path) for path in iter_supplier_dirs(directory)]


def _scan_supplier_dir(path: Path) -> dict:
    pdf_files = iter_supplier_pdfs(path)
    months = sorted(
        {
            month
            for month in (month_from_filename(item.name) for item in pdf_files)
            if month
        }
    )
    return {
        "name": path.name,
        "label": supplier_label(path.name),
        "files": len(pdf_files),
        "months": months,
    }
