import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from payments.parsing import PARSER_VERSION  # noqa: E402
from payments.services import (  # noqa: E402
    DEPENDENCY_FIXED,
    DEPENDENCY_SHARED,
    DEPENDENCY_VARIABLE,
    HOUSING_GROUP,
    OTHER_GROUP,
    SHARED_GROUP,
    SUMMARY_SERVICE,
    UTILITY_GROUP,
)
from payments.web import (  # noqa: E402
    APP_CSS,
    APP_JS,
    INDEX_HTML,
    State,
    WebConfig,
    render_index,
)
from payments.web.server import STATIC_ASSETS  # noqa: E402
from tests.support import (  # noqa: E402
    EXPECTED_JULY_SUM,
    EXPECTED_SUM,
    REAL_MES_PDF,
    REAL_PDF,
    REAL_PDF_JULY,
    REAL_UK_PDF,
)


class TestWebFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="receipts-web-"))
        self.receipts = self.tmp / "receipts"
        self.receipts.mkdir()
        for name in ("mosobleirc", "mosenergosbyt"):
            supplier = self.receipts / name
            supplier.mkdir()
            shutil.copy(REAL_PDF, supplier / "2026-08.pdf")
        shutil.copy(REAL_PDF_JULY, self.receipts / "mosobleirc" / "2026-07.pdf")
        self.db = self.tmp / "web.sqlite"
        self.state = State(
            WebConfig(db_path=str(self.db), receipts_dir=str(self.receipts), months=1)
        )

    def tearDown(self):
        self.state.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_payload_from_folders(self):
        payload = self.state.data(months=1, value="charged", force=True)
        categories = payload["categories"]
        self.assertEqual(categories["source"], "receipts")
        self.assertIsNone(categories["error"])
        self.assertIsNone(categories["warning"])
        self.assertEqual(categories["months"], ["2026-08"])
        self.assertAlmostEqual(categories["grandTotal"], EXPECTED_SUM * 2, places=2)
        self.assertEqual(categories["suppliersList"], ["mosenergosbyt", "МосОблЕИРЦ"])
        self.assertEqual(
            sorted(categories["suppliers"]["ОБРАЩЕНИЕ С ТКО"]),
            ["mosenergosbyt", "МосОблЕИРЦ"],
        )
        self.assertEqual(
            categories["supplierKeys"]["ОБРАЩЕНИЕ С ТКО"],
            ["mosenergosbyt", "mosobleirc"],
        )

    def test_month_window_ends_at_latest_receipt(self):
        payload = self.state.data(months=2, value="charged", force=True)
        self.assertEqual(payload["categories"]["months"], ["2026-07", "2026-08"])

    def test_explicit_end_month(self):
        state = State(
            WebConfig(
                db_path=str(self.db),
                receipts_dir=str(self.receipts),
                months=1,
                end_month="2026-07",
            )
        )
        try:
            payload = state.data(months=1, value="charged", force=True)
            self.assertEqual(payload["categories"]["months"], ["2026-07"])
            self.assertAlmostEqual(
                payload["categories"]["grandTotal"], EXPECTED_JULY_SUM, places=2
            )
        finally:
            state.store.close()

    def test_second_call_uses_server_cache(self):
        self.state.data(months=1, value="charged", force=True)
        payload = self.state.data(months=1, value="charged")
        self.assertTrue(payload["fetch"]["cacheHit"])

    def test_refresh_invalidates_other_cached_aggregates(self):
        self.state.data(months=1, value="charged", force=True)
        extra = self.receipts / "extra"
        extra.mkdir()
        shutil.copy(REAL_PDF, extra / "2026-08.pdf")

        refreshed = self.state.data(months=2, value="charged", force=True)
        self.assertIn("extra", refreshed["categories"]["suppliersList"])

        payload = self.state.data(months=1, value="charged")
        self.assertFalse(payload["fetch"]["cacheHit"])
        self.assertIn("extra", payload["categories"]["suppliersList"])

    def test_external_db_write_invalidates_server_cache(self):
        self.state.data(months=1, value="charged", force=True)
        extra = self.receipts / "extra"
        extra.mkdir()
        shutil.copy(REAL_PDF, extra / "2026-08.pdf")
        other = State(
            WebConfig(db_path=str(self.db), receipts_dir=str(self.receipts), months=1)
        )
        try:
            other.data(months=1, value="charged", force=True)
        finally:
            other.close()

        payload = self.state.data(months=1, value="charged")
        self.assertFalse(payload["fetch"]["cacheHit"])
        self.assertIn("extra", payload["categories"]["suppliersList"])

    def test_duplicate_files_warning_survives_with_store(self):
        shutil.copy(REAL_PDF, self.receipts / "mosobleirc" / "2026-08-extra.pdf")
        payload = self.state.data(months=1, value="charged", force=True)
        warning = payload["categories"]["warning"]
        self.assertIsNotNone(warning)
        self.assertIn("найдено файлов: 2", warning)

    def test_summary_rows_persist_in_db_and_are_deduplicated(self):
        month = "2026-03"
        (self.receipts / "upr").mkdir()
        summary_pdf = self.receipts / "upr" / "2026-03.pdf"
        detailed_pdf = self.receipts / "mosobleirc" / "2026-03.pdf"
        shutil.copy(REAL_UK_PDF, summary_pdf)
        shutil.copy(REAL_PDF, detailed_pdf)
        self.state.store.save_receipt_charges(
            summary_pdf,
            supplier="upr",
            month=month,
            charges=[
                {
                    "month": month,
                    "service": SUMMARY_SERVICE,
                    "group": UTILITY_GROUP,
                    "charged": 100.0,
                }
            ],
            parser_version=PARSER_VERSION,
        )

        summary_payload = self.state.data(months=1, value="charged")
        self.assertEqual(summary_payload["categories"]["months"], [month])
        self.assertIn(SUMMARY_SERVICE, summary_payload["categories"]["services"])

        self.state.store.save_receipt_charges(
            detailed_pdf,
            supplier="mosobleirc",
            month=month,
            charges=[
                {
                    "month": month,
                    "service": "Отопление",
                    "group": UTILITY_GROUP,
                    "charged": 100.0,
                }
            ],
            parser_version=PARSER_VERSION,
        )
        fresh = State(
            WebConfig(db_path=str(self.db), receipts_dir=str(self.receipts), months=1)
        )
        try:
            payload = fresh.data(months=1, value="charged")
            self.assertIn("Отопление", payload["categories"]["services"])
            self.assertNotIn(SUMMARY_SERVICE, payload["categories"]["services"])
            self.assertAlmostEqual(payload["categories"]["grandTotal"], 100.0)
        finally:
            fresh.store.close()

    def test_second_refresh_uses_receipt_cache(self):
        first = self.state.data(months=1, value="charged", force=True)
        self.assertEqual(first["fetch"]["parsed"], 3)
        self.assertEqual(first["fetch"]["cached"], 0)

        second = self.state.data(months=1, value="charged", force=True)
        self.assertEqual(second["fetch"]["parsed"], 0)
        self.assertEqual(second["fetch"]["cached"], 3)

    def test_page_load_reads_db_only(self):
        empty = self.state.data(months=6, value="charged")
        self.assertEqual(empty["categories"]["months"], [])
        parsed = self.state.data(months=6, value="charged", force=True)
        self.assertEqual(parsed["categories"]["months"], ["2026-07", "2026-08"])
        self.assertEqual(parsed["fetch"]["source"], "folders")

        fresh = State(
            WebConfig(db_path=str(self.db), receipts_dir=str(self.receipts), months=6)
        )
        try:
            loaded = fresh.data(months=6, value="charged")
            self.assertEqual(loaded["fetch"]["source"], "db")
            self.assertEqual(loaded["categories"]["months"], ["2026-07", "2026-08"])
        finally:
            fresh.store.close()

    def test_new_pdf_requires_refresh(self):
        self.state.data(months=6, value="charged", force=True)
        extra = self.receipts / "extra"
        extra.mkdir()
        shutil.copy(REAL_PDF, extra / "2026-08.pdf")

        fresh = State(
            WebConfig(db_path=str(self.db), receipts_dir=str(self.receipts), months=6)
        )
        try:
            without = fresh.data(months=6, value="charged")
            self.assertNotIn("extra", without["categories"]["suppliersList"])
            with_refresh = fresh.data(months=6, value="charged", force=True)
            self.assertIn("extra", with_refresh["categories"]["suppliersList"])
        finally:
            fresh.store.close()

        again = State(
            WebConfig(db_path=str(self.db), receipts_dir=str(self.receipts), months=6)
        )
        try:
            self.assertIn(
                "extra", again.data(months=6, value="charged")["categories"]["suppliersList"]
            )
        finally:
            again.store.close()

    def test_refresh_prunes_deleted_pdf(self):
        self.state.data(months=6, value="charged", force=True)
        (self.receipts / "mosenergosbyt" / "2026-08.pdf").unlink()
        payload = self.state.data(months=6, value="charged", force=True)
        self.assertEqual(payload["categories"]["suppliersList"], ["МосОблЕИРЦ"])

    def test_mes_readings_in_payload(self):
        tmp = Path(tempfile.mkdtemp(prefix="mes-web-"))
        try:
            supplier = tmp / "mosenergosbyt"
            supplier.mkdir()
            shutil.copy(REAL_MES_PDF, supplier / "2025-06.pdf")
            state = State(
                WebConfig(db_path=str(tmp / "db.sqlite"), receipts_dir=str(tmp), months=6)
            )
            try:
                payload = state.data(months=6, value="volume", force=True)
                categories = payload["categories"]
                self.assertEqual(categories["months"], ["2025-06"])
                self.assertEqual(
                    categories["readings"]["ЭЛЕКТРОЭНЕРГИЯ (Т1) ДЕНЬ"]["2025-06"],
                    {"start": 2520.0, "end": 2600.0},
                )
                self.assertAlmostEqual(categories["grandTotal"], 110.0, places=2)
                self.assertAlmostEqual(
                    categories["charged"]["ЭЛЕКТРОЭНЕРГИЯ (Т2) НОЧЬ"]["2025-06"],
                    84.30,
                    places=2,
                )
            finally:
                state.store.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_mes_readings_survive_db_roundtrip(self):
        tmp = Path(tempfile.mkdtemp(prefix="mes-db-"))
        try:
            supplier = tmp / "mosenergosbyt"
            supplier.mkdir()
            shutil.copy(REAL_MES_PDF, supplier / "2025-06.pdf")
            db = tmp / "db.sqlite"
            state = State(WebConfig(db_path=str(db), receipts_dir=str(tmp), months=6))
            try:
                state.data(months=6, value="volume", force=True)
            finally:
                state.store.close()
            fresh = State(WebConfig(db_path=str(db), receipts_dir=str(tmp), months=6))
            try:
                categories = fresh.data(months=6, value="volume")["categories"]
                self.assertEqual(
                    categories["readings"]["ЭЛЕКТРОЭНЕРГИЯ (Т2) НОЧЬ"]["2025-06"],
                    {"start": 1038.0, "end": 1068.0},
                )
            finally:
                fresh.store.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_warning_persists_without_refresh(self):
        (self.receipts / "bad").mkdir()
        broken = self.receipts / "bad" / "2026-09.pdf"
        broken.write_bytes(b"not a pdf")
        self.state.data(months=6, value="charged", force=True)

        fresh = State(
            WebConfig(db_path=str(self.db), receipts_dir=str(self.receipts), months=6)
        )
        try:
            payload = fresh.data(months=6, value="charged")
            self.assertIn("bad", payload["categories"]["warning"])
            self.assertEqual(payload["fetch"]["source"], "db")
        finally:
            fresh.store.close()

        broken.unlink()
        payload = self.state.data(months=6, value="charged", force=True)
        self.assertIsNone(payload["categories"]["warning"])

    def test_broken_pdf_drops_stale_db_rows(self):
        self.state.data(months=6, value="charged", force=True)
        target = self.receipts / "mosenergosbyt" / "2026-08.pdf"
        target.write_bytes(b"broken")
        payload = self.state.data(months=6, value="charged", force=True)
        self.assertEqual(payload["categories"]["suppliersList"], ["МосОблЕИРЦ"])

    def test_unparsed_pdf_shows_warning(self):
        (self.receipts / "bad").mkdir()
        (self.receipts / "bad" / "2026-09.pdf").write_bytes(b"not a pdf")
        payload = self.state.data(months=2, value="charged", force=True)
        warning = payload["categories"]["warning"]
        self.assertIsNotNone(warning)
        self.assertIn("bad", warning)

    def test_receipt_pdf_from_folders(self):
        data = self.state.receipt_pdf("2026-08")
        self.assertTrue(data.startswith(b"%PDF"))

    def test_receipt_pdf_by_supplier(self):
        upr_dir = self.receipts / "upr"
        upr_dir.mkdir()
        upr_pdf = upr_dir / "2026-08.pdf"
        shutil.copy(REAL_UK_PDF, upr_pdf)
        self.assertEqual(
            self.state.receipt_pdf("2026-08", supplier="upr"), upr_pdf.read_bytes()
        )
        self.assertNotEqual(
            self.state.receipt_pdf("2026-08", supplier="upr"),
            self.state.receipt_pdf("2026-08", supplier="mosobleirc"),
        )

    def test_receipt_pdf_falls_back_to_any_supplier(self):
        data = self.state.receipt_pdf("2026-08", supplier="unknown")
        self.assertTrue(data.startswith(b"%PDF"))

    def test_receipt_pdf_lookup_by_parsed_month_without_filename_month(self):
        supplier_dir = self.receipts / "upr"
        supplier_dir.mkdir()
        scan = supplier_dir / "scan.pdf"
        shutil.copy(REAL_PDF, scan)
        self.state.data(months=6, value="charged", force=True)
        self.assertEqual(
            self.state.receipt_pdf("2026-08", supplier="upr"), scan.read_bytes()
        )

    def test_receipt_pdf_missing_raises(self):
        with self.assertRaises(FileNotFoundError):
            self.state.receipt_pdf("2026-01")

    def test_state_creates_receipts_dir_only(self):
        self.assertTrue(self.receipts.is_dir())
        self.assertFalse(self.db.exists())

    def test_startup_does_not_parse_or_touch_folders(self):
        sidecar = self.receipts / "mosenergosbyt" / "2026-08.json"
        sidecar.write_text(json.dumps({"charges": []}), encoding="utf-8")
        fresh_db = self.tmp / "fresh.sqlite"
        state = State(
            WebConfig(db_path=str(fresh_db), receipts_dir=str(self.receipts), months=6)
        )
        try:
            self.assertFalse(fresh_db.exists())
            payload = state.data(months=6, value="charged")
            self.assertEqual(payload["categories"]["months"], [])
            self.assertEqual(state.store.counts()["receipts"], 0)
            self.assertEqual(state.store.load_all_receipt_charges(), [])
            self.assertTrue(sidecar.exists())
        finally:
            state.store.close()


