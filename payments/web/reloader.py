from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
WATCHED_SUFFIXES = {".py", ".html", ".css", ".js"}


def project_snapshot() -> dict[str, int]:
    """Снимок файлов проекта для автоперезапуска сервера."""
    snapshot: dict[str, int] = {}
    for path in PACKAGE_ROOT.rglob("*"):
        if "__pycache__" in path.parts or path.suffix not in WATCHED_SUFFIXES:
            continue
        try:
            snapshot[str(path)] = path.stat().st_mtime_ns
        except OSError:
            continue
    dotenv = Path.cwd() / ".env"
    if dotenv.exists():
        try:
            snapshot[str(dotenv)] = dotenv.stat().st_mtime_ns
        except OSError:
            pass
    return snapshot


def _stop_child(child) -> None:
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def run_with_reloader() -> None:
    env = dict(os.environ)
    env["PAYMENTS_RELOAD_CHILD"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    command = [sys.executable, "-m", "payments", *sys.argv[1:]]

    def start() -> subprocess.Popen:
        return subprocess.Popen(command, env=env)

    def handle_signal(signum, frame):
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, handle_signal)
    except (ValueError, OSError):
        pass

    print(
        "Автоперезапуск включён: после правок кода сервер перезапустится сам, "
        "страницу достаточно обновить.",
        file=sys.stderr,
    )
    child = start()
    snapshot = project_snapshot()

    try:
        while True:
            time.sleep(1.0)
            current = project_snapshot()
            if current != snapshot:
                print("[reload] код изменился — перезапускаю сервер…", file=sys.stderr)
                _stop_child(child)
                child = start()
                snapshot = current
            elif child.poll() is not None:
                print(
                    f"[reload] сервер остановился (код {child.returncode}), "
                    "перезапуск через 3 с…",
                    file=sys.stderr,
                )
                time.sleep(3)
                child = start()
                snapshot = project_snapshot()
    except KeyboardInterrupt:
        print("Остановлено", file=sys.stderr)
    finally:
        _stop_child(child)
