"""Small CSV regression cases for the browsing and comparison classifications."""
import csv
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from service_scripts.grocery_catalog import ADDITIONAL_CATALOGS, FILES, SHOPS, analyze
from smart_dashboard import CatalogPlanner


class CatalogSectionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            for shop, filename in FILES.items():
                with (folder / filename).open("w", encoding="utf-8", newline="") as stream:
                    csv.writer(stream).writerow([*SHOPS[shop][:5], "name"])
            path = folder / ADDITIONAL_CATALOGS["Lenta"][0]
            values = [
                ("Сыр мягкий Моцарелла", "Сыры", "200г", True),
                ("Сыр Пармезан", "Сыры", "130г", True),
                ("Продукт соевый Моцарелла", "Сыры", "120г", True),
                ("Соус со вкусом моцареллы", "Соусы", "100г", True),
                ("Сыр Моцарелла в рассоле", "Сыры", "100г", False),
                ("Сыр с трюфелем", "Сыры", "", True),
                ("Виноград свежий", "Овощи, фрукты > Фрукты", "500 г", True),
                ("Виноград сушёный", "Сухофрукты", "100г", True),
                ("Ананас свежий", "Овощи, фрукты > Фрукты", "1 кг", True),
                ("Ананасы в сиропе", "Консервация", "500г", True),
                ("Ананасы кольцами", "Консервы", "500мл", True),
                ("Ананас замороженный", "Заморозка", "300г", True),
                ("Киви, 2шт", "Овощи, фрукты > Фрукты", "2шт", True),
                ("Киви", "Овощи, фрукты > Фрукты", "400г", True),
                ("Морковь, весовая", "Овощи, фрукты > Овощи > Морковь", "500 г", True),
                ("Морковь по-корейски", "Готовая еда", "300 г", True),
                ("Шампиньоны", "Овощи, фрукты > Овощи", "300 г", True),
                ("Укроп свежий", "Овощи, фрукты > Овощи", "30 г", True),
                ("Яйцо куриное С1", "Молочные продукты, яйцо", "10шт", True),
                ("Яйцо перепелиное", "Молочные продукты, яйцо", "20шт", True),
                ("Яйцо шоколадное", "Сладости", "30г", True),
                ("Молоко питьевое", "Молочные продукты, яйцо", "1л", True),
                ("Сметана", "Молочные продукты, яйцо", "200г", True),
                ("Гель для стирки ABC Color", "Бытовая химия", "1л", True),
                ("Стиральный порошок Fresh", "Стирка", "3кг", True),
                ("Капсулы для стирки Fresh 12шт", "Стирка", "12шт", True),
                ("Средство для мытья посуды", "Бытовая химия", "500мл", True),
                ("Капсулы для посудомоечной машины", "Бытовая химия", "15шт", True),
                ("Чехол для стирки белья", "Стирка", "1шт", True),
                ("Гель для стирки чёрных вещей фирмы A", "Стирка", "1л", True),
                ("Гель для стирки тёмных тканей Dark марки B", "Стирка", "2л", True),
                ("Средство для мытья посуды Dark", "Посуда", "1л", True),
            ]
            with path.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["plu", "price", "name", "parent_category", "weight", "in_stock"])
                for key, row in enumerate(values, 1):
                    writer.writerow([key, 100, *row])
            cls.data = analyze(folder, include_unknown_stock=True)
        cls.planner = CatalogPlanner(cls.data)

    def test_laundry_uses_purpose_and_keeps_forms_separate(self):
        def results(query):
            items = self.planner.plan(query)["items"]
            self.assertEqual(len(items), 1)
            return {p["title"] for option in items[0]["options"] for p in option["offers"]}

        gels = {"Гель для стирки ABC Color", "Гель для стирки чёрных вещей фирмы A",
                "Гель для стирки тёмных тканей Dark марки B"}
        self.assertEqual(results("средства для стирки"), gels | {
            "Стиральный порошок Fresh", "Капсулы для стирки Fresh 12шт"})
        self.assertEqual(results("средство для стирки"), results("средства для стирки"))
        self.assertEqual(results("гель для стирки"), gels)
        self.assertEqual(results("средство для мытья посуды"), {"Средство для мытья посуды"})

    def test_hybrid_search_keeps_original_and_checks_catalog(self):
        query = "гель для стирки черных вещей"
        model = {"matches": [{"index": 0, "terms": ["Dark", "dark", "посуда", "для белого"]}]}
        with patch.object(self.planner, "local_json", return_value=model) as ollama:
            initial = self.planner.plan(query, fast=True)
            ollama.assert_not_called()
            self.assertEqual(len(initial["items"][0]["options"]), 1)
            extra = self.planner.refine(query, "ru")
            ollama.assert_called_once()
            self.assertIn(query, ollama.call_args.args[0][-1]["content"])
        found = [p for row in extra["additions"] for opt in row["options"] for p in opt["offers"]]
        self.assertEqual([p["title"] for p in found], ["Гель для стирки тёмных тканей Dark марки B"])
        self.assertEqual(found[0]["price"], 100)
        self.assertEqual(len(initial["items"][0]["options"]), 1)

    def test_meal_title_uses_current_prefix_even_with_old_model_output(self):
        reply = dict(title="Список продуктов для приготовления: борщ", items=[
            dict(label="Морковь", unit="kg", choices=[dict(group="Морковь", label="Морковь")])])
        with patch.object(self.planner, "call_model", return_value=reply):
            self.assertEqual(self.planner.model_plan("борщ", "ru")["title"],
                             "Список товаров и продуктов для приготовления: борщ")

    def test_department_merges_and_splits(self):
        def contents(query):
            options = self.planner.plan(query)["items"][0]["options"]
            return {p["title"] for option in options if option.get("specific") for p in option["offers"]}

        self.assertNotIn("молочные продукты и яйца", self.planner.departments)
        self.assertNotIn("овощи", self.planner.departments)
        self.assertEqual(contents("яйца"), {"Яйцо куриное С1", "Яйцо перепелиное"})
        self.assertEqual(contents("молочные продукты"), {"Молоко питьевое", "Сметана"})
        self.assertEqual(contents("овощи"), contents("Овощи, грибы и зелень"))
        self.assertTrue({"Морковь, весовая", "Укроп свежий", "Шампиньоны"} <= contents("овощи"))

    def test_browse_and_filter_cheese(self):
        def titles(query):
            options = self.planner.plan(query)["items"][0]["options"]
            return {p["title"] for option in options if option.get("specific") for p in option["offers"]}

        self.assertEqual(titles("сыры"), {"Сыр мягкий Моцарелла", "Сыр Пармезан", "Сыр с трюфелем"})
        self.assertEqual(titles("сыр"), titles("сыры"))
        self.assertEqual(titles("моцарелла"), {"Сыр мягкий Моцарелла"})
        self.assertFalse(any("моцарел" in item["name"].lower() for item in self.data["lines"]))

    def test_freshness_and_units(self):
        lines = {p["title"]: p["line"] for p in self.data["products"]}
        self.assertEqual(lines["Виноград свежий"], "Виноград")
        self.assertEqual(lines["Виноград сушёный"], "Изюм")
        self.assertEqual(lines["Ананас свежий"], "Ананасы")
        self.assertEqual(len({lines[t] for t in lines if t.startswith("Ананас")}), 4)
        self.assertNotEqual(lines["Киви, 2шт"], lines["Киви"])
        self.assertEqual(lines["Морковь, весовая"], "Морковь")
        self.assertNotEqual(lines.get("Морковь по-корейски"), "Морковь")

    def test_every_section_can_be_opened_without_calling_the_model(self):
        for phrase, offers in self.planner.departments.items():
            item = self.planner.plan(phrase)["items"][0]
            self.assertEqual(len(offers), sum(len(option["offers"]) for option in item["options"]
                                              if option.get("specific")), phrase)