class TestWebPayloadGroups(unittest.TestCase):
    def test_groups_and_kinds(self):
        tmp = Path(tempfile.mkdtemp(prefix="groups-web-"))
        try:
            supplier = tmp / "mosobleirc"
            supplier.mkdir()
            shutil.copy(
                ROOT / "data/receipts/mosobleirc/2025-12.pdf",
                supplier / "2025-12.pdf",
            )
            state = State(
                WebConfig(db_path=str(tmp / "db.sqlite"), receipts_dir=str(tmp), months=12)
            )
            try:
                payload = state.data(months=12, value="charged", force=True)
                groups = payload["categories"]["groups"]
                self.assertIn(SHARED_GROUP, groups)
                self.assertIn("ХОЛОДНОЕ В/С ОДН", groups[SHARED_GROUP])
                self.assertIn("ОХРАНА", groups[HOUSING_GROUP])
                self.assertNotIn("ОХРАНА", groups.get(OTHER_GROUP, []))
                self.assertIn("ДОБРОВОЛЬНОЕ СТРАХОВАНИЕ", groups[OTHER_GROUP])
                order = payload["categories"]["order"]
                self.assertLess(
                    order.index("СОДЕРЖАНИЕ ЖИЛОГО ПОМЕЩЕНИЯ"),
                    order.index("ХОЛОДНОЕ В/С ОДН"),
                )
                self.assertLess(
                    order.index("ХОЛОДНОЕ В/С ОДН"), order.index("ХОЛОДНОЕ В/С")
                )
                kinds = payload["categories"]["kinds"]
                self.assertEqual(kinds["ХОЛОДНОЕ В/С ОДН"], DEPENDENCY_SHARED)
                self.assertEqual(kinds["ХОЛОДНОЕ В/С"], DEPENDENCY_VARIABLE)
                self.assertEqual(kinds["ОХРАНА"], DEPENDENCY_FIXED)
                self.assertEqual(
                    kinds["ДОБРОВОЛЬНОЕ СТРАХОВАНИЕ"], DEPENDENCY_FIXED
                )
            finally:
                state.store.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestWebPage(unittest.TestCase):
    def test_period_options(self):
        for months in (6, 12, 18, 24, 30, 36):
            self.assertIn(f'<option value="{months}"', INDEX_HTML)

    def test_dependency_filter_options(self):
        self.assertIn('id="dependency"', INDEX_HTML)
        for value in ("all", "variable", "shared", "fixed"):
            self.assertIn(f'<option value="{value}"', INDEX_HTML)
        self.assertIn("kinds", APP_JS)
        self.assertIn("filteredServiceNames", APP_JS)

    def test_legend_drag_reorders_and_persists(self):
        self.assertIn('draggable="true"', APP_JS)
        self.assertIn("dragstart", APP_JS)
        self.assertIn("dragover", APP_JS)
        self.assertIn("drop-before", APP_JS)
        self.assertIn("serviceOrder", APP_JS)
        self.assertIn("localStorage", APP_JS)
        self.assertIn("visibleEntries.slice().reverse()", APP_JS)
        self.assertIn('id="resetOrder"', INDEX_HTML)
        self.assertIn("drop-before", APP_CSS)
        self.assertIn("drag-handle", APP_CSS)

    def test_page_is_not_branded(self):
        for source in (INDEX_HTML, APP_JS, APP_CSS):
            self.assertNotIn("МосОблЕИРЦ", source)
            self.assertNotIn("mosobleirc", source.lower())

    def test_page_opens_supplier_receipt(self):
        self.assertIn("/api/receipt_pdf?month=", APP_JS)
        self.assertIn("&supplier=", APP_JS)
        self.assertIn("supplierKeys", APP_JS)
        self.assertIn("fitChart", APP_JS)

    def test_page_uses_static_assets(self):
        self.assertIn('href="/static/app.css"', INDEX_HTML)
        self.assertIn('src="/static/app.js"', INDEX_HTML)
        self.assertIn("/static/app.css", STATIC_ASSETS)
        self.assertIn("/static/app.js", STATIC_ASSETS)
        self.assertIn("test-build", render_index("test-build"))
        self.assertNotIn("__BUILD__", render_index("test-build"))

    def test_chart_is_served_locally(self):
        self.assertIn('src="/static/chart.umd.min.js"', INDEX_HTML)
        self.assertNotIn("cdn.jsdelivr.net", INDEX_HTML)
        self.assertIn("/static/chart.umd.min.js", STATIC_ASSETS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
