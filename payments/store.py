from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterable
from pathlib import Path
from typing import Any

STATUS_OK = "ok"
STATUS_SKIPPED = "skipped"
CHARGE_DICT = dict[str, Any]

SCHEMA = """
CREATE TABLE IF NOT EXISTS receipt_files (
    path TEXT PRIMARY KEY,
    pdf_mtime_ns INTEGER NOT NULL,
    pdf_size INTEGER NOT NULL,
    supplier TEXT NOT NULL DEFAULT '',
    account_id TEXT NOT NULL DEFAULT '',
    month TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ok',
    note TEXT NOT NULL DEFAULT '',
    parser_version INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS receipt_charges (
    path TEXT NOT NULL,
    position INTEGER NOT NULL,
    month TEXT NOT NULL DEFAULT '',
    service TEXT NOT NULL DEFAULT '',
    service_group TEXT NOT NULL DEFAULT '',
    unit TEXT NOT NULL DEFAULT '',
    volume REAL,
    tariff REAL,
    charged REAL NOT NULL DEFAULT 0,
    reading_start REAL,
    reading_end REAL,
    PRIMARY KEY (path, position)
);
CREATE INDEX IF NOT EXISTS idx_receipt_charges_month ON receipt_charges(month);
CREATE INDEX IF NOT EXISTS idx_receipt_charges_service ON receipt_charges(service);
"""

CHARGE_COLUMNS = (
    "month, service, service_group, unit, volume, tariff, charged, "
    "reading_start, reading_end"
)

MIGRATION_COLUMNS = (
    ("receipt_files", "status", "TEXT NOT NULL DEFAULT 'ok'"),
    ("receipt_files", "note", "TEXT NOT NULL DEFAULT ''"),
    ("receipt_files", "parser_version", "INTEGER NOT NULL DEFAULT 0"),
    ("receipt_charges", "reading_start", "REAL"),
    ("receipt_charges", "reading_end", "REAL"),
)


def path_key(pdf_path: Path | str) -> str:
    """Ключ PDF в кэше: прямой слэш, чтобы кэш не дублировался при запуске из Windows и WSL."""
    return str(pdf_path).replace("\\", "/")


def _charge_dict(row: sqlite3.Row | tuple) -> CHARGE_DICT:
    return {
        "month": row[0],
        "service": row[1],
        "group": row[2],
        "unit": row[3],
        "volume": row[4],
        "tariff": row[5],
        "charged": row[6],
        "readingStart": row[7],
        "readingEnd": row[8],
    }


