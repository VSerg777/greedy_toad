"""
Lenta (lenta.com) catalog scraper.

Uses the internal API gateway:
  Base: https://lenta.com/api-gateway/v1

Endpoints:
  POST /catalog/categories   — category tree
  POST /catalog/items        — product feed (paginated with limit/offset)

The script loads the session saved by lenta_create_profile.py
(cookies + localStorage + X-Store-Slug) so the selected shop/region is used.

Notes:
  * Qrator blocks plain HTTP clients. Every API call is executed from inside
    the browser via page.evaluate(fetch) after the JS challenge has passed.
  * X-Store-Slug is sent as a header on every request.
  * If LENTA_PROXY is set, the browser is launched through that proxy.
"""
import asyncio
import json
import os
import re
from pathlib import Path

from patchright.async_api import async_playwright

from parser_output import deduplicate_plu, log, log_summary, run_output, write_csv, write_json

# ==========================================
# PROJECT PATHS
# ==========================================
PROJECT_ROOT = Path(__file__).resolve().parents[1]  # greedy_toads/
COMBINED_RESULTS = PROJECT_ROOT / "product_lists" / "LENTA_ALL_PRODUCTS.csv"
STATE_JSON = PROJECT_ROOT / "service_scripts" / "lenta_state.json"
RESULTS_DIR = PROJECT_ROOT / "product_lists" / "results_lenta"

# ==========================================
# API
# ==========================================
API_BASE = "https://lenta.com/api-gateway/v1"
API_HEADERS_BASE = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Content-Type": "application/json",
    "Origin": "https://lenta.com",
    "Referer": "https://lenta.com/",
}

# ==========================================
# OUTPUT
# ==========================================
FIELDNAMES = [
    "parent_category", "plu", "name", "price",
    "weight", "rating", "image", "in_stock", "url",
]

LIMIT = 40           # Lenta caps per-page at ~40 items
MAX_PAGES = 100      # safety cap per category
MAX_DEPTH = 4        # recursion depth for subcategories

PROXY = os.environ.get("LENTA_PROXY") or None

# ==========================================
# HELPERS
# ==========================================
def clean_text(value):
    if not value:
        return ""
    return " ".join(str(value).split())


def extract_price(item):
    """Extract a numeric price from common Lenta item fields."""
    for key in ("price", "priceValue", "priceRub", "finalPrice", "currentPrice"):
        val = item.get(key)
        if val is None:
            continue
        try:
            if isinstance(val, dict):
                for sub in ("value", "amount", "price"):
                    if sub in val and val[sub] is not None:
                        return float(val[sub])
            else:
                # Integers may be kopecks.
                if isinstance(val, int) and val > 1000:
                    return round(val / 100, 2)
                return float(val)
        except (TypeError, ValueError):
            continue
    return None


