"""Exercise the publication boundary on isolated files. No shop traffic."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from service_scripts import _parser_output as output


class CatalogOutputTest(unittest.TestCase):
    fields = ("name", "price", "in_stock")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name) / "results_shop"
        self.live = Path(temp.name) / "SHOP_ALL_PRODUCTS.csv"
        self.candidate = self.directory / self.live.name
        self.rows = [dict(name=f"Молоко {n}", price=80 + n, in_stock=True) for n in range(4)]
        output.write_csv(self.live, self.fields, self.rows)
        self.previous = self.live.read_bytes()
        quiet = patch.object(output, "log")
        quiet.start()
        self.addCleanup(quiet.stop)
        self.original = self.live.stat().st_ino

    def run_shop(self):
        return output.run_output("Магазин", self.directory, self.live, self.fields)

    def check_previous(self):
        self.assertEqual(self.previous, self.live.read_bytes())
        self.assertEqual(self.original, self.live.stat().st_ino)

    def test_only_publish_on_clean_exit(self):
        with self.run_shop():
            self.check_previous()
            output.write_csv(self.candidate, self.fields, self.rows[:3])
            self.check_previous()
        self.assertEqual(self.candidate.read_bytes(), self.live.read_bytes())
        self.assertNotEqual(self.original, self.live.stat().st_ino)

    def test_interrupt_after_export_and_early_return_keep_the_old_file(self):
        with self.assertRaises(KeyboardInterrupt), self.run_shop():
            output.write_csv(self.candidate, self.fields, self.rows)
            raise KeyboardInterrupt
        self.check_previous()
        with self.assertRaises(ValueError), self.run_shop():
            pass
        self.check_previous()

    def test_empty_invalid_or_partial_exports_are_rejected(self):
        for rows in ([], self.rows[:2], [dict(row, price="NaN") for row in self.rows],
                     [dict(row, in_stock=False) for row in self.rows],
                     self.rows[:2] + [dict(row, price=0) for row in self.rows[2:]]):
            with self.subTest(count=len(rows)), self.assertRaises(ValueError), self.run_shop():
                output.write_csv(self.candidate, self.fields, rows)
            self.check_previous()

    def test_bad_header_and_truncated_record_are_rejected(self):
        for data in ("name,price\nApple,1\n", "name,price,in_stock\nApple,1\n"):
            with self.subTest(data=data), self.assertRaises(ValueError), self.run_shop():
                self.candidate.write_text(data, encoding="utf-8")
            self.check_previous()

    def test_failure_copying_to_dashboard_cleans_up_temporary_file(self):
        with patch.object(output.shutil, "copyfileobj", side_effect=OSError("disk full")):
            with self.assertRaises(OSError), self.run_shop():
                output.write_csv(self.candidate, self.fields, self.rows)
        self.check_previous()
        self.assertEqual(set(self.live.parent.iterdir()), {self.directory, self.live})

    def test_first_export_and_unknown_magnit_stock(self):
        self.live.unlink()
        fields = ("name", "price_rub", "stock_status")
        with output.run_output("Магнит", self.directory, self.live, fields):
            output.write_csv(self.candidate, fields, [dict(name="Сыр", price_rub="53,50", stock_status="unknown")])
        self.assertEqual((1, 1), output.catalog_counts(self.live, fields))
