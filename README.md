# Greedy Toad

A Russian-language dashboard for comparing grocery baskets at Chizhik, Magnit, and Pyaterochka. The generator reads three CSV catalogs and creates a standalone HTML page with charts, tables, product links, and ingredient search.

## Getting started

Generating the dashboard requires Python 3.10 or later and uses the Python standard library. Place the catalogs in the `product_lists/` directory next to the script, preserving their column headers and filenames.

| File | Columns used for calculations |
| --- | --- |
| `Chizhik_ALL_PRODUCTS.csv` | plu, name, price, weight, parent_category, in_stock, product_url |
| `Magnit_ALL_PRODUCTS.csv` | product_url, name, price_rub, weight_or_volume, category, stock_status |
| `5ka_ALL_PRODUCTS.csv` | plu, name, price, weight, parent_category, in_stock, url |

```sh
python3 compare_groceries.py
```

Open `grocery_dashboard.html` in a browser. Run the command again after updating the CSV files. The logo and basket editor code are loaded from `assets/` and embedded in the generated page.

For static hosting, generate the page in the publishing directory and upload that directory to your hosting provider.

```sh
mkdir -p dist
python3 compare_groceries.py --folder product_lists --output dist/index.html
```

Store scrapers are in `parsers/`, and helper scripts are in `service_scripts/`. Install their dependencies separately.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Reading the results

- Select a basket and a price comparison method. Each of the four cards sorts stores by the cost of the selected basket. Totals cover the entire selected set. The cheapest complete basket is selected from stores with every ingredient available. The summary lists missing items for each store.
- Prices normalized to a common quantity allow packages of different sizes to be compared. Tooltips show the original name, package size, price, and link. Prices reflect the catalog snapshot at the time of collection.
- The matching-products scatter plot compares two stores. Names are matched after cleaning and through reviewed spelling variations. For each point, prices are normalized to the same weight, volume, or number of pieces.
- Expand the catalog processing statistics to inspect rows excluded for the listed reasons.

## Custom baskets

Click “Создать свою корзину” (“Create your own basket”), enter a name, and add ingredients individually or separated by commas. Suggestions offer categories with predefined selection rules. For a custom name, the search looks for every entered word in available product names and selects the compatible unit of measurement with the widest store coverage. You can inspect the original offers in the table.

The catalog index is embedded in the HTML. Basket names and ingredients are saved in the browser's local storage. To access saved baskets, open the page at the same address in the same browser. Persistence in private browsing or with local storage disabled depends on browser settings.

## Estimated dairy conversions

For plain milk, kefir, sour cream, and cream with a stated fat content of up to 40%, the generator estimates density at 15.5 °C using a formula from the Dairy Processing Handbook. The nonfat portion is assumed to contain 9% solids because the CSV files do not provide the full composition.

ρ = 100 / (F / 0.93 + S / 1.608 + 100 − F − S), where S = 0.09 × (100 − F) and F is the fat percentage. Density is expressed in kg/L. Mass = volume × ρ, and volume = mass / ρ. For fermented dairy products, this is an approximation.

Estimated package sizes and prices are marked with an asterisk. Tooltips show the formula and its parameters, and the original values are preserved. This model is not applied to coconut, condensed, powdered, or whipped cream. If the title and package-size field differ by more than 10% after conversion, the offer is excluded.

The formula comes from the [Tetra Pak Dairy Processing Handbook](https://dairyprocessinghandbook.tetrapak.com/chapter/chemistry-milk).