def extract_products(data, parent_name=""):
    """
    Recursively extract product-like dicts from a Lenta API response.

    Typical feed shape:
      { "items": [ { "sku": ..., "name": ..., "price": ..., ... }, ... ],
        "total": 1234 }
    """
    items = []

    if isinstance(data, dict):
        # Product detection.
        if ("sku" in data or "id" in data) and ("name" in data or "title" in data):
            name = clean_text(data.get("name") or data.get("title"))
            sku = data.get("sku") or data.get("id")

            if name and sku is not None:
                # URL: prefer slug-sku, fall back to sku.
                slug = (
                    data.get("slug")
                    or data.get("urlSlug")
                    or data.get("seoSlug")
                    or data.get("code")
                )
                if slug and sku:
                    url = f"https://lenta.com/product/{slug}-{sku}/"
                elif sku:
                    url = f"https://lenta.com/product/{sku}/"
                else:
                    url = data.get("url")

                weight = (
                    data.get("weight")
                    or data.get("weightText")
                    or data.get("weightUnit")
                    or data.get("measure")
                )
                if isinstance(weight, (int, float)):
                    weight = str(weight)

                rating = None
                r = data.get("rating")
                if isinstance(r, dict):
                    rating = r.get("rating_average") or r.get("value") or r.get("average")
                elif isinstance(r, (int, float)):
                    rating = r

                image = None
                img = data.get("image")
                if isinstance(img, str):
                    image = img
                elif isinstance(img, dict):
                    image = img.get("url") or img.get("src") or img.get("original")
                if not image:
                    images = data.get("images")
                    if isinstance(images, list) and images:
                        first = images[0]
                        if isinstance(first, str):
                            image = first
                        elif isinstance(first, dict):
                            image = first.get("url") or first.get("src")

                in_stock = data.get("available")
                if in_stock is None:
                    in_stock = data.get("inStock")
                if in_stock is None:
                    in_stock = data.get("isAvailable")
                if in_stock is None:
                    status = str(data.get("status", "")).lower()
                    if "нет" in status or "out" in status:
                        in_stock = False
                    elif "в наличии" in status or "in" in status:
                        in_stock = True

                items.append(
                    {
                        "parent_category": parent_name,
                        "plu": str(sku),
                        "name": name,
                        "price": extract_price(data),
                        "weight": weight,
                        "rating": rating,
                        "image": image,
                        "in_stock": in_stock,
                        "url": url,
                    }
                )
                return items  # do not recurse into a product

        # Recurse.
        for key, value in data.items():
            if isinstance(value, (dict, list)):
                sub_parent = parent_name
                if isinstance(value, dict) and "name" in value and "sku" not in value and "id" not in value:
                    sub_parent = clean_text(value.get("name")) or parent_name
                items.extend(extract_products(value, sub_parent))

    elif isinstance(data, list):
        for entry in data:
            items.extend(extract_products(entry, parent_name))

    return items


async def fetch_json(page, method, path, body=None, store_slug=None, retries=3):
    """Call the Lenta API from inside the browser context."""
    url = f"{API_BASE}{path}"
    headers = dict(API_HEADERS_BASE)
    if store_slug:
        headers["X-Store-Slug"] = store_slug

    payload = {"method": method, "url": url, "headers": headers, "body": body}

    for attempt in range(retries):
        try:
            result = await page.evaluate(
                """
                async (params) => {
                    try {
                        const response = await fetch(params.url, {
                            method: params.method,
                            headers: params.headers,
                            body: params.body ? JSON.stringify(params.body) : undefined,
                            credentials: 'include'
                        });
                        const text = await response.text();
                        if (!response.ok) {
                            return { error: response.status, body: text.substring(0, 500) };
                        }
                        try {
                            return JSON.parse(text);
                        } catch (e) {
                            return { error: 'parse', body: text.substring(0, 500) };
                        }
                    } catch (e) {
                        return { error: 'network', body: String(e) };
                    }
                }
                """,
                payload,
            )
        except Exception as exc:
            result = {"error": "exception", "body": str(exc)}

        if isinstance(result, dict) and "error" in result:
            err = result["error"]
            retryable = err == "network" or (isinstance(err, int) and (err >= 500 or err == 429))
            if retryable and attempt < retries - 1:
                wait = 2 ** attempt
                log(f"  ⟳ Повтор {attempt + 1}/{retries} через {wait}s (err={err})")
                await asyncio.sleep(wait)
                continue
            return result

        return result

    return result


