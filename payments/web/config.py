from __future__ import annotations

from dataclasses import dataclass

from ..settings import (
    DEFAULT_DB_PATH,
    DEFAULT_HOST,
    DEFAULT_MONTHS,
    DEFAULT_PORT,
    DEFAULT_RECEIPTS_DIR,
    DEFAULT_VALUE,
)


@dataclass(slots=True)
class WebConfig:
    months: int = DEFAULT_MONTHS
    value: str = DEFAULT_VALUE
    end_month: str | None = None
    db_path: str | None = str(DEFAULT_DB_PATH)
    receipts_dir: str | None = str(DEFAULT_RECEIPTS_DIR)
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
