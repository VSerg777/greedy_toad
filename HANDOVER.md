# Greedy Toad handover

Updated on 10 December 2026. Project directory is `/Users/sergei/Documents/Codex/greedy_toads`.

## Resume here

The project generates a standalone Russian-language grocery comparison dashboard for Chizhik, Magnit, and Pyaterochka. All requested edits through the two conditional density footnotes are implemented. The next session should read this file before changing the generator.

No background process is required to keep the dashboard working. Closing the terminal is safe. Custom baskets are stored in the user's browser, so use the same browser and page address to retain access to them.

## Files and commands

| Path | Purpose |
| --- | --- |
| `compare_groceries.py` | CSV ingestion, classification, normalization, embedded HTML/CSS/JavaScript, dashboard generation |
| `assets/basket-editor.js` | Custom basket editor and browser-side ingredient search, embedded during generation |
| `assets/logo.png` | Current logo, embedded during generation |
| `product_lists/Chizhik_ALL_PRODUCTS.csv` | Chizhik source catalog |
| `product_lists/Magnit_ALL_PRODUCTS.csv` | Magnit source catalog |
| `product_lists/5ka_ALL_PRODUCTS.csv` | Pyaterochka source catalog |
| `grocery_dashboard.html` | Local generated dashboard |
| `dist/index.html` | Generated dashboard for static hosting / Deploya |
| `merge_products.py` | Merge the three CSV files while preserving their columns |
| `product_lists/ALL_SHOPS_PRODUCTS.csv` | Merged CSV output, separate from dashboard inputs |
| `parsers/` | Store scrapers |
| `service_scripts/` | Scraper helpers |
| `README.md` | English project documentation |

Generate both HTML outputs after editing source code or updating catalogs.

```sh
cd /Users/sergei/Documents/Codex/greedy_toads
.venv/bin/python compare_groceries.py
.venv/bin/python compare_groceries.py --output dist/index.html
cmp grocery_dashboard.html dist/index.html
```

The generator uses the Python standard library. The existing `.venv` is usable without activation. To activate it for scraper work, run `source .venv/bin/activate`. Scraper dependencies are in `requirements.txt`.

The generator supports `--folder` for alternative CSV inputs and `--output` for an alternative HTML destination. Ensure the output directory exists first.

For Deploya, upload `dist/index.html` as the root `index.html`, or upload the contents of `dist`. An archive containing an extra enclosing directory caused a missing-index error previously. There is currently no deployment ZIP, and there should be no `assets/index.html`. Everything required to display the dashboard is embedded in the HTML.

Merge catalogs with `python3 merge_products.py`. This creates `product_lists/ALL_SHOPS_PRODUCTS.csv`, adds `shop`, preserves original fields, and copies Magnit's `category` into `parent_category`. Dashboard generation continues reading the three individual catalogs. The combined CSV can become stale until the merge command is rerun.

## Current dashboard behavior

- On opening or refreshing the page, select `Борщ по Минсельхозовски`, use minimum prices, and scroll to the top.
- `Default` contains 26 categories. Chicken breast, pork cuts, pork mince, and chicken wings were removed from this basket. Their categories remain available elsewhere.
- `Вителло тоннато`, `Консервы и специальные продукты`, `Консервы`, and `Завтраки` were removed from the basket menu. Their underlying product categories remain available where implemented.
- Other recipe baskets are defined in `BASKETS`. Additional menu sets include `Чай и кофе`, `Сладости`, and `Фрукты и соки`. Preserve Russian names and the capital M in `Макарошки…`.
- Each basket-table product has a checked checkbox. Disabling it excludes that ingredient from totals, completeness checks, examples, and savings charts while retaining its row. Header buttons `Вкл. все` and `Выкл. все` apply to the current basket. Checkbox state is separate per basket and resets on page reload.
- Only stores with every enabled ingredient receive a complete basket total. The headline lists missing ingredients and identifies the cheapest complete basket. It also suggests disabling missing products, followed by a blank line. Savings compare the cheapest complete basket with the nearest and most expensive complete baskets.
- The four price scenarios sort stores by basket cost. The two savings charts sit side by side on wide screens and identify both stores being compared.
- The headline font fits a fixed, compact area and shrinks for long text. Tables wrap within the page, using labeled cards on small screens.
- Missing prices show `Нет в наличии` if a matching product exists but is out of stock. Otherwise they show an em dash. Out-of-stock products never contribute to totals.
- All matching offers appear in product hints. Minimum mode sorts hints by ascending normalized price, maximum mode by descending normalized price. Hints contain original name, listed size, price, product link, and relevant selection labels. They omit conversion calculations.
- Price badges use pastel relative rankings. Store labels use distinct colors. The cheapest scatter-detail offer has a large bright green checkmark.
- The statistics table is inside `Методика и состав каталогов`. Nonzero exclusion counts have clickable/hoverable details for supported reasons, including `Расхождение в фасовке` and `Несовместимые единицы`.
- Clicking outside an expanded product hint closes it on touch devices. A circular up-arrow button appears after scrolling.
- `Про бухло` is a collapsed section after the methodology. Its confirmation dialog has Yes/No buttons and a line break before `Верим на слово`. Preserve the supplied Russian copy.