# ==========================================
# CATEGORY TREE
# ==========================================
def flatten_categories(tree_response):
    """
    Flatten the /catalog/categories response into a list of
    (category_id, category_name, full_path).

    Lenta's tree is nested under 'items' with children in 'subCategories'
    or 'children' (depending on API version).
    """
    result = []

    def walk(node, path):
        if isinstance(node, dict):
            cat_id = node.get("id") or node.get("categoryId")
            cat_name = clean_text(node.get("name") or node.get("title"))

            if cat_id is not None and cat_name:
                current_path = path + [cat_name]
                result.append((cat_id, cat_name, current_path))
            else:
                current_path = path

            for child_key in ("subCategories", "children", "items", "categories"):
                children = node.get(child_key)
                if isinstance(children, list):
                    for child in children:
                        walk(child, current_path)

        elif isinstance(node, list):
            for item in node:
                walk(item, path)

    if isinstance(tree_response, dict):
        items = tree_response.get("items") or tree_response.get("content") or tree_response.get("categories")
        if isinstance(items, list):
            for item in items:
                walk(item, [])
        else:
            # Fallback: walk the whole response.
            walk(tree_response, [])

    return result


# ==========================================
# FETCH PRODUCTS FOR ONE CATEGORY
# ==========================================
async def fetch_category_products(page, category_id, category_path, store_slug):
    """Fetch all products for a category via /catalog/items with pagination."""
    all_products = []
    offset = 0
    page_num = 1
    parent_name = " > ".join(category_path) if category_path else str(category_id)

    while page_num <= MAX_PAGES:
        body = {
            "categoryId": int(category_id) if str(category_id).isdigit() else category_id,
            "limit": LIMIT,
            "offset": offset,
            "sort": {"type": "popularity", "order": "desc"},
            "includeRestricted": False,
        }

        log(f"  📄 {parent_name}: страница {page_num} (offset={offset})")
        data = await fetch_json(page, "POST", "/catalog/items", body=body, store_slug=store_slug)

        if isinstance(data, dict) and "error" in data:
            log(f"  ⚠️ Ошибка items: {data['error']} — {str(data.get('body', ''))[:200]}")
            break

        products = extract_products(data, parent_name=parent_name)
        if not products:
            log(f"  ✅ {parent_name}: пустая страница (offset={offset})")
            break

        all_products.extend(products)
        log(f"     +{len(products)} (всего {len(all_products)}, offset={offset})")

        # Stop conditions.
        total = None
        if isinstance(data, dict):
            total = data.get("total") or data.get("totalCount")
        if isinstance(total, int) and offset + len(products) >= total:
            log(f"  ✅ Достигнут total={total}.")
            break
        if len(products) < LIMIT:
            log("  ✅ Последняя страница.")
            break

        offset += LIMIT
        page_num += 1

    return all_products


# ==========================================
# MAIN
# ==========================================
async def wait_for_qrator(page, timeout_ms=20000):
    """Give the browser time to clear the Qrator JS challenge."""
    try:
        await page.wait_for_load_state("networkidle", timeout=timeout_ms)
    except Exception:
        pass

    for _ in range(30):
        cookies = await page.context.cookies()
        if any(c["name"] == "qrator_jsid" for c in cookies):
            return True
        await page.wait_for_timeout(500)
    return False


