"""Веб-слой: конфигурация, состояние, HTTP-сервер и страница."""

from .config import WebConfig
from .page import APP_CSS, APP_JS, BUILD, CHART_JS, INDEX_HTML, render_index
from .server import Handler, run_server
from .state import State

__all__ = [
    "APP_CSS",
    "APP_JS",
    "BUILD",
    "CHART_JS",
    "Handler",
    "INDEX_HTML",
    "State",
    "WebConfig",
    "render_index",
    "run_server",
]