## Classification and normalization rules

All supported package sizes participate. Normalize prices to the category's comparison quantity instead of excluding packages outside a common size band. The old `Вне выбранного диапазона фасовок` exclusion no longer applies.

Milk and butter accept any fat percentage under their category rules. Tomatoes and cherry tomatoes are separate. Sweet potatoes are excluded from potatoes. Beef steaks are separate from regular beef. Stewed beef and stewed pork share `Тушёнка`, including aliases in custom basket search.

Tea in liters or milliliters is a ready-made tea drink. Tea labeled `25пак` contains 25 bags, with separate black, green, and herbal/fruit bagged-tea categories. Counts can also be extracted from packaging such as `100х2г`. Bagged tea compares by bag count, dry loose tea by weight, and ready-made tea by volume.

The product definitions are in `STAPLES`, `RECIPE_ITEMS`, `SPECIAL_ITEMS`, `EXTRA_ITEMS`, `CANNED_ITEMS`, `READY_TEA`, and `TEA_BAGS`. Group labels are user-facing. Preserve comparison quantities when changing display groups. Classification precedence matters because each row enters one category.

Scatter matching uses cleaned names and reviewed name aliases, groups different sizes into a common unit, and normalizes prices before plotting. A scatter match does not require the original package sizes to be equal.

## Estimated dairy conversions and latest request

`dairy_density` and `pack_size` support approximate weight/volume conversion for plain milk, kefir, sour cream, and cream with stated fat content up to 40%. `Обезжиренный` is treated as 0%. Infant kefir with stated fat content is also supported. Coconut, condensed, powdered, and whipped products require separate treatment.

Density model at 15.5 °C uses F as fat percentage and assumes 9% solids in the nonfat portion.

```text
S = 0.09 × (100 − F)
ρ = 100 / (F / 0.93 + S / 1.608 + 100 − F − S)   [kg/L]
mass = volume × ρ
volume = mass / ρ
```

The underlying component-density formula is documented at https://dairyprocessinghandbook.tetrapak.com/chapter/chemistry-milk. The assumed solids content is a project approximation. Fermented products have additional uncertainty from composition and air. If title and size-field values disagree by more than 10% after conversion, the product remains excluded.

Estimated records carry `estimated` and an explanatory `basis`. These remain available in the embedded data. Visible table cells and hints show a larger red asterisk, without the lengthy formula or conversion basis text.

**Latest completed change** — the full explanation is duplicated below both product tables, using `.density-note`. Both footnotes are visible only when an enabled ingredient in the current basket has an estimated offer. Their visibility updates in `render()`. The explanation is no longer duplicated inside the methodology section. Keep this condition and placement when editing the UI.

## Browser persistence and search

Custom baskets are stored under `greedy-toad.baskets.v1` in localStorage. They are restored into the menu but do not override the initial selected basket. Built-in baskets cannot be deleted. Custom baskets support comma-separated ingredients, duplicate detection, removable chips, save/cancel, and deletion.

The embedded `search_index` contains available catalog offers. Known ingredient aliases resolve to predefined categories. Arbitrary search requires all input words to occur in product-name tokens and chooses one compatible measurement unit based on store coverage. This is literal matching and can miss inflections or broad ingredient names. It should not be described as unrestricted semantic search.

## Validation and known limitations

Both generated files matched byte-for-byte after the latest build. JavaScript syntax, footnote placement, normalization calculations, custom basket lifecycle, checkbox isolation, and minimum/maximum hint order were checked during development. Catalog audit detail counts were reconciled with counters.

Full visual verification remains incomplete. Earlier browser launching was blocked by the macOS sandbox, and the computer-use browser host was unavailable. Recheck desktop and mobile layouts when browser access is available.

Some volume-only products still cannot join mass-based categories. Examples include canned peas in ml and yogurt with fruit in ml. Their density cannot be inferred reliably from fat content alone. No generic ml-to-g conversion was introduced for these products.

The CLI's printed totals still describe shared Default categories, while the browser calculates complete selected baskets. Do not treat CLI totals as the browser's full-basket result when ingredients are missing.

Some wording in README may lag recent UI details. Parser hash comments were translated to English, preserving executable tokens and string literals. A Russian function docstring in the Chizhik scraper was preserved during that comments-only edit.

At handover, `git status --short` was clean before this notes file was created. Last observed commit was `15a7edc updates in dashboard construction`. Do not assume changes need committing without checking current status. CSV inputs and generated HTML are ignored by Git. `assets/logo.png` and `assets/basket-editor.js` are explicitly allowed by `.gitignore`.
