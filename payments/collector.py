from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .model import Charge, charge_from_dict, charge_to_dict
from .months import month_from_filename
from .parsing import PARSER_VERSION, parse_receipt_document
from .services import is_summary_row
from .suppliers import iter_supplier_dirs, iter_supplier_pdfs, supplier_label

if TYPE_CHECKING:
    from .store import Store

LogFunc = Callable[[str, str, str], None]
Report = dict[str, Any]


def drop_duplicate_summaries(
    rows: list[Charge], *, log: LogFunc | None = None
) -> tuple[list[Charge], int]:
    """Убирает сводные квитанции-дубли: если за месяц есть детализация с той же суммой."""
    detailed: dict[str, float] = {}
    for row in rows:
        if not is_summary_row(row):
            detailed[row.month] = detailed.get(row.month, 0.0) + row.charged

    kept: list[Charge] = []
    dropped = 0
    for row in rows:
        if is_summary_row(row) and abs(detailed.get(row.month, 0.0) - row.charged) < 0.01:
            dropped += 1
            if log:
                log(
                    row.supplier,
                    row.month,
                    f"(сводная квитанция {row.charged:.2f} ₽ — дубль детализации, пропущена)",
                )
            continue
        kept.append(row)
    return kept, dropped


def _note_skipped(
    report: Report,
    log: LogFunc | None,
    store: Store | None,
    supplier: str,
    pdf_path: Path,
    message: str,
) -> None:
    if store is not None:
        store.mark_receipt_skipped(
            pdf_path,
            supplier=supplier,
            note=message,
            parser_version=PARSER_VERSION,
        )
    report.setdefault("warnings", []).append(
        f"{supplier_label(supplier)}: {pdf_path.name} — {message}"
    )
    if log:
        log(supplier, pdf_path.name, f"(пропущено: {message})")


def _load_cached(store: Store, pdf_path: Path, supplier: str) -> list[Charge] | None:
    cached = store.load_receipt_charges(pdf_path, parser_version=PARSER_VERSION)
    if cached is None:
        return None
    return [
        charge_from_dict(item, supplier=supplier)
        for item in cached
        if isinstance(item, dict)
    ]


def _parse_and_cache(
    pdf_path: Path,
    supplier: str,
    *,
    store: Store | None,
    report: Report,
    log: LogFunc | None,
) -> tuple[list[Charge], str] | None:
    """Разбирает PDF (если не удалось — пишет предупреждение) и обновляет кэш."""
    try:
        data = pdf_path.read_bytes()
    except OSError as error:
        _note_skipped(
            report, log, store, supplier, pdf_path, f"не прочитать: {error}"
        )
        return None
    if not data.startswith(b"%PDF"):
        _note_skipped(report, log, store, supplier, pdf_path, "не PDF")
        return None

    fallback_month = month_from_filename(pdf_path.name)
    try:
        parsed, receipt_format = parse_receipt_document(
            data,
            requested_month=fallback_month,
            supplier=supplier,
        )
    except Exception as error:  # PDF-библиотеки бросают разные типы исключений
        _note_skipped(
            report, log, store, supplier, pdf_path, f"PDF не распознан: {error}"
        )
        return None

    if not receipt_format:
        _note_skipped(report, log, store, supplier, pdf_path, "формат не распознан")
        return None
    if not parsed and receipt_format != "mes":
        _note_skipped(
            report, log, store, supplier, pdf_path, "в PDF не найдено строк начислений"
        )
        return None
    if parsed and not all(row.month for row in parsed):
        _note_skipped(
            report,
            log,
            store,
            supplier,
            pdf_path,
            "не удалось определить месяц — добавьте ГГГГ-ММ в имя файла",
        )
        return None

    if store is not None:
        store.save_receipt_charges(
            pdf_path,
            supplier=supplier,
            month=parsed[0].month if parsed else (fallback_month or ""),
            charges=[charge_to_dict(row) for row in parsed],
            parser_version=PARSER_VERSION,
        )

    report["parsed"] = report.get("parsed", 0) + 1
    if parsed and all(is_summary_row(row) for row in parsed):
        source = "сводная квитанция"
    elif parsed:
        source = "разбор PDF"
    else:
        source = "разбор PDF (начислений нет)"
    return parsed, source


def collect_receipt_charges(
    directory: Path | str | None,
    months: list[str] | None,
    *,
    store: Store | None = None,
    force: bool = False,
    log: LogFunc | None = None,
    report: Report | None = None,
) -> list[Charge]:
    """Читает PDF из папок поставщиков ({каталог}/{поставщик}/**/*.pdf) и разбирает их.

    months=None — вернуть все месяцы. Сводные квитанции без расшифровки пропускаются,
    если за тот же месяц есть детализация с той же суммой.
    """
    report = report if report is not None else {}
    wanted = set(months) if months is not None else None
    rows: list[Charge] = []
    if not directory:
        return rows

    for supplier_dir in iter_supplier_dirs(directory):
        supplier = supplier_dir.name
        files_per_month: dict[str, int] = {}

        for pdf_path in iter_supplier_pdfs(supplier_dir):
            report.setdefault("files", []).append(str(pdf_path))

            cached = (
                None if force or store is None else _load_cached(store, pdf_path, supplier)
            )
            if cached is not None:
                parsed = cached
                source = "кэш разбора"
                report["cached"] = report.get("cached", 0) + 1
            else:
                result = _parse_and_cache(
                    pdf_path,
                    supplier,
                    store=store,
                    report=report,
                    log=log,
                )
                if result is None:
                    continue
                parsed, source = result

            if not parsed:
                continue

            selected = [
                row for row in parsed if wanted is None or row.month in wanted
            ]
            if not selected:
                if log:
                    found = (
                        ", ".join(sorted({row.month for row in parsed if row.month}))
                        or "?"
                    )
                    log(supplier, pdf_path.name, f"(вне выбранного периода: {found})")
                continue

            for row in selected:
                row.supplier = supplier
            for month in {row.month for row in selected}:
                files_per_month[month] = files_per_month.get(month, 0) + 1
            if log:
                found = ", ".join(sorted({row.month for row in selected}))
                log(supplier, found, f"({source}, услуг: {len(selected)})")
            rows.extend(selected)

        for month, count in sorted(files_per_month.items()):
            if count > 1:
                label = supplier_label(supplier)
                report.setdefault("warnings", []).append(
                    f"{label}: за {month} найдено файлов: {count} — суммы сложены"
                )

    rows, dropped = drop_duplicate_summaries(rows, log=log)
    if dropped:
        report["duplicates"] = report.get("duplicates", 0) + dropped
    return rows
