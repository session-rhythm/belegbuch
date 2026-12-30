import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from belegbuch import classify, ledger, pipeline  # noqa: E402
from belegbuch.vision import TokenFactory  # noqa: E402


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
        self.tmp.close()
        self.conn = ledger.connect(self.tmp.name)
        self.client = TokenFactory(api_key="")  # offline fixtures

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_all_bundled_receipts_are_stored(self):
        result = pipeline.process_files(self.conn, self.client, pipeline.bundled_paths())
        self.assertEqual(result.added, 12)
        self.assertEqual(result.skipped, 0)
        self.assertFalse(result.used_model)

    def test_reprocessing_the_same_files_does_not_duplicate_rows(self):
        pipeline.process_files(self.conn, self.client, pipeline.bundled_paths())
        again = pipeline.process_files(self.conn, self.client, pipeline.bundled_paths())
        self.assertEqual(again.added, 0)
        self.assertEqual(again.skipped, 12)

    def test_flags_find_the_three_seeded_problems(self):
        pipeline.process_files(self.conn, self.client, pipeline.bundled_paths())
        flags = [f for e in ledger.rows(self.conn) for f in e.flags]
        self.assertTrue(any("does not add up" in f for f in flags))
        self.assertTrue(any("outside the 2026 period" in f for f in flags))
        self.assertTrue(any("possible duplicate" in f for f in flags))

    def test_totals_match_the_receipts(self):
        pipeline.process_files(self.conn, self.client, pipeline.bundled_paths())
        grand = sum(t for _, _, t in ledger.totals_by_account(self.conn))
        self.assertEqual(grand, sum(e.total_cents for e in ledger.rows(self.conn)))

    def test_correction_is_recorded(self):
        pipeline.process_files(self.conn, self.client, pipeline.bundled_paths())
        first = ledger.rows(self.conn)[0]
        ledger.correct(self.conn, first.id, account="Reinigung")
        updated = [e for e in ledger.rows(self.conn) if e.id == first.id][0]
        self.assertEqual(updated.account, "Reinigung")
        self.assertEqual(updated.status, "confirmed")

    def test_csv_export_has_one_row_per_entry(self):
        pipeline.process_files(self.conn, self.client, pipeline.bundled_paths())
        lines = ledger.export_csv(self.conn).strip().splitlines()
        self.assertEqual(len(lines), 13)


class ClassifyTests(unittest.TestCase):
    def test_cash_receipt_is_not_food(self):
        account, _ = classify.keyword_account(
            {"merchant": "Kiosk Bahnhof", "items": [{"label": "Wechselgeld Kasse"}]})
        self.assertEqual(account, "Bargeld & Kassenwechsel")

    def test_mismatched_total_is_flagged(self):
        flags = classify.arithmetic_flags(
            {"items": [{"amount_cents": 1000}], "total_cents": 2000,
             "date": "2026-01-05", "vat_cents": 10, "payment_method": "card"}, 2026)
        self.assertTrue(any("does not add up" in f for f in flags))

    def test_duplicate_matching_ignores_case_and_punctuation(self):
        parsed = {"merchant": "METZGEREI  brunner.", "date": "2026-03-14", "total_cents": 11940}
        existing = [{"id": 1, "merchant": "Metzgerei Brunner", "doc_date": "2026-03-14",
                     "total_cents": 11940}]
        self.assertTrue(classify.duplicate_flags(parsed, existing))

    def test_previous_year_is_flagged(self):
        flags = classify.arithmetic_flags(
            {"items": [], "total_cents": 100, "date": "2025-12-31",
             "vat_cents": 0, "payment_method": "card"}, 2026)
        self.assertTrue(any("outside the 2026 period" in f for f in flags))


if __name__ == "__main__":
    unittest.main()
