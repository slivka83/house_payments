import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from payments.store import Store, path_key  # noqa: E402
from tests.support import REAL_MES_PDF, REAL_PDF  # noqa: E402


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="store-"))
        self.store = Store(self.tmp / "cache.sqlite")

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_receipt_charges_roundtrip_and_invalidation(self):
        pdf = self.tmp / "r.pdf"
        shutil.copy(REAL_PDF, pdf)
        charges = [
            {
                "month": "2026-08",
                "service": "X",
                "group": "G",
                "unit": "м3",
                "volume": 1.5,
                "tariff": 2.0,
                "charged": 3.0,
                "readingStart": 100.0,
                "readingEnd": 150.0,
            }
        ]
        self.store.save_receipt_charges(
            pdf, supplier="s", account_id="", month="2026-08", charges=charges
        )
        self.assertEqual(self.store.load_receipt_charges(pdf), charges)
        self.assertEqual(self.store.latest_month(), "2026-08")
        os.utime(pdf, (1, 1))
        self.assertIsNone(self.store.load_receipt_charges(pdf))

    def test_path_keys_are_unified_for_windows_and_wsl(self):
        self.assertEqual(
            path_key(r"data\receipts\upr\2026-09.pdf"),
            "data/receipts/upr/2026-09.pdf",
        )
        self.assertEqual(
            path_key("data/receipts/upr/2026-09.pdf"),
            "data/receipts/upr/2026-09.pdf",
        )
        self.assertEqual(path_key(self.tmp / "r.pdf"), (self.tmp / "r.pdf").as_posix())

    def test_disabled_store(self):
        store = Store(None)
        self.assertFalse(store.enabled)
        self.assertIsNone(store.load_receipt_charges(self.tmp / "none.pdf"))
        self.assertIsNone(store.latest_month())
        store.save_receipt_charges(
            self.tmp / "none.pdf",
            supplier="s",
            account_id="",
            month="2026-01",
            charges=[],
        )
        store.mark_receipt_skipped(self.tmp / "none.pdf", supplier="s", note="x")
        self.assertEqual(store.load_all_receipt_charges(), [])
        self.assertEqual(store.load_warnings(), [])
        self.assertEqual(store.counts(), {})

    def test_parser_version_change_reparses(self):
        pdf = self.tmp / "2025-06.pdf"
        shutil.copy(REAL_MES_PDF, pdf)
        self.store.mark_receipt_skipped(
            pdf, supplier="mosenergosbyt", note="old", parser_version=1
        )
        self.assertIsNone(self.store.load_receipt_charges(pdf, parser_version=2))
        self.assertEqual(
            self.store.load_receipt_charges(pdf, parser_version=1), []
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
