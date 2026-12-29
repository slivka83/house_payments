import json
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from payments.web import State, WebConfig  # noqa: E402
from payments.web.server import Handler  # noqa: E402


class TestHttpServer(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="http-web-"))
        self.receipts = self.tmp / "receipts"
        self.receipts.mkdir()
        self.state = State(
            WebConfig(db_path=None, receipts_dir=str(self.receipts), months=6)
        )
        handler = type("BoundHandler", (Handler,), {"state": self.state})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.state.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def get(self, path: str):
        with urlopen(self.base + path, timeout=5) as response:
            return response.status, response.headers.get_content_type(), response.read()

    def test_index_page(self):
        status, content_type, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "text/html")
        html = body.decode("utf-8")
        self.assertIn('src="/static/app.js"', html)
        self.assertIn('href="/static/app.css"', html)

    def test_static_assets(self):
        status, content_type, body = self.get("/static/app.css")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "text/css")
        self.assertIn(b"--accent", body)

        status, content_type, body = self.get("/static/app.js")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "text/javascript")
        self.assertIn("renderCategories", body.decode("utf-8"))

    def test_api_data(self):
        status, content_type, body = self.get("/api/data?months=6&value=charged")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "application/json")
        payload = json.loads(body)
        self.assertEqual(payload["categories"]["months"], [])
        self.assertEqual(payload["fetch"]["source"], "db")

    def test_receipt_errors(self):
        with self.assertRaises(HTTPError) as raised:
            self.get("/api/receipt_pdf?month=2026-13")
        self.assertEqual(raised.exception.code, 400)

        with self.assertRaises(HTTPError) as raised:
            self.get("/api/receipt_pdf?month=2026-01")
        self.assertEqual(raised.exception.code, 404)

    def test_invalid_months_param(self):
        with self.assertRaises(HTTPError) as raised:
            self.get("/api/data?months=abc")
        self.assertEqual(raised.exception.code, 400)

    def test_unknown_path(self):
        with self.assertRaises(HTTPError) as raised:
            self.get("/missing")
        self.assertEqual(raised.exception.code, 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)
