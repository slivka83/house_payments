import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from payments.model import Charge  # noqa: E402
from payments.report import (  # noqa: E402
    aggregate,
    build_category_payload,
    render_csv,
    render_json,
    render_table,
)
from payments.services import UTILITY_GROUP  # noqa: E402


class TestReport(unittest.TestCase):
    def setUp(self):
        self.rows = [
            Charge(
                month="2026-01",
                service="ХОЛОДНОЕ В/С",
                supplier="mosobleirc",
                group=UTILITY_GROUP,
                unit="м3",
                volume=1.0,
                charged=10.0,
            ),
            Charge(
                month="2026-02",
                service="ХОЛОДНОЕ В/С",
                supplier="mosobleirc",
                group=UTILITY_GROUP,
                unit="м3",
                volume=2.0,
                charged=20.0,
            ),
            Charge(
                month="2026-01",
                service="ОХРАНА",
                supplier="upr",
                group="Жилищные услуги",
                charged=5.0,
            ),
        ]

    def test_aggregate_sorts_services_by_total(self):
        months, services, totals, grand_total = aggregate(self.rows, "charged")
        self.assertEqual(months, ["2026-01", "2026-02"])
        self.assertEqual(list(services), ["ХОЛОДНОЕ В/С", "ОХРАНА"])
        self.assertAlmostEqual(totals["2026-01"], 15.0)
        self.assertAlmostEqual(grand_total, 35.0)

    def test_render_table_and_csv(self):
        table = render_table(self.rows, "charged")
        self.assertIn("ХОЛОДНОЕ В/С", table)
        self.assertIn("ИТОГО", table)
        self.assertIn("35.00", table)

        csv_text = render_csv(self.rows)
        self.assertTrue(
            csv_text.startswith(
                "month;supplier;service;unit;volume;tariff;charged;reading_start;reading_end"
            )
        )
        self.assertIn("МосОблЕИРЦ", csv_text)

    def test_render_json(self):
        payload = json.loads(render_json(list(reversed(self.rows)), "charged"))
        self.assertEqual(payload["months"], ["2026-01", "2026-02"])
        self.assertAlmostEqual(payload["grandTotal"], 35.0)
        self.assertEqual(payload["charges"][0]["supplier"], "МосОблЕИРЦ")
        self.assertEqual(
            [item["month"] for item in payload["charges"]],
            ["2026-01", "2026-01", "2026-02"],
        )

    def test_build_category_payload(self):
        categories = build_category_payload(self.rows, value="charged")
        self.assertEqual(categories["months"], ["2026-01", "2026-02"])
        self.assertIn("ХОЛОДНОЕ В/С", categories["groups"][UTILITY_GROUP])
        self.assertIn("ОХРАНА", categories["groups"]["Жилищные услуги"])
        self.assertEqual(categories["kinds"]["ХОЛОДНОЕ В/С"], "variable")
        self.assertEqual(categories["kinds"]["ОХРАНА"], "fixed")
        self.assertEqual(
            categories["suppliers"]["ХОЛОДНОЕ В/С"], ["МосОблЕИРЦ"]
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
