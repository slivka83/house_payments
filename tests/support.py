from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECEIPTS = ROOT / "data" / "receipts"

REAL_PDF = RECEIPTS / "mosobleirc" / "2026-08.pdf"
REAL_PDF_JULY = RECEIPTS / "mosobleirc" / "2026-07.pdf"
REAL_MES_PDF = RECEIPTS / "mosenergosbyt" / "2025-06.pdf"
REAL_UK_PDF = RECEIPTS / "upr" / "2026-03.pdf"

EXPECTED_SUM = 5752.16
EXPECTED_JULY_SUM = 5748.29
EXPECTED_MES_SUM = 627.50
EXPECTED_UK_SUM = 2721.68

UPR_EXPECTED = {
    "2025-08": 311.08,
    "2025-10": 2039.15,
    "2025-11": 3005.93,
    "2025-12": 3096.20,
    "2026-02": 6388.64,
    "2026-03": 2721.68,
    "2026-04": 2047.44,
    "2026-05": 1379.63,
    "2026-06": 649.83,
    "2026-07": 934.92,
    "2026-08": 872.76,
}
