from __future__ import annotations

import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from ..collector import collect_receipt_charges, drop_duplicate_summaries
from ..model import Charge, charge_from_dict
from ..months import is_valid_month, month_range
from ..parsing import pdf_support_available
from ..report import VALUE_FIELDS, build_category_payload
from ..store import Store
from ..suppliers import find_supplier_receipt, supplier_label
from .config import WebConfig

MAX_MONTHS = 60


@dataclass(slots=True)
class _LoadedRows:
    rows: list[Charge]
    warnings: list[str]
    error: str | None
    parsed: int
    cached: int


class State:
    """Состояние веб-сервера: кэш БД, агрегатов и доступ к PDF."""

    def __init__(self, config: WebConfig):
        self.config = config
        self.lock = threading.RLock()
        # ключ -> (версия БД, полезная нагрузка)
        self._data_cache: dict[tuple, tuple[int | None, dict]] = {}
        self.store = Store(config.db_path)
        if config.receipts_dir:
            try:
                Path(config.receipts_dir).mkdir(parents=True, exist_ok=True)
            except OSError:
                pass

    def close(self) -> None:
        self.store.close()

    @staticmethod
    def _log(supplier: str, month: str, note: str) -> None:
        print(f"[web] {supplier_label(supplier)}: {month} {note}", file=sys.stderr)

    def _db_receipt_path(self, month: str, supplier: str | None) -> Path | None:
        if not self.store.enabled:
            return None
        for stored_path in self.store.find_receipt_paths(month, supplier=supplier):
            path = Path(stored_path)
            if path.is_file():
                return path
        return None

    def receipt_pdf(self, month: str, supplier: str | None = None) -> bytes:
        if not is_valid_month(month):
            raise ValueError("Некорректный месяц, ожидается YYYY-MM")
        with self.lock:
            candidates: list[Path | None] = []
            if supplier:
                candidates.append(
                    find_supplier_receipt(
                        self.config.receipts_dir, month, supplier=supplier
                    )
                )
                candidates.append(self._db_receipt_path(month, supplier))
            candidates.append(
                find_supplier_receipt(self.config.receipts_dir, month)
            )
            candidates.append(self._db_receipt_path(month, None))

            checked: set[str] = set()
            for path in candidates:
                if path is None:
                    continue
                key = str(path)
                if key in checked:
                    continue
                checked.add(key)
                try:
                    if path.is_file():
                        return path.read_bytes()
                except OSError:
                    continue
            raise FileNotFoundError(
                f"Квитанция за {month} не найдена в папках поставщиков"
            )

    def _load_from_db(self) -> list[Charge]:
        rows = [
            charge_from_dict(item) for item in self.store.load_all_receipt_charges()
        ]
        rows, _ = drop_duplicate_summaries(rows)
        return rows

    def _warnings(self, report: dict | None = None) -> list[str]:
        warnings: list[str] = []
        if self.store.enabled:
            warnings.extend(
                f"{supplier_label(item['supplier'])}: {Path(item['path']).name} — {item['note']}"
                for item in self.store.load_warnings()
            )
        if report:
            warnings.extend(report.get("warnings") or [])
        return list(dict.fromkeys(warnings))

    def _load_rows(self, *, refresh: bool) -> _LoadedRows:
        if not refresh:
            # обычная загрузка страницы — только то, что уже разобрано в БД
            return _LoadedRows(self._load_from_db(), self._warnings(), None, 0, 0)

        if not pdf_support_available():
            error = (
                "PDF не разбираются: установите зависимости — pip install -r requirements.txt"
            )
            print(f"[web] {error}", file=sys.stderr)
            return _LoadedRows(
                self._load_from_db(), self._warnings(), error, 0, 0
            )

        report: dict = {}
        rows = collect_receipt_charges(
            self.config.receipts_dir,
            None,
            store=self.store,
            log=self._log,
            report=report,
        )
        if self.store.enabled:
            pruned = self.store.prune_receipts(report.get("files", []))
            if pruned:
                print(
                    f"[web] из БД удалено устаревших разборов: {pruned}",
                    file=sys.stderr,
                )
        return _LoadedRows(
            rows=rows,
            warnings=self._warnings(report),
            error=None,
            parsed=report.get("parsed", 0),
            cached=report.get("cached", 0),
        )

    def _month_window(
        self, rows: list[Charge], months: int
    ) -> tuple[list[str], set[str]]:
        if self.config.end_month:
            month_list = month_range(self.config.end_month, months)
        else:
            available = sorted({row.month for row in rows if row.month})
            month_list = available[-months:]
        return month_list, set(month_list)

    @staticmethod
    def _cached_response(payload: dict) -> dict:
        return {
            **payload,
            "fetch": {"cacheHit": True, "parsed": 0, "cached": 0},
        }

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
            version = self.store.data_version() if self.store.enabled else None
            if not force:
                cached_entry = self._data_cache.get(cache_key)
                if cached_entry is not None and cached_entry[0] == version:
                    return self._cached_response(cached_entry[1])
            else:
                # после пересканирования все прежние агрегаты устарели
                self._data_cache.clear()

            loaded = self._load_rows(refresh=force)
            month_list, wanted = self._month_window(loaded.rows, months)
            category_rows = [row for row in loaded.rows if row.month in wanted]

            categories = build_category_payload(
                category_rows,
                value=value,
                error=loaded.error,
                warning=self._format_warning(loaded.warnings),
            )
            payload = {
                "months": month_list,
                "categories": categories,
                "rows": len(category_rows),
                "fetch": {
                    "cacheHit": False,
                    "parsed": loaded.parsed,
                    "cached": loaded.cached,
                    "source": "folders" if force else "db",
                },
            }
            version = self.store.data_version() if self.store.enabled else None
            self._data_cache[cache_key] = (version, payload)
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
