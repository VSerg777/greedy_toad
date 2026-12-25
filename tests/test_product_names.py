"""Small CSV regression cases for the browsing and comparison classifications."""
import csv
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from service_scripts.grocery_catalog import ADDITIONAL_CATALOGS, FILES, SHOPS, analyze
from smart_dashboard import CatalogPlanner


class ProductNamesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            for shop, filename in FILES.items():
                with (folder / filename).open("w", encoding="utf-8", newline="") as stream:
                    csv.writer(stream).writerow([*SHOPS[shop][:5], "name"])
            path = folder / ADDITIONAL_CATALOGS["Lenta"][0]
            values = [
                ("Молоко питьевое 2,5% 900мл", "Молочные продукты, яйцо", "900мл", True),
                ("Молоко безлактозное 2,5% 900мл", "Молочные продукты, яйцо", "900мл", True),
                ("Молоко питьевое 3,2% 900мл", "Молочные продукты, яйцо", "900мл", True),
                ("Молоко питьевое 2,5% 800мл", "Молочные продукты, яйцо", "800мл", True),
                ("Масло сливочное 82,5% 180г", "Молочные продукты, яйцо", "180г", True),
                ("Масло сливочное 72,5% 180г", "Молочные продукты, яйцо", "180г", True),
            ]
            with path.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["plu", "price", "name", "parent_category", "weight", "in_stock"])
                for key, row in enumerate(values, 1):
                    writer.writerow([key, 100, *row])
            cls.data = analyze(folder, include_unknown_stock=True)
        cls.planner = CatalogPlanner(cls.data)

    def test_matching_by_name_preserves_fat_content_and_package(self):
        def titles(query):
            plan = self.planner.plan(query, fast=True)
            return {p['title'] for item in plan['items'] for opt in item['options'] for p in opt['offers']}

        milk = titles('молоко 2,5% 900 мл')
        self.assertIn('Молоко питьевое 2,5% 900мл', milk)
        self.assertTrue(all('2,5%' in title and '900мл' in title for title in milk))
        self.assertEqual(milk, titles('milk 2.5% 0.9 L'))
        self.assertEqual(titles('масло сливочное 82,5%'), {'Масло сливочное 82,5% 180г'})
        self.assertEqual(titles('молоко без лактозы'), {'Молоко безлактозное 2,5% 900мл'})
        self.assertFalse(titles('молоко 4,9% 900мл'))
        self.assertFalse(titles('молоко до 99 рублей'))
        self.assertEqual(titles('молоко 900 мл'), titles('молоко 0,9 л'))

    def test_correction_is_optional_and_constraints_survive_a_list(self):
        with patch.object(self.planner, 'local_json', side_effect=AssertionError('unexpected model request')):
            plan = self.planner.plan('молко, масло сливочное 82,5%', fast=True)
            self.assertEqual(plan['corrections'][0]['replacement'], 'молоко')
            self.assertEqual(len(plan['items']), 1)
            self.assertEqual(plan['items'][0]['options'][0]['offers'][0]['title'],
                             'Масло сливочное 82,5% 180г')
            self.assertEqual(self.planner.refine('масло сливочное 82,5%', 'ru')['additions'], [])
