# Greedy Toad handover

Updated after the parser consolidation, smart search rename and dashboard recovery. Paths below are relative to the project root. See [README.md](README.md) for environment setup.

## Start here

```sh
.venv/bin/python smart_dashboard.py
```

Open [the live dashboard](http://127.0.0.1:8765/). Keep the process running. Use `--port 8766` for another instance. The launcher recognizes an existing dashboard on the same port and reports its model. Restart the process for Python, assets or panel changes. A browser refresh picks up a stable set of changed CSVs. The app binds to loopback and uses local Ollama at `127.0.0.1:11434` with `qwen3:4b` by default. Keep the model local per the current project decision.

### Which file does what?

| Source | Responsibility |
| --- | --- |
| [smart_dashboard.py](smart_dashboard.py) | HTTP server, snapshot refresh, Russian and English catalog search, meal planning and structured Ollama calls |
| [grocery_catalog.py](service_scripts/grocery_catalog.py) | Store schemas, normalization, stock, comparison rules, price statistics, matching and shared page template |
| [catalog_groups.py](service_scripts/catalog_groups.py) | Extra comparison rules, fresh produce checks, piece-count variants and department mapping |
| [smart_search/panel.html](smart_search/panel.html) and [smart_search/ui.js](smart_search/ui.js) | Live search controls, history, model progress, offer choices and basket updates |
| [assets/basket-editor.js](assets/basket-editor.js) and [assets/greedy_toad_logo.png](assets/greedy_toad_logo.png) | Saved basket editor and logo embedded in the page |
| [smart_search.py](smart_search.py) → [smart_search.html](smart_search.html) | Optional offline keyword search built from the three core CSVs. Run `.venv/bin/python smart_search.py` to refresh it. |
| [service_scripts/_run_parsers.py](service_scripts/_run_parsers.py) and [service_scripts/_parser_output.py](service_scripts/_parser_output.py) | Store launcher, common logs, CSV/JSON writers and deduplication |
| [product_lists/merge_products.py](product_lists/merge_products.py) | Optional three-store export to `product_lists/ALL_SHOPS_PRODUCTS.csv`. The dashboard reads individual shop files. |

The old standalone comparison generator was deleted intentionally. The import and display logic that the live dashboard depended on now lives in `service_scripts/grocery_catalog.py`. Recovery used the last Git source together with the newer local CPython 3.11 cache. The recovered functions, catalog constants and HTML template were checked against that cache before correcting filename case. The generator CLI was omitted. The project runs from source and can recreate its caches. The hosted page is assembled in memory. The offline HTML and the `smart_search/` UI folder have separate roles.

## Catalog collection

Run `.venv/bin/python service_scripts/_run_parsers.py` for sequential collection. It stops on the first failure. Add `--parallel` to launch all four, wait for their exit codes and report failures. Both modes check that the configured scripts exist before launching any. Run a single store from the project root with `.venv/bin/python` followed by the script path below.

| Store | Parser | Combined CSV under `product_lists/` | Setup |
| --- | --- | --- | --- |
| Чижик | [chizhik_shop_scraper.py](parsers/chizhik_shop_scraper.py) | `CHIZHIK_ALL_PRODUCTS.csv` | [Create profile](service_scripts/chizhik_create_profile.py) |
| Магнит | [magnit_shop_sraper.py](parsers/magnit_shop_sraper.py) | `Magnit_ALL_PRODUCTS.csv` | [Create profile](service_scripts/magnit_create_profile.py) |
| Пятёрочка | [5ka_shop_scraper.py](parsers/5ka_shop_scraper.py) | `5_KA_ALL_PRODUCTS.csv` | [Create profile](service_scripts/5ka_create_profile.py) |
| Лента | [lenta_shop_scraper.py](parsers/lenta_shop_scraper.py) | `LENTA_ALL_PRODUCTS.csv` | HTTP collector using `LENTA_STORE_ID`, `LENTA_CHANNEL` and `LENTA_BRAND` |

- [The separate Перекрёсток parser](parsers/perekrestok_shop_scraper.py) and its [profile helper](service_scripts/perekrestok_create_profile.py) stay outside the active stores. The launcher uses an explicit allowlist to keep that choice stable.
- Browser profiles live in `service_scripts/profiles/chrome_profile_*`. Session state belongs in `service_scripts/*_state.json`, including when the helpers run from a different working directory. Chrome must be available to the browser collectors. The [5ka](service_scripts/get_5ka_shops_and_categories.py) and [Чижик](service_scripts/get_chizhik_shops_and_categories.py) category helpers assist with category maintenance.
- Each parser writes under `product_lists/results_<shop>/`, including `_run.log`. The dashboard consumes the top-level CSVs.
- The three core CSVs are required. Лента is optional and starts unchecked. Other optional shops are listed in `ADDITIONAL_CATALOGS`. Explicitly unavailable offers are excluded. Rows with missing stock can participate in the live comparison. Magnit stock is unknown in the current snapshot.
- The server checks file identity, size and modification time on page and planning requests. It publishes the HTML and search planner together after a stable read. Refresh any open tab after collection. A missing required file can cause a 503 until restored.
- Run `.venv/bin/python product_lists/merge_products.py` for the standalone export. It preserves store columns, adds `shop` and maps Magnit category into the common category field. The default input directory is the script’s own folder. The dashboard does not depend on this export.

### Project paths after the moves

- The launcher is [service_scripts/_run_parsers.py](service_scripts/_run_parsers.py). The shared writer is [service_scripts/_parser_output.py](service_scripts/_parser_output.py). All five store scripts import the helper from `service_scripts`. Direct launches resolve the project root from the script's location. Keep both directories together when moving this project.
- Both launcher modes use `parsers/` and the four current filenames. The Magnit filename in the table matches its exact spelling on disk. Profile setup messages and the merge utility now point to the current script and CSV names. The project declares the HTTP client's `requests` dependency.
- Four existing Chrome data directories moved intact into `service_scripts/profiles/`. Their names are `chrome_profile_5ka`, `chrome_profile_chizhik`, `chrome_profile_lenta` and `chrome_profile_perekrestok`. All seven persistent-browser call sites use paths relative to the project root. The current Лента scraper uses HTTP directly. Magnit uses Selenium and saved shop state.
- All four session JSONs remain directly under `service_scripts/`. The project state files and Chrome's preference files contained no old profile paths. Browser data and session state are private runtime files. The ignore rules cover the new folder and newly created state files.

- [service_scripts/catalog_groups.py](service_scripts/catalog_groups.py) contains the rules used to decide which products can be compared and how to browse them. [service_scripts/grocery_catalog.py](service_scripts/grocery_catalog.py) applies those rules to the CSVs, calculates prices and renders the page. Both import through the `service_scripts` package. The renderer resolves [the renamed PNG](assets/greedy_toad_logo.png) and the basket editor from the project root.

### Safe CSV publication and session handling

1. [_parser_output.py](service_scripts/_parser_output.py) refreshes the store’s working directory and log. The previous top-level catalog stays readable throughout the run. Each scraper writes a deduplicated candidate with the same basename inside its own results directory.
2. On normal exit, the shared helper reads the candidate, checks the expected header, CSV row structure and product names, then counts rows and usable offers. An offer needs a positive finite price and no explicit out-of-stock flag. Unknown availability counts for this check.
3. Missing, empty and unusable exports fail. A drop of **more than 25%** in either count against the previous readable export also stops publication. The 25% guard is a project assumption. It permits ordinary store changes. A malformed previous CSV allows a fresh validated export with a warning.
4. Publication uses a temporary file beside the live CSV and a single atomic replacement. An exception, cancellation or validation failure preserves the current shop CSV. Лента also signals a failed run for a missing category tree or a category request that failed after retries. Other stores can still skip individual categories. The volume guard cannot detect every small omission.
5. On rejection check `_run.log` and the candidate under `product_lists/results_<shop>/` before the next collection clears that directory. Check shop selection, category failures and API changes. Compare counts to the last working export. The safeguard applies independently to each shop. A parallel refresh can contain a mix of successful new and older snapshots.
6. All four `service_scripts/*_state.json` files remain local and ignored. The three previously tracked files have staged index removals. Inspect names with `git ls-files 'service_scripts/*_state.json'`. Prior commits still contain session data. Replace any shared sessions before publication. The profile helpers no longer print raw cookie values.

## Smart search and comparison

- Smart search opens first. The predefined and custom basket controls operate in their own mode. Only checked shops contribute to displayed offers, coverage and comparisons. The three core stores start selected. A user can select Лента or another imported shop.
- Russian and English are detected automatically. Commas and semicolons separate products. Decimal commas survive splitting. An intact phrase such as `томатный сок` or `оливковое масло` retains its modifiers. Broad requests such as `масло, молоко` get separate lists of choices. Egg grades С0, С1 and С2 can cross brands. Laundry and dishwashing products use distinct matching rules.
- Each new search clears earlier items and prices, cancels the previous browser request and shows a progress bar. Up to 20 recent queries persist in browser local storage. The search history occupies two visible rows.
- `POST /api/plan` supports `catalog`, `plan` and `refine`. Catalog matches appear first. Meals can invoke Ollama for a shopping list. The background pass validates alternative names against actual offers and keeps the basket editable. The progress bar remains visible through this pass. If refinement fails, direct catalog matches stay available.
- Additional products from mixed requests are checked automatically. The hint explains that users can uncheck them. Preserve earlier choices during background updates. Options with zero offers in active shops are hidden. The linked product card opens in a new tab.
- The smart basket recalculates as selections change. It also shows a split shopping list based on each line’s cheapest offer. Compare this estimate with complete single-store totals. No model supplies the prices.
- Selectors show comparable types, specific products and extra suggestions. For one dish the title includes a colon before its name. Saved searches and basket names stay in the current browser and origin.
- Smart comparison uses the largest pack contributing to the selected metric across active shops. Minimum and maximum include ties. Median uses the central one or two offers. Average uses all offers. The steps are 100, 200, 250, 500, 750 and 1,000 g or ml, then whole kilograms or litres. A low-price comparison of 800 and 900 ml milk uses 1 L. Preset recipes retain their specified quantities.
- The comparison chart follows store offers. Чижик and Пятёрочка reserve shared PLUs before normalized-name matching. Incompatible units on a shared PLU trigger a pack warning. Other pairs use cleaned names and reviewed aliases. Compact zoom and fit controls sit above the plot. The audit table gives a definition for each group and details for nonzero counts. Products assigned only a department can still appear in search.

### Predefined and custom baskets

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

Custom baskets are saved by [assets/basket-editor.js](assets/basket-editor.js). Its ingredient matcher uses aliases and word matching. The live planner also supports catalog-wide searches, department browsing and specific offers. Preserve both interfaces when changing the search index.

## Classification and normalization rules

All supported package sizes participate. Normalize prices to the category's comparison quantity instead of excluding packages outside a common size band. The old `Вне выбранного диапазона фасовок` exclusion no longer applies.

Milk and butter accept any fat percentage under their category rules. Tomatoes and cherry tomatoes are separate. Sweet potatoes are excluded from potatoes. Beef steaks are separate from regular beef. Stewed beef and stewed pork share `Тушёнка`, including aliases in custom basket search.

Tea in liters or milliliters is a ready-made tea drink. Tea labeled `25пак` contains 25 bags, with separate black, green, and herbal/fruit bagged-tea categories. Counts can also be extracted from packaging such as `100х2г`. Bagged tea compares by bag count, dry loose tea by weight, and ready-made tea by volume.

The product definitions are in `STAPLES`, `RECIPE_ITEMS`, `SPECIAL_ITEMS`, `EXTRA_ITEMS`, `CANNED_ITEMS`, `READY_TEA`, and `TEA_BAGS`. Group labels are user-facing. Preserve comparison quantities when changing display groups. Classification precedence matters because each row enters one category.

The classification table currently contains 589 unique comparison names across 33 groups. All 17 built-in basket definitions resolve to existing comparison names. Broad shop departments and comparison groups are separate. For example, mozzarella remains searchable in cheese. Eggs have their own section. Vegetables, mushrooms and greens share a section.

## Estimated dairy conversions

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

The explanation is duplicated below both product tables, using `.density-note`. Both footnotes are visible only when an enabled ingredient in the current basket has an estimated offer. Their visibility updates in `render()`. The explanation is no longer duplicated inside the methodology section. Keep this condition and placement when editing the UI.

## Snapshot review

The four current files contain 40,431 source rows. The search planner exposes 42 departments. The live search index covers 40,255 entries. Чижик has 176 explicitly unavailable rows. All 4,163 Магнит rows have unknown stock. The active offer index contains 14,144 rows tied to comparison lines. A department-only match is searchable even if it cannot be normalized into a predefined comparison line.

The Чижик and Пятёрочка chart has 104 points. Shared PLUs account for 79 of them. The other 25 use title matching. These counts describe the checked snapshot and will change with subsequent imports.

## Validation after the renames

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python service_scripts/_run_parsers.py --help
.venv/bin/python smart_dashboard.py --help
```

- [Catalog tests](tests/test_catalog_sections.py) use temporary CSVs and controlled model replies. [Project path tests](tests/test_project_paths.py) check both launch modes with mocked subprocesses and compare each parser’s output path with the dashboard input including filename case.
- Tested Russian and English catalog requests, including `молоко 2.5%`, `морковь`, `яйца С1`, `гель для стирки` and `milk`. Chrome displayed 1 L for minimum-price milk and switched coverage from 3/3 to 4/4 after enabling Лента. The browser check used an empty refinement response to isolate catalog behavior. A separate local refinement request returned HTTP 200 from the local model integration. Live store collection was skipped to preserve the current files.
- The merge helper read 11,116 source rows in an isolated output location. The offline generator wrote `smart_search.html` in a temporary project. The existing offline snapshot can have older prices.

- Sixteen unit tests passed, including asset embedding and [CSV publication tests](tests/test_parser_output.py). Each of the five scraper modules loaded independently from an unrelated working directory and resolved the moved output helper correctly. The real sequential and parallel launch commands were checked with mocked processes. All four original directory identities were preserved on disk during the move. Browser sign-in and live store scraping remain untested after relocation.

- Tested the validated publication path with copies of all four current store CSVs. The copies matched byte for byte. Interruption, missing output, malformed CSV, zero usable prices, a sharp row-count drop and a simulated disk failure all kept the last live snapshot in temporary test directories. Chrome decoded the renamed 2048 × 2048 logo and displayed the four-shop search with no JavaScript errors.

## Review priorities

1. **Protect historic sessions.** If the old commits were shared, sign out the exposed store sessions, generate new local profiles, and coordinate cleanup of Git history before publishing.
2. **Detect partial categories.** Record the expected and collected category counts per store. Test the launcher with a simulated category failure and a realistic stock change.
3. **Expose stock uncertainty.** Every current Магнит row carries unknown availability. Offer a confirmed-stock filter alongside the existing notice. Show catalog age and store identity next to the comparison.
4. **Make a fresh install reproducible.** Verify new modules, scripts, tests and moved files are added together in the next commit. The input catalogs live outside Git. Keep a small example dataset for a clean checkout and pin the tested dependencies.
5. **Reduce load time.** The current page embeds roughly 30 MB of catalog data, evidence, comparisons and assets. Measure the first render separately from model time. Consider fetching detailed offers and scatter data on demand.
6. **Prevent rule drift.** The custom basket editor still skips the 250 step. Share the numeric steps across the three comparison paths and test them in the browser. Add fixtures for lowest-price deduplication, PLU priority, stock flags, CSV replacement, model timeouts and abandoned searches.
7. **Keep the server local.** A public version needs a deployment plan for the Python API and model capacity. Limit concurrent model jobs, cache repeated requests by catalog version, and test failure behavior before exposing it to visitors.
