from __future__ import annotations

import errno
import json
import os
import re
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..settings import env_bool
from .config import WebConfig
from .page import APP_CSS, APP_JS, CHART_JS, render_index
from .state import State

STATIC_ASSETS = {
    "/static/app.css": (APP_CSS.encode("utf-8"), "text/css; charset=utf-8"),
    "/static/app.js": (APP_JS.encode("utf-8"), "text/javascript; charset=utf-8"),
    "/static/chart.umd.min.js": (
        CHART_JS.encode("utf-8"),
        "text/javascript; charset=utf-8",
    ),
}


class Handler(BaseHTTPRequestHandler):
    state: State
    server_version = "payments-web"

    def log_message(self, fmt, *args):
        sys.stderr.write(f"[web] {self.address_string()} {fmt % args}\n")

    def _send_bytes(
        self,
        body: bytes,
        content_type: str,
        status: int = 200,
        headers: dict | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # Браузер закрыл соединение раньше, чем получил ответ.
            pass

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(body, "application/json; charset=utf-8", status)

    @staticmethod
    def _months_param(query: dict[str, list[str]]) -> int | None:
        raw = query.get("months", [None])[0]
        if not raw:
            return None
        try:
            return int(raw)
        except ValueError as error:
            raise ValueError(
                "Некорректный параметр months: ожидается целое число"
            ) from error

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)

        try:
            static = STATIC_ASSETS.get(parsed.path)
            if static is not None:
                body, content_type = static
                self._send_bytes(body, content_type)
                return

            if parsed.path == "/":
                self._send_bytes(
                    render_index().encode("utf-8"), "text/html; charset=utf-8"
                )
                return

            if parsed.path == "/api/data":
                self._send_json(
                    self.state.data(
                        months=self._months_param(query),
                        value=query.get("value", [None])[0] or None,
                        force=query.get("force", ["0"])[0] == "1",
                    )
                )
                return

            if parsed.path == "/api/receipt_pdf":
                month = (query.get("month", [""])[0] or "").strip()
                if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
                    raise ValueError("Некорректный месяц, ожидается YYYY-MM")
                supplier = (query.get("supplier", [""])[0] or "").strip()
                data = self.state.receipt_pdf(month, supplier or None)
                self._send_bytes(
                    data,
                    "application/pdf",
                    200,
                    {"Content-Disposition": f'inline; filename="{month}.pdf"'},
                )
                return

            self._send_json({"message": "not found"}, 404)
        except FileNotFoundError as error:
            print(f"[web] ошибка: {error}", file=sys.stderr)
            self._send_json({"message": str(error)}, 404)
        except ValueError as error:
            print(f"[web] ошибка: {error}", file=sys.stderr)
            self._send_json({"message": str(error)}, 400)
        except Exception as error:
            print(
                f"[web] неожиданная ошибка: {type(error).__name__}: {error}",
                file=sys.stderr,
            )
            self._send_json({"message": f"{type(error).__name__}: {error}"}, 500)


def primary_ip() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return None


def reload_enabled() -> bool:
    return (
        env_bool("PAYMENTS_RELOAD", True)
        and os.environ.get("PAYMENTS_RELOAD_CHILD") != "1"
        and "web" in sys.argv[1:]
    )


class PaymentsHTTPServer(ThreadingHTTPServer):
    daemon_threads = True


def run_server(config: WebConfig, *, reload: bool | None = None) -> None:
    if reload is None:
        reload = reload_enabled()
    if reload:
        from .reloader import run_with_reloader

        run_with_reloader()
        return

    state = State(config)
    handler = type("BoundHandler", (Handler,), {"state": state})
    try:
        server = PaymentsHTTPServer((config.host, config.port), handler)
    except OSError as error:
        if error.errno == errno.EADDRINUSE:
            print(
                f"Порт {config.port} уже занят. Задай другой: PAYMENTS_PORT=8766 "
                f"или python -m payments web --port 8766",
                file=sys.stderr,
            )
        else:
            print(
                f"Не удалось запустить сервер на {config.host}:{config.port}: {error}",
                file=sys.stderr,
            )
        state.store.close()
        raise SystemExit(1)

    print(f"Веб-сервер запущен на {config.host}:{config.port}", file=sys.stderr)
    print("Открой в браузере Windows:", file=sys.stderr)
    print(f"  http://localhost:{config.port}/", file=sys.stderr)
    print(f"  http://127.0.0.1:{config.port}/", file=sys.stderr)
    ip = primary_ip()
    if ip and ip not in ("127.0.0.1",):
        print(f"  http://{ip}:{config.port}/   (IP этой машины)", file=sys.stderr)
    if config.db_path:
        print(f"Кэш: {Path(config.db_path).resolve()} (SQLite)", file=sys.stderr)
    if config.receipts_dir:
        receipts_root = Path(config.receipts_dir).resolve()
        print(f"Платёжки: {receipts_root}", file=sys.stderr)
        print(
            f"  папки поставщиков: {receipts_root}/<поставщик>/... (PDF, имя вида ГГГГ-ММ.pdf)",
            file=sys.stderr,
        )

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Остановлено", file=sys.stderr)
    finally:
        server.server_close()
        state.store.close()
