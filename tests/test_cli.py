import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from payments import cli  # noqa: E402
from tests.support import EXPECTED_SUM, REAL_PDF  # noqa: E402


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="receipts-cli-"))
        self.receipts = self.tmp / "receipts"
        supplier = self.receipts / "mosenergosbyt"
        supplier.mkdir(parents=True)
        shutil.copy(REAL_PDF, supplier / "2026-08.pdf")
        self.db = self.tmp / "cache.sqlite"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_suppliers_command(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["suppliers", "--receipts-dir", str(self.receipts)])
        self.assertEqual(code, 0)
        self.assertIn("mosenergosbyt", out.getvalue())
        self.assertIn("2026-08", out.getvalue())

    def test_months_json(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(
                [
                    "months",
                    "--receipts-dir",
                    str(self.receipts),
                    "--db",
                    str(self.db),
                    "--months",
                    "1",
                    "--value",
                    "charged",
                    "--format",
                    "json",
                ]
            )
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["months"], ["2026-08"])
        self.assertAlmostEqual(payload["grandTotal"], EXPECTED_SUM, places=2)
        self.assertEqual(payload["charges"][0]["supplier"], "mosenergosbyt")

    def test_months_no_cache_still_reads_pdfs(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(
                [
                    "months",
                    "--receipts-dir",
                    str(self.receipts),
                    "--db",
                    str(self.db),
                    "--no-cache",
                    "--months",
                    "1",
                    "--format",
                    "json",
                ]
            )
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["months"], ["2026-08"])
        self.assertAlmostEqual(payload["grandTotal"], EXPECTED_SUM, places=2)
        self.assertFalse(self.db.exists())

    def test_months_csv(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(
                [
                    "months",
                    "--receipts-dir",
                    str(self.receipts),
                    "--db",
                    str(self.db),
                    "--months",
                    "1",
                    "--format",
                    "csv",
                ]
            )
        self.assertEqual(code, 0)
        first_line = out.getvalue().splitlines()[0]
        self.assertEqual(
            first_line,
            "month;supplier;service;unit;volume;tariff;charged;reading_start;reading_end",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
