# Greedy Toad

Run the smart dashboard to compare grocery and household prices from local CSV catalogs. Enter a product list or a dish in Russian or English, or switch to a ready-made basket. Prices and product links come from the selected shops.

## Start the dashboard

Use Python 3.11 for the tested setup. Run these commands from the project root. Skip environment creation if you already have a working environment.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python smart_dashboard.py
```

Open [the dashboard](http://127.0.0.1:8765/) and keep the server running. Existing CSV files are enough to start. For meal planning and alternative product names, start local Ollama with `qwen3:4b`. To select another installed local model or a different port, use `--model` or `--port`. Catalog matches appear first and remain usable if model refinement fails.

## Update the catalogs

The dashboard reads these files directly from [product_lists/](product_lists/). Refresh the browser after the CSVs are replaced. Restart the server after changing Python, JavaScript, the panel or other assets.

| Store | Filename | Initially selected |
| --- | --- | --- |
| Чижик | `CHIZHIK_ALL_PRODUCTS.csv` | Yes |
| Магнит | `Magnit_ALL_PRODUCTS.csv` | Yes |
| Пятёрочка | `5_KA_ALL_PRODUCTS.csv` | Yes |
| Лента | `LENTA_ALL_PRODUCTS.csv` | No, optional input |

The first three files are required. The dashboard starts in smart search mode. Select Лента to include its offers. The dashboard can also read optional files defined in `ADDITIONAL_CATALOGS` in [grocery_catalog.py](service_scripts/grocery_catalog.py). Перекрёсток is excluded from the launcher and dashboard.

Use [service_scripts/](service_scripts/) to select shops and save browser sessions. Persistent Chrome folders live under `service_scripts/profiles/`. Session JSONs live directly under `service_scripts/`. Browser-based collectors require Chrome. The launcher runs four scripts from [parsers/](parsers/) sequentially by default. The launcher is [service_scripts/_run_parsers.py](service_scripts/_run_parsers.py). Use one of the following commands.

```sh
.venv/bin/python service_scripts/_run_parsers.py
.venv/bin/python service_scripts/_run_parsers.py --parallel
```

[HANDOVER.md](HANDOVER.md) lists the store scripts, profile locations, output paths and checks. The optional command `.venv/bin/python product_lists/merge_products.py` combines the three required catalogs for external analysis.

The last successful CSV remains live while a shop refreshes. The new combined CSV must pass validation. Empty or malformed exports and drops of more than 25% in rows or usable offers stop publication. Check `product_lists/results_<shop>/_run.log` and the candidate in that directory before rerunning. The next run clears the shop’s working directory.

## Offline search

Run `.venv/bin/python smart_search.py` to regenerate [smart_search.html](smart_search.html) from the three core catalogs. Open the file directly for offline product search. The full dashboard at [localhost](http://127.0.0.1:8765/) requires [smart_dashboard.py](smart_dashboard.py) for its search API.

## Tests

```sh
.venv/bin/python -m unittest discover -s tests -v
```

## Reading the results

- Choose smart search or select a ready-made basket, then choose a price comparison method. Each of the four cards sorts stores by the cost of the selected basket. Totals cover the entire selected set. The cheapest complete basket is selected from stores with every ingredient available. The summary lists missing items for each store.
- Prices normalized to a common quantity allow packages of different sizes to be compared. Tooltips show the original name, package size, price, and link. Prices reflect the catalog snapshot at the time of collection.
- The matching-products scatter plot compares two stores. Чижик and Пятёрочка match shared PLUs first. Remaining offers use normalized titles and reviewed spelling variations. For each point, prices are normalized to the same weight, volume, or number of pieces.
- Expand the catalog processing statistics to inspect rows excluded for the listed reasons.

## Custom baskets

Click “Создать свою корзину” (“Create your own basket”), enter a name, and add ingredients individually or separated by commas. Suggestions offer categories with predefined selection rules. For a custom name, the search looks for every entered word in available product names and selects the compatible unit of measurement with the widest store coverage. You can inspect the original offers in the table.

The catalog index is embedded in the HTML. Basket names and ingredients are saved in the browser's local storage. To access saved baskets, open the page at the same address in the same browser. Persistence in private browsing or with local storage disabled depends on browser settings.

## Estimated dairy conversions

For plain milk, kefir, sour cream, and cream with a stated fat content of up to 40%, the dashboard estimates density at 15.5 °C using a formula from the Dairy Processing Handbook. The nonfat portion is assumed to contain 9% solids because the CSV files do not provide the full composition.

ρ = 100 / (F / 0.93 + S / 1.608 + 100 − F − S), where S = 0.09 × (100 − F) and F is the fat percentage. Density is expressed in kg/L. Mass = volume × ρ, and volume = mass / ρ. For fermented dairy products, this is an approximation.

Estimated package sizes and prices are marked with an asterisk. The dashboard explains the estimate below the comparison tables and preserves the original values. This model is not applied to coconut, condensed, powdered, or whipped cream. If the title and package-size field differ by more than 10% after conversion, the offer is excluded.

The formula comes from the [Tetra Pak Dairy Processing Handbook](https://dairyprocessinghandbook.tetrapak.com/chapter/chemistry-milk).