async def main():
    log("🚀 LENTA SCRAPER ЗАПУЩЕН")
    log(f"📂 Результаты: {RESULTS_DIR}")
    log(f"📄 Общий файл: {COMBINED_RESULTS}")

    if not STATE_JSON.exists():
        log(f"❌ Файл сессии не найден: {STATE_JSON}")
        log("   Сначала запустите lenta_create_profile.py и выберите магазин.")
        return

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    with open(STATE_JSON, "r", encoding="utf-8") as f:
        state = json.load(f)

    store_slug = state.get("store_slug")
    if not store_slug:
        log("⚠️ В состоянии нет store_slug. API может отвечать без учёта магазина.")

    all_categories_data = {}

    launch_kwargs = dict(
        user_data_dir="./chrome_profile_lenta",
        channel="chrome",
        headless=False,
        viewport={"width": 1440, "height": 900},
    )
    if PROXY:
        launch_kwargs["proxy"] = {"server": PROXY}
        log(f"🌐 Используем прокси: {PROXY}")

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(**launch_kwargs)

        # ---- Restore cookies ----
        cookies = state.get("cookies", [])
        if cookies:
            await context.add_cookies(cookies)
            log(f"✅ Восстановлено {len(cookies)} cookie.")

        # ---- Restore localStorage ----
        origins = state.get("origins", [])
        ls_items = []
        for origin in origins:
            if origin.get("origin") == "https://lenta.com":
                ls_items = origin.get("localStorage", [])
                break

        page = context.pages[0] if context.pages else await context.new_page()

        if ls_items:
            log("🌐 Применяем localStorage...")
            await page.goto("https://lenta.com/", wait_until="domcontentloaded")
            await page.wait_for_timeout(1500)

            js_ls_data = {item["name"]: item["value"] for item in ls_items}
            await page.evaluate(
                """
                (data) => {
                    for (const key in data) {
                        window.localStorage.setItem(key, data[key]);
                    }
                }
                """,
                js_ls_data,
            )
            log("🔄 Перезагружаем страницу, чтобы применился магазин...")
            await page.reload(wait_until="domcontentloaded")
            await page.wait_for_timeout(3000)

        # ---- Warm up: open Lenta so Qrator challenge runs ----
        log("🛡️  Прогреваем сессию (Qrator) ...")
        await page.goto("https://lenta.com/", wait_until="domcontentloaded")
        await page.wait_for_timeout(5000)
        solved = await wait_for_qrator(page)
        if solved:
            log("✅ Qrator пройден.")
        else:
            log("⚠️ Qrator не подтверждён — API может отвечать 403.")

        # ---- 1. Fetch category tree ----
        log("🌳 Загружаем дерево категорий...")
        tree_response = await fetch_json(
            page, "POST", "/catalog/categories", body={}, store_slug=store_slug
        )

        if isinstance(tree_response, dict) and "error" in tree_response:
            log(f"❌ Не удалось получить дерево категорий: {tree_response['error']}")
            await context.close()
            return

        categories = flatten_categories(tree_response)
        log(f"✅ Найдено категорий: {len(categories)}")

        if not categories:
            log("⚠️ Дерево категорий пустое — проверьте сессию / X-Store-Slug.")
            await context.close()
            return

        # ---- 2. Scrape each category ----
        for idx, (cat_id, cat_name, cat_path) in enumerate(categories, 1):
            log(f"--- Категория {idx}/{len(categories)}: {' > '.join(cat_path)} (id={cat_id}) ---")

            try:
                products = await fetch_category_products(page, cat_id, cat_path, store_slug)
            except Exception as exc:
                log(f"❌ Ошибка при обработке категории {cat_path}: {exc}")
                continue

            if not products:
                log("  ⚠️ Товары не найдены.")
                continue

            category_name = " > ".join(cat_path)
            all_categories_data[category_name] = products

            safe_name = re.sub(r"[^\w\-]+", "_", category_name).strip("_")[:120]
            json_path = RESULTS_DIR / f"{safe_name}.json"
            csv_path = RESULTS_DIR / f"{safe_name}.csv"
            write_json(json_path, products)
            write_csv(csv_path, FIELDNAMES, products)
            log(f"  💾 Сохранено: {json_path.name} / {csv_path.name} ({len(products)} шт.)")

        await context.close()

    # ---- 3. Combined output ----
    log("\n💾 Собираем общий файл с дедупликацией по PLU...")
    total_before = sum(len(v) for v in all_categories_data.values())
    all_products = deduplicate_plu(all_categories_data)

    all_json = RESULTS_DIR / "LENTA_ALL_PRODUCTS.json"
    all_csv = RESULTS_DIR / COMBINED_RESULTS.name
    write_json(all_json, all_products)
    write_csv(all_csv, FIELDNAMES, all_products)
    write_csv(COMBINED_RESULTS, FIELDNAMES, all_products)

    log_summary(len(all_categories_data), total_before, len(all_products), COMBINED_RESULTS)


if __name__ == "__main__":
    with run_output("Лента", RESULTS_DIR, COMBINED_RESULTS):
        asyncio.run(main())