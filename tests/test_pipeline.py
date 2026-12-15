import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from payments.collector import collect_receipt_charges, drop_duplicate_summaries  # noqa: E402
from payments.model import Charge  # noqa: E402
from payments.parsing import PARSER_VERSION  # noqa: E402
from payments.services import SUMMARY_SERVICE  # noqa: E402
from payments.store import Store  # noqa: E402
from payments.suppliers import find_supplier_receipt, scan_suppliers  # noqa: E402
from tests.support import EXPECTED_SUM, REAL_PDF, RECEIPTS  # noqa: E402


class TestReceiptPipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pipeline-"))
        self.receipts = self.tmp / "receipts"
        self.supplier_dir = self.receipts / "mosenergosbyt"
        self.supplier_dir.mkdir(parents=True)
        shutil.copy(REAL_PDF, self.supplier_dir / "2026-08.pdf")
        self.store = Store(self.tmp / "cache.sqlite")

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_parse_and_cache(self):
        report = {}
        first = collect_receipt_charges(
            self.receipts, ["2026-08"], store=self.store, report=report
        )
        self.assertEqual(len(first), 11)
        self.assertAlmostEqual(
            sum(row.charged for row in first), EXPECTED_SUM, places=2
        )
        self.assertTrue(all(row.supplier == "mosenergosbyt" for row in first))
        self.assertEqual(report.get("parsed"), 1)
        self.assertFalse(list(self.receipts.rglob("*.json")))

        report = {}
        second = collect_receipt_charges(
            self.receipts, ["2026-08"], store=self.store, report=report
        )
        self.assertEqual(len(second), 11)
        self.assertEqual(report.get("cached"), 1)
        self.assertNotIn("parsed", report)

    def test_force_reparses(self):
        collect_receipt_charges(self.receipts, ["2026-08"], store=self.store)
        report = {}
        collect_receipt_charges(
            self.receipts, ["2026-08"], store=self.store, force=True, report=report
        )
        self.assertEqual(report.get("parsed"), 1)

    def test_month_filter(self):
        rows = collect_receipt_charges(self.receipts, ["2026-07"], store=self.store)
        self.assertEqual(rows, [])

    def test_works_without_store(self):
        rows = collect_receipt_charges(self.receipts, ["2026-08"], store=None)
        self.assertEqual(len(rows), 11)

    def test_non_pdf_and_unparseable_pdf_are_warned(self):
        (self.receipts / "bad").mkdir()
        (self.receipts / "bad" / "2026-07.pdf").write_bytes(b"not a pdf at all")
        (self.receipts / "broken").mkdir()
        (self.receipts / "broken" / "2026-06.pdf").write_bytes(
            b"%PDF-1.4\nbroken content"
        )
        report = {}
        rows = collect_receipt_charges(
            self.receipts,
            ["2026-06", "2026-07", "2026-08"],
            store=self.store,
            report=report,
        )
        self.assertEqual(len(rows), 11)
        warnings = report.get("warnings") or []
        self.assertEqual(len(warnings), 2)
        self.assertTrue(any("не PDF" in warning for warning in warnings))
        self.assertTrue(any("2026-06.pdf" in warning for warning in warnings))

    def test_two_files_same_month_are_summed_with_warning(self):
        shutil.copy(REAL_PDF, self.supplier_dir / "2026-08-extra.pdf")
        report = {}
        rows = collect_receipt_charges(
            self.receipts, ["2026-08"], store=self.store, report=report
        )
        self.assertEqual(len(rows), 22)
        warnings = report.get("warnings") or []
        self.assertTrue(any("найдено файлов: 2" in warning for warning in warnings))

    def test_find_supplier_receipt(self):
        found = find_supplier_receipt(self.receipts, "2026-08")
        self.assertEqual(found.name, "2026-08.pdf")
        self.assertIsNone(find_supplier_receipt(self.receipts, "2026-01"))

    def test_find_supplier_receipt_by_supplier(self):
        found = find_supplier_receipt(
            self.receipts, "2026-08", supplier="mosenergosbyt"
        )
        self.assertEqual(found.name, "2026-08.pdf")
        self.assertIsNone(
            find_supplier_receipt(self.receipts, "2026-08", supplier="mosobleirc")
        )

    def test_scan_suppliers(self):
        scanned = scan_suppliers(self.receipts)
        self.assertEqual([item["name"] for item in scanned], ["mosenergosbyt"])
        self.assertEqual(scanned[0]["files"], 1)
        self.assertEqual(scanned[0]["months"], ["2026-08"])
        self.assertEqual(scanned[0]["label"], "mosenergosbyt")


class TestReceiptCache(unittest.TestCase):
    def test_zero_mes_month_cached_without_warning(self):
        tmp = Path(tempfile.mkdtemp(prefix="mes-zero-"))
        try:
            supplier = tmp / "mosenergosbyt"
            supplier.mkdir()
            zero_pdf = supplier / "2026-08.pdf"
            shutil.copy(RECEIPTS / "mosenergosbyt" / "2026-08.pdf", zero_pdf)
            store = Store(tmp / "db.sqlite")
            try:
                report = {}
                rows = collect_receipt_charges(tmp, None, store=store, report=report)
                self.assertEqual(rows, [])
                self.assertNotIn("warnings", report)
                self.assertEqual(
                    store.load_receipt_charges(zero_pdf, parser_version=PARSER_VERSION),
                    [],
                )

                report = {}
                collect_receipt_charges(tmp, None, store=store, report=report)
                self.assertEqual(report.get("cached"), 1)
                self.assertNotIn("parsed", report)
            finally:
                store.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_empty_receipts_dir_has_no_rows(self):
        # Пустой каталог поставщиков не даёт начислений и предупреждений.
        tmp = Path(tempfile.mkdtemp(prefix="mes-zero-2-"))
        try:
            self.assertEqual(collect_receipt_charges(tmp, None), [])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestSummaryDeduplication(unittest.TestCase):
    def test_drop_duplicate_summaries(self):
        detailed = Charge(month="2026-03", service="Отопление", charged=2157.94)
        detailed2 = Charge(
            month="2026-03", service="Подогрев воды для ГВС", charged=563.74
        )
        summary = Charge(
            month="2026-03", service=SUMMARY_SERVICE, charged=2721.68
        )
        other = Charge(month="2026-04", service=SUMMARY_SERVICE, charged=2047.44)
        kept, dropped = drop_duplicate_summaries([detailed, detailed2, summary, other])
        self.assertEqual(dropped, 1)
        self.assertNotIn(summary, kept)
        self.assertIn(other, kept)


if __name__ == "__main__":
    unittest.main(verbosity=2)