class Store:
    """SQLite-БД с результатами разбора платёжек."""

    def __init__(self, path: Path | str | None):
        self.path = Path(path) if path else None
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None

    def __enter__(self) -> Store:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    @property
    def enabled(self) -> bool:
        return self.path is not None

    def _connection(self) -> sqlite3.Connection | None:
        if self.path is None:
            return None
        with self._lock:
            if self._conn is None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
                try:
                    conn.execute("PRAGMA journal_mode=WAL")
                    conn.execute("PRAGMA synchronous=NORMAL")
                    conn.executescript(SCHEMA)
                    self._ensure_columns(conn)
                except Exception:
                    conn.close()
                    raise
                self._conn = conn
            return self._conn

    @staticmethod
    def _ensure_columns(conn: sqlite3.Connection) -> None:
        existing: dict[str, set[str]] = {}
        for table, column, definition in MIGRATION_COLUMNS:
            if table not in existing:
                existing[table] = {
                    row[1] for row in conn.execute(f"PRAGMA table_info({table})")
                }
            if column not in existing[table]:
                conn.execute(
                    f"ALTER TABLE {table} ADD COLUMN {column} {definition}"
                )
                existing[table].add(column)

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def data_version(self) -> int:
        """Версия данных SQLite для инвалидации кэша при записи другим соединением.

        PRAGMA data_version меняется только при коммитах из других соединений;
        собственные записи этого Store учитываются очисткой кэша в State.
        """
        conn = self._connection()
        if conn is None:
            return 0
        with self._lock:
            row = conn.execute("PRAGMA data_version").fetchone()
        return int(row[0]) if row else 0

    def latest_month(self) -> str | None:
        conn = self._connection()
        if conn is None:
            return None
        with self._lock:
            row = conn.execute("SELECT MAX(month) FROM receipt_files").fetchone()
        return row[0] if row and row[0] else None

    def find_receipt_paths(
        self, month: str, *, supplier: str | None = None
    ) -> list[str]:
        """Пути PDF из кэша, у которых разобранный месяц совпадает с month.

        Нужен для квитанций, у которых месяц есть только в тексте PDF, а не в
        имени файла: по БД такую квитанцию всё равно можно открыть по клику.
        """
        conn = self._connection()
        if conn is None:
            return []
        sql = "SELECT path FROM receipt_files WHERE status = ? AND month = ?"
        params: list[str] = [STATUS_OK, month]
        if supplier:
            sql += " AND supplier = ?"
            params.append(supplier)
        sql += " ORDER BY path"
        with self._lock:
            rows = conn.execute(sql, params).fetchall()
        return [row[0] for row in rows]

    def load_receipt_charges(
        self, pdf_path: Path | str, *, parser_version: int = 0
    ) -> list[CHARGE_DICT] | None:
        """Строки разбора, если PDF не менялся и разобран текущей версией парсера.

        [] — файл уже пробовали и признали неразобранным (или в нём нет начислений);
        None — нужно разобрать.
        """
        conn = self._connection()
        if conn is None:
            return None
        pdf_path = Path(pdf_path)
        try:
            stat = pdf_path.stat()
        except OSError:
            return None
        key = path_key(pdf_path)
        with self._lock:
            head = conn.execute(
                "SELECT pdf_mtime_ns, pdf_size, status, parser_version "
                "FROM receipt_files WHERE path = ?",
                (key,),
            ).fetchone()
            if not head or head[0] != stat.st_mtime_ns or head[1] != stat.st_size:
                return None
            if head[3] != parser_version:
                return None
            if head[2] != STATUS_OK:
                return []
            rows = conn.execute(
                f"SELECT {CHARGE_COLUMNS} FROM receipt_charges "
                "WHERE path = ? ORDER BY position",
                (key,),
            ).fetchall()
        return [_charge_dict(row) for row in rows]

    def save_receipt_charges(
        self,
        pdf_path: Path | str,
        *,
        supplier: str,
        month: str,
        charges: Iterable[CHARGE_DICT],
        account_id: str = "",
        parser_version: int = 0,
    ) -> None:
        conn = self._connection()
        if conn is None:
            return
        pdf_path = Path(pdf_path)
        try:
            stat = pdf_path.stat()
        except OSError:
            return
        charge_list = list(charges)
        key = path_key(pdf_path)
        default_month = month or (
            str(charge_list[0].get("month") or "") if charge_list else ""
        )
        with self._lock, conn:
            self._delete_receipt(conn, key)
            conn.execute(
                "INSERT INTO receipt_files"
                "(path, pdf_mtime_ns, pdf_size, supplier, account_id, month, status, note, "
                "parser_version) VALUES(?, ?, ?, ?, ?, ?, ?, '', ?)",
                (
                    key,
                    stat.st_mtime_ns,
                    stat.st_size,
                    supplier or "",
                    str(account_id or ""),
                    default_month,
                    STATUS_OK,
                    parser_version,
                ),
            )
            conn.executemany(
                "INSERT INTO receipt_charges"
                "(path, position, month, service, service_group, unit, volume, tariff, charged, "
                "reading_start, reading_end) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        key,
                        index,
                        str(item.get("month") or default_month),
                        str(item.get("service") or ""),
                        str(item.get("group") or ""),
                        str(item.get("unit") or ""),
                        item.get("volume"),
                        item.get("tariff"),
                        float(item.get("charged") or 0.0),
                        item.get("readingStart"),
                        item.get("readingEnd"),
                    )
                    for index, item in enumerate(charge_list)
                ],
            )

    def load_all_receipt_charges(self) -> list[CHARGE_DICT]:
        """Все разобранные строки из БД (без обращения к PDF)."""
        conn = self._connection()
        if conn is None:
            return []
        with self._lock:
            rows = conn.execute(
                "SELECT f.supplier, c.month, c.service, c.service_group, c.unit, "
                "c.volume, c.tariff, c.charged, c.reading_start, c.reading_end "
                "FROM receipt_charges c JOIN receipt_files f ON f.path = c.path "
                "WHERE f.status = ? ORDER BY c.path, c.position",
                (STATUS_OK,),
            ).fetchall()
        return [
            {
                "supplier": row[0],
                "month": row[1],
                "service": row[2],
                "group": row[3],
                "unit": row[4],
                "volume": row[5],
                "tariff": row[6],
                "charged": row[7],
                "readingStart": row[8],
                "readingEnd": row[9],
            }
            for row in rows
        ]

    def delete_receipt_charges(self, pdf_path: Path | str) -> None:
        conn = self._connection()
        if conn is None:
            return
        with self._lock, conn:
            self._delete_receipt(conn, path_key(pdf_path))

    def mark_receipt_skipped(
        self, pdf_path: Path | str, *, supplier: str, note: str, parser_version: int = 0
    ) -> None:
        """Запоминает, что PDF не разобран, чтобы предупреждение было видно и после перезагрузки."""
        conn = self._connection()
        if conn is None:
            return
        pdf_path = Path(pdf_path)
        try:
            stat = pdf_path.stat()
        except OSError:
            return
        key = path_key(pdf_path)
        with self._lock, conn:
            self._delete_receipt(conn, key)
            conn.execute(
                "INSERT INTO receipt_files"
                "(path, pdf_mtime_ns, pdf_size, supplier, account_id, month, status, note, "
                "parser_version) VALUES(?, ?, ?, ?, '', '', ?, ?, ?)",
                (
                    key,
                    stat.st_mtime_ns,
                    stat.st_size,
                    supplier or "",
                    STATUS_SKIPPED,
                    note,
                    parser_version,
                ),
            )

    def load_warnings(self) -> list[dict[str, str]]:
        conn = self._connection()
        if conn is None:
            return []
        with self._lock:
            rows = conn.execute(
                "SELECT supplier, path, note FROM receipt_files "
                "WHERE status = ? ORDER BY path",
                (STATUS_SKIPPED,),
            ).fetchall()
        return [
            {"supplier": row[0], "path": row[1], "note": row[2]} for row in rows
        ]

    def prune_receipts(self, keep_paths: Iterable[Path | str]) -> int:
        """Удаляет из БД разборы PDF, которых больше нет на диске."""
        conn = self._connection()
        if conn is None:
            return 0
        keep = {path_key(item) for item in keep_paths}
        with self._lock:
            existing = [
                row[0] for row in conn.execute("SELECT path FROM receipt_files")
            ]
            stale = [path for path in existing if path not in keep]
            if stale:
                with conn:
                    for path in stale:
                        self._delete_receipt(conn, path)
        return len(stale)

    def counts(self) -> dict[str, int]:
        conn = self._connection()
        if conn is None:
            return {}
        with self._lock:
            receipts = conn.execute("SELECT COUNT(*) FROM receipt_files").fetchone()[0]
            charges = conn.execute("SELECT COUNT(*) FROM receipt_charges").fetchone()[0]
        return {"receipts": receipts, "charges": charges}

    @staticmethod
    def _delete_receipt(conn: sqlite3.Connection, key: str) -> None:
        conn.execute("DELETE FROM receipt_charges WHERE path = ?", (key,))
        conn.execute("DELETE FROM receipt_files WHERE path = ?", (key,))
