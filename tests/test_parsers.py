import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from payments.parsing import (  # noqa: E402
    detect_receipt_format,
    parse_receipt_pdf,
    parse_receipt_text,
)
from payments.services import SUMMARY_SERVICE  # noqa: E402
from tests.support import (  # noqa: E402
    EXPECTED_MES_SUM,
    EXPECTED_SUM,
    EXPECTED_UK_SUM,
    REAL_MES_PDF,
    REAL_PDF,
    REAL_UK_PDF,
    RECEIPTS,
    UPR_EXPECTED,
)


class TestEpdParser(unittest.TestCase):
    def test_parse_epd_pdf(self):
        rows = parse_receipt_pdf(REAL_PDF.read_bytes(), supplier="mosobleirc")
        self.assertEqual(len(rows), 11)
        self.assertAlmostEqual(sum(row.charged for row in rows), EXPECTED_SUM, places=2)
        self.assertTrue(all(row.month == "2026-08" for row in rows))

    def test_seven_column_layout_parses_volume(self):
        # В части ЕПД у таблицы на одну необязательную колонку меньше,
        # но объём, единица и тариф всё равно идут перед «Начислено».
        pdf = RECEIPTS / "mosobleirc" / "2024-12.pdf"
        rows = parse_receipt_pdf(pdf.read_bytes(), supplier="mosobleirc")
        cold = next(row for row in rows if row.service == "ХОЛОДНОЕ В/С")
        self.assertAlmostEqual(cold.volume, 3.075, places=5)
        self.assertEqual(cold.unit, "куб. м.")
        self.assertAlmostEqual(cold.tariff, 44.71, places=2)
        self.assertAlmostEqual(cold.charged, 137.48, places=2)

    def test_all_epd_rows_have_volume_and_unit(self):
        for pdf in sorted((RECEIPTS / "mosobleirc").glob("*.pdf")):
            rows = parse_receipt_pdf(pdf.read_bytes(), supplier="mosobleirc")
            for row in rows:
                with self.subTest(month=pdf.stem, service=row.service):
                    self.assertIsNotNone(row.volume)
                    self.assertTrue(row.unit)
                    self.assertFalse(row.unit[:1].isdigit(), row.unit)

    def test_zero_charge_odn_rows_are_skipped(self):
        july = parse_receipt_pdf(
            (RECEIPTS / "mosobleirc" / "2025-07.pdf").read_bytes(),
            supplier="mosobleirc",
        )
        july_names = {row.service for row in july}
        self.assertIn("ХОЛОДНОЕ В/С ОДН", july_names)
        self.assertIn("ВОДООТВЕДЕНИЕ ОДН", july_names)

        # В августе 2025 эти строки есть в PDF, но с начислением 0,00 —
        # по правилам отчёта нулевые строки не попадают в начисления.
        august = parse_receipt_pdf(
            (RECEIPTS / "mosobleirc" / "2025-08.pdf").read_bytes(),
            supplier="mosobleirc",
        )
        august_names = {row.service for row in august}
        self.assertNotIn("ХОЛОДНОЕ В/С ОДН", august_names)
        self.assertNotIn("ВОДООТВЕДЕНИЕ ОДН", august_names)


