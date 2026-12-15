from __future__ import annotations

import time
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parent
TEMPLATE_DIR = WEB_DIR / "templates"
STATIC_DIR = WEB_DIR / "static"

INDEX_HTML = (TEMPLATE_DIR / "index.html").read_text(encoding="utf-8")
APP_CSS = (STATIC_DIR / "app.css").read_text(encoding="utf-8")
APP_JS = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
CHART_JS = (STATIC_DIR / "chart.umd.min.js").read_text(encoding="utf-8")

BUILD = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())


def render_index(build: str | None = None) -> str:
    """HTML страницы с подставленной версией сборки."""
    return INDEX_HTML.replace("__BUILD__", build or BUILD)
