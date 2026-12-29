import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from payments.formatting import to_number, to_optional_number  # noqa: E402
from payments.months import (  # noqa: E402
    month_add,
    month_from_filename,
    month_range,
    period_from_receipt,
)
from payments.settings import read_text_any_encoding  # noqa: E402
from payments.suppliers import supplier_label  # noqa: E402


class TestMonths(unittest.TestCase):
    def test_month_from_filename(self):
        self.assertEqual(month_from_filename("2026-08.pdf"), "2026-08")
        self.assertEqual(month_from_filename("invoice 2026-8 (2).pdf"), "2026-08")
        self.assertEqual(month_from_filename("2026-13.pdf"), None)
        self.assertEqual(month_from_filename("scan.pdf"), None)

    def test_month_add_and_range_cross_year(self):
        self.assertEqual(month_add("2026-01", -1), "2025-12")
        self.assertEqual(month_add("2026-12", 1), "2027-01")
        self.assertEqual(
            month_range("2026-02", 4),
            ["2025-11", "2025-12", "2026-01", "2026-02"],
        )

    def test_period_from_receipt_variants(self):
        self.assertEqual(period_from_receipt("за Август 2026 г."), "2026-08")
        self.assertEqual(period_from_receipt("Счёт за май 2026"), "2026-05")
        self.assertEqual(period_from_receipt("Период: август 2026"), "2026-08")
        self.assertEqual(period_from_receipt("дом 2026, квартира 1"), None)


class TestSettings(unittest.TestCase):
    def test_read_text_any_encoding_detects_bom_and_cp1251(self):
        cases = [
            ("utf-8-sig", "PAYMENTS_MONTHS=6\n".encode("utf-8-sig")),
            ("utf-16", "PAYMENTS_MONTHS=6\n".encode("utf-16")),
            ("cp1251", "PAYMENTS_MONTHS=6 # комментарий\n".encode("cp1251")),
        ]
        with tempfile.TemporaryDirectory(prefix="settings-") as tmp:
            path = Path(tmp) / ".env"
            for name, data in cases:
                with self.subTest(encoding=name):
                    path.write_bytes(data)
                    text = read_text_any_encoding(path)
                    self.assertIn("PAYMENTS_MONTHS=6", text)
                    self.assertNotIn("\x00", text)


class TestNumbers(unittest.TestCase):
    def test_to_number_handles_russian_formatting(self):
        self.assertAlmostEqual(to_number("1 234,56"), 1234.56)
        self.assertAlmostEqual(to_number("1\u00a0234,56"), 1234.56)
        self.assertAlmostEqual(to_number("-12,30"), -12.30)
        self.assertEqual(to_number(""), 0.0)
        self.assertEqual(to_number(None), 0.0)
        self.assertEqual(to_number("нет данных"), 0.0)

    def test_to_optional_number(self):
        self.assertIsNone(to_optional_number(""))
        self.assertIsNone(to_optional_number(None))
        self.assertAlmostEqual(to_optional_number("7,5"), 7.5)


class TestSupplierLabels(unittest.TestCase):
    def test_supplier_label(self):
        self.assertEqual(supplier_label("mosobleirc"), "МосОблЕИРЦ")
        self.assertEqual(supplier_label("mosenergosbyt"), "mosenergosbyt")
        self.assertEqual(supplier_label(""), "")
        self.assertEqual(supplier_label(None), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