class TestMesParser(unittest.TestCase):
    def test_parse_mes_pdf(self):
        rows = parse_receipt_pdf(
            REAL_MES_PDF.read_bytes(), requested_month=None, supplier="mosenergosbyt"
        )
        self.assertEqual(
            [row.service for row in rows],
            ["ЭЛЕКТРОЭНЕРГИЯ (Т1) ДЕНЬ", "ЭЛЕКТРОЭНЕРГИЯ (Т2) НОЧЬ"],
        )
        self.assertTrue(all(row.month == "2025-06" for row in rows))
        self.assertAlmostEqual(sum(row.charged for row in rows), EXPECTED_MES_SUM, places=2)
        self.assertAlmostEqual(sum(row.volume for row in rows), 110.0, places=2)

        day = rows[0]
        self.assertEqual(day.reading_start, 2520)
        self.assertEqual(day.reading_end, 2600)
        self.assertEqual(day.tariff, 6.79)
        self.assertEqual(day.unit, "кВт∙ч")
        self.assertEqual(day.group, "Коммунальные услуги")
        self.assertEqual(day.supplier, "mosenergosbyt")

    def test_dispatch_by_zone_lines(self):
        text = (
            "СЧЁТ ЗА ЭЛЕКТРОЭНЕРГИЮ / август 2026 г.\n"
            "(Т1) день Д1   4006   4006   8,24   0,00\n"
        )
        self.assertEqual(parse_receipt_text(text, supplier="mosenergosbyt"), [])

        text = "(Т1) день Д1   3895   4006   111   8,24   914,64"
        rows = parse_receipt_text(
            text, requested_month="2026-05", supplier="mosenergosbyt"
        )
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0].charged, 914.64)
        self.assertEqual(rows[0].volume, 111)
        self.assertEqual(rows[0].month, "2026-05")

    def test_zero_mes_month_has_no_rows(self):
        rows = parse_receipt_pdf(REAL_MES_PDF.read_bytes(), supplier="mosenergosbyt")
        self.assertTrue(rows)

        zero = parse_receipt_pdf(
            (RECEIPTS / "mosenergosbyt" / "2026-08.pdf").read_bytes(),
            supplier="mosenergosbyt",
        )
        self.assertEqual(zero, [])


class TestUkParser(unittest.TestCase):
    def test_uk_receipts_parse_to_stated_totals(self):
        for name, expected in UPR_EXPECTED.items():
            pdf = RECEIPTS / f"upr/{name}.pdf"
            with self.subTest(name=name):
                rows = parse_receipt_pdf(pdf.read_bytes(), supplier="upr")
                self.assertTrue(rows, f"{name}: нет строк")
                self.assertAlmostEqual(
                    sum(row.charged for row in rows), expected, places=2
                )
                self.assertTrue(all(row.month == name for row in rows))
                self.assertTrue(all(row.volume is not None for row in rows))
                self.assertTrue(all(row.service != "Водомер ГВ" for row in rows))

    def test_uk_receipt_rows(self):
        rows = parse_receipt_pdf(REAL_UK_PDF.read_bytes(), supplier="upr")
        self.assertAlmostEqual(
            sum(row.charged for row in rows), EXPECTED_UK_SUM, places=2
        )
        by_service = {row.service: row for row in rows}
        self.assertAlmostEqual(by_service["Отопление"].charged, 2157.94, places=2)
        self.assertAlmostEqual(by_service["Отопление"].volume, 0.63742, places=5)
        self.assertAlmostEqual(by_service["Отопление"].tariff, 3385.43, places=2)
        self.assertEqual(by_service["Отопление"].unit, "Гк")
        self.assertEqual(by_service["Отопление"].group, "Коммунальные услуги")

    def test_uk_zero_volume_row_skipped(self):
        pdf = RECEIPTS / "upr" / "2026-06.pdf"
        rows = parse_receipt_pdf(pdf.read_bytes(), supplier="upr")
        self.assertEqual([row.service for row in rows], ["Подогрев воды для ГВС"])
        self.assertAlmostEqual(rows[0].charged, 649.83, places=2)

    def test_uk_summary_fallback(self):
        text = (
            "ЖИЛИЩНО-КОММУНАЛЬНЫЕ И ИНЫЕ УСЛУГИ / расшифровка счета\n"
            "К оплате за Март 2026                              2 721.68\n"
        )
        self.assertEqual(detect_receipt_format(text), "uk")
        rows = parse_receipt_text(text, supplier="teplo")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].month, "2026-03")
        self.assertEqual(rows[0].service, SUMMARY_SERVICE)
        self.assertAlmostEqual(rows[0].charged, 2721.68)


class TestFormatDetection(unittest.TestCase):
    def test_detect_unknown_format(self):
        self.assertEqual(detect_receipt_format("случайный текст без таблиц"), "")

    def test_detection_ignores_yo_letter(self):
        self.assertEqual(
            detect_receipt_format("ЕДИНЫЙ ПЛАТЁЖНЫЙ ДОКУМЕНТ\nВиды услуг"),
            "epd",
        )
        self.assertEqual(
            detect_receipt_format(
                "РАСЧЁТ РАЗМЕРА ПЛАТЫ ЗА ЖИЛОЕ ПОМЕЩЕНИЕ\nУслуга  Объём"
            ),
            "uk",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
