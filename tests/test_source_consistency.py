import re
import sys
import unittest
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pypdf import PdfReader  # noqa: E402

from payments.formatting import to_number  # noqa: E402
from payments.parsing import parse_receipt_pdf  # noqa: E402
from tests.support import RECEIPTS  # noqa: E402


def receipt_text(pdf: Path) -> str:
    return "\n".join(
        page.extract_text(extraction_mode="layout") or ""
        for page in PdfReader(BytesIO(pdf.read_bytes())).pages
    )


def first_money(text: str, pattern: str) -> float:
    match = re.search(pattern, text, re.I)
    if not match:
        raise AssertionError(f"не найдено значение по шаблону {pattern!r}")
    return to_number(match.group(1))


class TestSourceConsistency(unittest.TestCase):
    def test_epd_totals_match_receipt(self):
        for pdf in sorted((RECEIPTS / "mosobleirc").glob("*.pdf")):
            text = receipt_text(pdf)
            rows = parse_receipt_pdf(pdf.read_bytes(), supplier="mosobleirc")
            total = sum(row.charged for row in rows)
            without_insurance = sum(
                row.charged
                for row in rows
                if row.service != "ДОБРОВОЛЬНОЕ СТРАХОВАНИЕ"
            )
            expected_without = first_money(
                text,
                r"Всего за[^\n]*?без учета добровольного страхования[^\n]*?:"
                r"\s*([\d\s\u00a0]+[.,]\d{2})",
            )
            expected_with = first_money(
                text,
                r"Всего за[^\n]*?с учетом добровольного страхования[^\n]*?:"
                r"\s*([\d\s\u00a0]+[.,]\d{2})",
            )
            with self.subTest(month=pdf.stem):
                self.assertAlmostEqual(expected_without, without_insurance, places=2)
                self.assertAlmostEqual(expected_with, total, places=2)

    def test_uk_totals_match_receipt(self):
        for pdf in sorted((RECEIPTS / "upr").glob("*.pdf")):
            text = receipt_text(pdf)
            rows = parse_receipt_pdf(pdf.read_bytes(), supplier="upr")
            expected = first_money(
                text,
                r"Начислено за\s+[А-ЯЁа-яё]+\s+\d{4}\s+"
                r"([\d\s\u00a0]+[.,]\d{2})",
            )
            with self.subTest(month=pdf.stem):
                self.assertAlmostEqual(
                    expected, sum(row.charged for row in rows), places=2
                )

    def test_mes_totals_and_readings_match_receipt(self):
        for pdf in sorted((RECEIPTS / "mosenergosbyt").glob("*.pdf")):
            text = receipt_text(pdf)
            rows = parse_receipt_pdf(pdf.read_bytes(), supplier="mosenergosbyt")
            expected = first_money(
                text,
                r"Начислено за электроэнергию в расчётном периоде:"
                r"\s*([\d\s\u00a0]+[.,]\d{2})",
            )
            with self.subTest(month=pdf.stem):
                self.assertAlmostEqual(
                    expected, sum(row.charged for row in rows), places=2
                )
                for row in rows:
                    if row.volume is None:
                        continue
                    self.assertIsNotNone(row.reading_start)
                    self.assertIsNotNone(row.reading_end)
                    self.assertAlmostEqual(
                        row.reading_end - row.reading_start,
                        row.volume,
                        places=6,
                    )


if __name__ == "__main__":
    unittest.main(verbosity=2)
