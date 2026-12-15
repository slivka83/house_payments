import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from payments.parsing import parse_receipt_pdf  # noqa: E402
from payments.services import (  # noqa: E402
    DEPENDENCY_FIXED,
    DEPENDENCY_SHARED,
    DEPENDENCY_UNKNOWN,
    DEPENDENCY_VARIABLE,
    HOUSING_GROUP,
    OTHER_GROUP,
    SHARED_GROUP,
    SUMMARY_SERVICE,
    UTILITY_GROUP,
    canonical_service_group,
    service_dependency,
)
from tests.support import RECEIPTS  # noqa: E402


class TestServiceClassification(unittest.TestCase):
    def test_canonical_service_group(self):
        cases = {
            "СОДЕРЖАНИЕ ЖИЛОГО ПОМЕЩЕНИЯ": HOUSING_GROUP,
            "ВЗНОС НА КАПИТАЛЬНЫЙ РЕМОНТ": HOUSING_GROUP,
            "ОХРАНА": HOUSING_GROUP,
            "УСЛУГИ КОНСЬЕРЖА": HOUSING_GROUP,
            "ДОМОФОН": HOUSING_GROUP,
            "ХОЛОДНОЕ В/С ОДН": SHARED_GROUP,
            "ВОДООТВЕДЕНИЕ ОДН": SHARED_GROUP,
            "ЭЛЕКТРОСНАБЖЕНИЕ ДЕНЬ ОДН": SHARED_GROUP,
            "КР на СОИ по воде": SHARED_GROUP,
            "ХОЛОДНОЕ В/С": UTILITY_GROUP,
            "ГОРЯЧЕЕ В/С (НОСИТЕЛЬ)": UTILITY_GROUP,
            "Подогрев воды для ГВС": UTILITY_GROUP,
            "ОБРАЩЕНИЕ С ТКО": UTILITY_GROUP,
            "Отопление": UTILITY_GROUP,
            "ДОБРОВОЛЬНОЕ СТРАХОВАНИЕ": OTHER_GROUP,
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(canonical_service_group(name), expected)

    def test_service_dependency(self):
        cases = {
            "ХОЛОДНОЕ В/С": DEPENDENCY_VARIABLE,
            "ВОДООТВЕДЕНИЕ": DEPENDENCY_VARIABLE,
            "ЭЛЕКТРОЭНЕРГИЯ (Т1) ДЕНЬ": DEPENDENCY_VARIABLE,
            "ГАЗОСНАБЖЕНИЕ": DEPENDENCY_VARIABLE,
            "Отопление": DEPENDENCY_VARIABLE,
            "Подогрев воды для ГВС": DEPENDENCY_VARIABLE,
            "ХОЛОДНОЕ В/С ОДН": DEPENDENCY_SHARED,
            "ЭЛЕКТРОСНАБЖЕНИЕ ДЕНЬ ОДН": DEPENDENCY_SHARED,
            "КР на СОИ по воде": DEPENDENCY_SHARED,
            "СОДЕРЖАНИЕ ЖИЛОГО ПОМЕЩЕНИЯ": DEPENDENCY_FIXED,
            "ВЗНОС НА КАПИТАЛЬНЫЙ РЕМОНТ": DEPENDENCY_FIXED,
            "ОХРАНА": DEPENDENCY_FIXED,
            "УСЛУГИ КОНСЬЕРЖА": DEPENDENCY_FIXED,
            "ДОМОФОН": DEPENDENCY_FIXED,
            "ОБРАЩЕНИЕ С ТКО": DEPENDENCY_FIXED,
            "ДОБРОВОЛЬНОЕ СТРАХОВАНИЕ": DEPENDENCY_FIXED,
            SUMMARY_SERVICE: DEPENDENCY_UNKNOWN,
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(service_dependency(name), expected)

    def test_epd_rows_get_canonical_groups(self):
        pdf = RECEIPTS / "mosobleirc" / "2025-12.pdf"
        rows = parse_receipt_pdf(pdf.read_bytes(), supplier="mosobleirc")
        by_service = {row.service: row for row in rows}
        self.assertEqual(by_service["ХОЛОДНОЕ В/С ОДН"].group, SHARED_GROUP)
        self.assertEqual(by_service["ВОДООТВЕДЕНИЕ ОДН"].group, SHARED_GROUP)
        self.assertEqual(by_service["ОХРАНА"].group, HOUSING_GROUP)
        self.assertEqual(by_service["УСЛУГИ КОНСЬЕРЖА"].group, HOUSING_GROUP)
        self.assertEqual(by_service["ДОБРОВОЛЬНОЕ СТРАХОВАНИЕ"].group, OTHER_GROUP)
        self.assertEqual(by_service["ХОЛОДНОЕ В/С"].group, UTILITY_GROUP)
        self.assertEqual(by_service["ВЗНОС НА КАПИТАЛЬНЫЙ РЕМОНТ"].group, HOUSING_GROUP)


if __name__ == "__main__":
    unittest.main(verbosity=2)
