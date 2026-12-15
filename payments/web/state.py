from __future__ import annotations

import sys
import threading
from pathlib import Path

from ..collector import collect_receipt_charges, drop_duplicate_summaries
from ..model import Charge, charge_from_dict
from ..months import month_range
from ..parsing import pdf_support_available
from ..report import VALUE_FIELDS, build_category_payload
from ..store import Store
from ..suppliers import find_supplier_receipt, supplier_label
from .config import WebConfig

MAX_MONTHS = 60


class State:
    """Состояние веб-сервера: кэш БД, агрегатов и доступ к PDF."""

    def __init__(self, config: WebConfig):
        self.config = config
        self.lock = threading.RLock()
        self._data_cache: dict[tuple, dict] = {}
        self.store = Store(config.db_path)
        if config.receipts_dir:
            try:
                Path(config.receipts_dir).mkdir(parents=True, exist_ok=True)
            except OSError:
                pass

    @staticmethod
    def _log(supplier: str, month: str, note: str) -> None:
        print(f"[web] {supplier_label(supplier)}: {month} {note}", file=sys.stderr)

    def receipt_pdf(self, month: str, supplier: str | None = None) -> bytes:
        with self.lock:
            path = find_supplier_receipt(
                self.config.receipts_dir, month, supplier=supplier
            )
            if not path and supplier:
                path = find_supplier_receipt(self.config.receipts_dir, month)
            if not path:
                raise FileNotFoundError(
                    f"Квитанция за {month} не найдена в папках поставщиков"
                )
            return path.read_bytes()

    def _load_from_db(self) -> list[Charge]:
        rows = [
            charge_from_dict(item) for item in self.store.load_all_receipt_charges()
        ]
        rows, _ = drop_duplicate_summaries(rows)
        return rows

    def _warnings(self, report: dict) -> list[str]:
        if self.store.enabled:
            return [
                f"{supplier_label(item['supplier'])}: {Path(item['path']).name} — {item['note']}"
                for item in self.store.load_warnings()
            ]
        return report.get("warnings") or []

    def _load_rows(
        self, *, refresh: bool
    ) -> tuple[list[Charge], list[str], str | None, int, int]:
        """Возвращает (строки, предупреждения, ошибка, разобрано сейчас, взято из кэша)."""
        if not refresh:
            # обычная загрузка страницы — только то, что уже разобрано в БД
            return self._load_from_db(), self._warnings({}), None, 0, 0

        if not pdf_support_available():
            error = (
                "PDF не разбираются: установите зависимости — pip install -r requirements.txt"
            )
            print(f"[web] {error}", file=sys.stderr)
            return self._load_from_db(), self._warnings({}), error, 0, 0

        report: dict = {}
        rows = collect_receipt_charges(
            self.config.receipts_dir,
            None,
            store=self.store,
            log=self._log,
            report=report,
        )
        parsed_now = report.get("parsed", 0)
        cached_now = report.get("cached", 0)
        if self.store.enabled:
            pruned = self.store.prune_receipts(report.get("files", []))
            if pruned:
                print(
                    f"[web] из БД удалено устаревших разборов: {pruned}",
                    file=sys.stderr,
                )
        return rows, self._warnings(report), None, parsed_now, cached_now

    def _month_window(
        self, rows: list[Charge], months: int
    ) -> tuple[list[str], set[str]]:
        if self.config.end_month:
            month_list = month_range(self.config.end_month, months)
        else:
            available = sorted({row.month for row in rows if row.month})
            month_list = available[-months:]
        return month_list, set(month_list)

    def data(
        self,
        *,
        months: int | None,
        value: str | None,
        force: bool = False,
    ) -> dict:
        months = months or self.config.months
        value = value or self.config.value
        if value not in VALUE_FIELDS:
            raise ValueError(f"Неизвестный показатель: {value}")
        months = max(1, min(months, MAX_MONTHS))
        cache_key = (self.config.end_month, months, value)

        with self.lock:
            if not force:
                cached_payload = self._data_cache.get(cache_key)
                if cached_payload is not None:
                    return {
                        **cached_payload,
                        "fetch": {"cacheHit": True, "parsed": 0, "cached": 0},
                    }
            else:
                # после пересканирования все прежние агрегаты устарели
                self._data_cache.clear()

            category_rows, warnings, receipts_error, parsed_now, cached_now = (
                self._load_rows(refresh=force)
            )
            month_list, wanted = self._month_window(category_rows, months)
            category_rows = [row for row in category_rows if row.month in wanted]

            categories = build_category_payload(
                category_rows,
                value=value,
                error=receipts_error,
                warning=self._format_warning(warnings),
            )
            payload = {
                "months": month_list,
                "categories": categories,
                "rows": len(category_rows),
                "fetch": {
                    "cacheHit": False,
                    "parsed": parsed_now,
                    "cached": cached_now,
                    "source": "folders" if force else "db",
                },
            }
            self._data_cache[cache_key] = payload
        return payload

    @staticmethod
    def _format_warning(warnings: list[str]) -> str | None:
        if not warnings:
            return None
        shown = warnings[:3]
        warning = "Не все платёжки удалось разобрать: " + "; ".join(shown)
        if len(warnings) > len(shown):
            warning += f"; и ещё {len(warnings) - len(shown)}"
        return warning
