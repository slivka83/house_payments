from __future__ import annotations

import os
from pathlib import Path

DEFAULT_DB_PATH = Path("data/payments.sqlite")
DEFAULT_RECEIPTS_DIR = Path("data/receipts")
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8765
DEFAULT_MONTHS = 12
DEFAULT_VALUE = "charged"


def env_str(name: str, default: str) -> str:
    """Значение переменной окружения или значение по умолчанию."""
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def env_int(name: str, default: int) -> int:
    value = os.environ.get(name)
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def env_positive_int(name: str, default: int) -> int:
    value = env_int(name, default)
    return value if value > 0 else default


def env_choice(name: str, choices, default: str) -> str:
    value = os.environ.get(name)
    return value if value in choices else default


def env_bool(name: str, default: bool = True) -> bool:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() not in {"0", "false", "no", "off"}


def read_text_any_encoding(path: Path) -> str:
    """Читает .env, не зная заранее кодировку (UTF-8/UTF-16/cp1251)."""
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "cp1251"):
        try:
            text = data.decode(encoding)
        except UnicodeError:
            continue
        if "\x00" not in text:
            return text
    return data.decode("utf-8", errors="replace")


def parse_dotenv_value(raw: str) -> str:
    value = raw.strip()
    if value[:1] in ('"', "'"):
        quote = value[0]
        end = value.find(quote, 1)
        if end != -1:
            return value[1:end]
        return value[1:]
    for marker in (" #", "\t#"):
        if marker in value:
            value = value.split(marker, 1)[0]
    return value.strip()


def load_dotenv(path: str | Path = ".env") -> None:
    """Подхватывает переменные из .env, не переопределяя уже заданные в окружении."""
    dotenv = Path(path)
    if not dotenv.exists():
        return
    try:
        lines = read_text_any_encoding(dotenv).splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip().lstrip("\ufeff")
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, _, value = line.partition("=")
        key = key.strip()
        value = parse_dotenv_value(value)
        if key and key not in os.environ:
            os.environ[key] = value
