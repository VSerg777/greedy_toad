"""
Perekrestok (perekrestok.ru) catalog scraper.

Uses the internal customer catalog API:
  https://www.perekrestok.ru/api/customer/1.4.1.0

Key endpoints:
  POST /catalog/tree                     — category tree
  POST /catalog/product/feed             — product feed (paginated)
  POST /catalog/product/grouped-feed     — grouped product feed

The script loads a saved session (cookies + localStorage) created by
perekrestok_create_profile.py, so the selected shop/city is preserved.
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
COMBINED_RESULTS = PROJECT_ROOT / "product_lists" / "PEREKRESTOK_ALL_PRODUCTS.csv"
STATE_JSON = PROJECT_ROOT / "service_scripts" / "perekrestok_state.json"
RESULTS_DIR = PROJECT_ROOT / "product_lists" / "results_perekrestok"

# ==========================================
# API
# ==========================================
API_BASE = "https://www.perekrestok.ru/api/customer/1.4.1.0"
API_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Content-Type": "application/json",
    "Origin": "https://www.perekrestok.ru",
    "Referer": "https://www.perekrestok.ru/",
}

# ==========================================
# OUTPUT
# ==========================================
FIELDNAMES = [
    "parent_category", "plu", "name", "price",
    "weight", "rating", "image", "in_stock", "url",
]

LIMIT = 100          # perPage for product feed
MAX_PAGES = 50       # safety cap per category
MAX_DEPTH = 4        # recursion depth for subcategories


# ==========================================
# HELPERS
# ==========================================
def clean_text(value):
    if not value:
        return ""
    return " ".join(str(value).split())


def extract_price(item):
    """Try to extract a human-readable price from different possible fields."""
    # Common Perekrestok feed fields
    for key in ("price", "priceRub", "price_rub"):
        val = item.get(key)
        if val is not None and val != 0:
            try:
                # API may return kopecks as integer
                if isinstance(val, int) and val > 1000:
                    return round(val / 100, 2)
                return float(val)
            except (TypeError, ValueError):
                pass

    # Nested price object (e.g. { "value": 199.99 })
    price_obj = item.get("price")
    if isinstance(price_obj, dict):
        for key in ("value", "amount", "price"):
            val = price_obj.get(key)
            if val is not None:
                try:
                    return float(val)
                except (TypeError, ValueError):
                    pass

    return None


def extract_products(data, parent_name=""):
    """
    Recursively extract product-like dicts from an API response.

    Perekrestok feed responses typically contain:
      { "content": { "items": [ { ...product... }, ... ] } }

    But we walk the whole structure to be safe.
    """
    items = []

    if isinstance(data, dict):
        # A product usually has an id and a title/name.
        if ("title" in data or "name" in data) and "id" in data:
            product_id = data.get("id")
            name = clean_text(data.get("title") or data.get("name"))

            # Avoid treating categories as products.
            if not name or product_id is None:
                pass
            else:
                # Build a canonical product URL if possible.
                slug = data.get("slug") or data.get("seoSlug") or data.get("urlSlug")
                plu = data.get("plu") or data.get("productId") or product_id
                if slug and plu:
                    url = f"https://www.perekrestok.ru/product/{slug}--{plu}/"
                elif slug:
                    url = f"https://www.perekrestok.ru/product/{slug}/"
                else:
                    url = data.get("url")

                # Weight / volume
                weight = (
                    data.get("weight")
                    or data.get("weightG")
                    or data.get("volume")
                    or data.get("volumeMl")
                )
                if isinstance(weight, (int, float)):
                    weight = str(weight)

                # Rating
                rating = None
                rating_obj = data.get("rating")
                if isinstance(rating_obj, dict):
                    rating = rating_obj.get("rating_average") or rating_obj.get("value")
                elif isinstance(rating_obj, (int, float)):
                    rating = rating_obj

                # Image
                image = None
                image_obj = data.get("image")
                if isinstance(image_obj, str):
                    image = image_obj
                elif isinstance(image_obj, dict):
                    image = (
                        image_obj.get("url")
                        or image_obj.get("src")
                        or image_obj.get("original")
                    )
                if not image:
                    images = data.get("images")
                    if isinstance(images, list) and images:
                        first = images[0]
                        if isinstance(first, str):
                            image = first
                        elif isinstance(first, dict):
                            image = first.get("url") or first.get("src")

                # Stock
                in_stock = data.get("inStock")
                if in_stock is None:
                    in_stock = data.get("isAvailable")
                if in_stock is None:
                    in_stock = data.get("available")
                if in_stock is None:
                    # Some feeds use stock status text.
                    stock_text = str(data.get("stock", "")).lower()
                    if "нет" in stock_text or "out" in stock_text:
                        in_stock = False
                    elif "в наличии" in stock_text or "in stock" in stock_text:
                        in_stock = True

                items.append(
                    {
                        "parent_category": parent_name,
                        "plu": str(plu) if plu is not None else None,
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

        # Recurse into child structures.
        for key, value in data.items():
            if isinstance(value, (dict, list)):
                sub_parent = parent_name
                if isinstance(value, dict) and "title" in value and "id" not in value:
                    # A category container.
                    sub_parent = clean_text(value.get("title")) or parent_name
                items.extend(extract_products(value, sub_parent))

    elif isinstance(data, list):
        for entry in data:
            items.extend(extract_products(entry, parent_name))

    return items


async def fetch_json(page, method, path, body=None, retries=3):
    """
    Call the Perekrestok API from inside the browser context so that
    cookies, localStorage and anti-bot tokens are used.
    """
    url = f"{API_BASE}{path}"
    payload = {"method": method, "url": url, "headers": API_HEADERS, "body": body}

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
                        if (!response.ok) {
                            return { error: response.status, body: (await response.text()).substring(0, 500) };
                        }
                        return await response.json();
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
    Flatten the /catalog/tree response into a list of (category_id, category_title, full_path).

    The tree is nested. We walk recursively.
    """
    result = []

    def walk(node, path):
        if isinstance(node, dict):
            # Category object may be under "category" key.
            category = node.get("category") if "category" in node else node
            if isinstance(category, dict):
                cat_id = category.get("id")
                cat_title = clean_text(category.get("title") or category.get("name"))
                if cat_id is not None and cat_title:
                    current_path = path + [cat_title]
                    result.append((cat_id, cat_title, current_path))

                # Children may be under "categories", "children", "items", etc.
                for child_key in ("categories", "children", "items", "subCategories"):
                    children = category.get(child_key)
                    if isinstance(children, list):
                        for child in children:
                            walk(child, path + ([cat_title] if cat_title else []))

            # Also recurse into any list/dict values that might contain children.
            for key, value in node.items():
                if key in ("category", "categories", "children", "items", "subCategories"):
                    continue
                if isinstance(value, (dict, list)):
                    walk(value, path)

        elif isinstance(node, list):
            for item in node:
                walk(item, path)

    if isinstance(tree_response, dict):
        content = tree_response.get("content")
        if isinstance(content, dict):
            items = content.get("items")
            if isinstance(items, list):
                for item in items:
                    walk(item, [])
        # Fallback: walk whole response
        if not result:
            walk(tree_response, [])
    return result


# ==========================================
# FETCH PRODUCTS FOR ONE CATEGORY
# ==========================================
async def fetch_category_products(page, category_id, category_path):
    """
    Fetch all products for a category (and optionally subcategories) via
    /catalog/product/feed with pagination.
    """
    all_products = []
    page_num = 1
    parent_name = " > ".join(category_path) if category_path else str(category_id)

    while page_num <= MAX_PAGES:
        body = {
            "filter": {
                "categoryId": int(category_id),
                # Include subcategories to get the full category tree in one go.
                "includeSubcategories": True,
            },
            "page": page_num,
            "perPage": LIMIT,
        }

        log(f"  📄 {parent_name}: страница {page_num}")
        data = await fetch_json(page, "POST", "/catalog/product/feed", body=body)

        if isinstance(data, dict) and "error" in data:
            log(f"  ⚠️ Ошибка feed: {data['error']} — {str(data.get('body', ''))[:200]}")
            break

        products = extract_products(data, parent_name=parent_name)
        if not products:
            log(f"  ✅ {parent_name}: пустая страница (page={page_num})")
            break

        all_products.extend(products)
        log(f"     +{len(products)} (всего {len(all_products)})")

        # Stop if the page returned fewer items than the limit.
        if len(products) < LIMIT:
            break
        page_num += 1

    return all_products


# ==========================================
# MAIN
# ==========================================
async def main():
    log("🚀 PEREKRESTOK SCRAPER ЗАПУЩЕН")
    log(f"📂 Результаты: {RESULTS_DIR}")
    log(f"📄 Общий файл: {COMBINED_RESULTS}")

    if not STATE_JSON.exists():
        log(f"❌ Файл сессии не найден: {STATE_JSON}")
        log("   Сначала запустите perekrestok_create_profile.py и выберите магазин.")
        return

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    with open(STATE_JSON, "r", encoding="utf-8") as f:
        state = json.load(f)

    all_categories_data = {}

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir="./chrome_profile_perekrestok",
            channel="chrome",
            headless=False,
            viewport={"width": 1440, "height": 900},
        )

        # ---- Restore cookies ----
        cookies = state.get("cookies", [])
        if cookies:
            await context.add_cookies(cookies)
            log(f"✅ Восстановлено {len(cookies)} cookie.")

        # ---- Restore localStorage ----
        origins = state.get("origins", [])
        ls_items = []
        for origin in origins:
            if origin.get("origin") == "https://www.perekrestok.ru":
                ls_items = origin.get("localStorage", [])
                break

        page = context.pages[0] if context.pages else await context.new_page()

        if ls_items:
            log("🌐 Применяем localStorage...")
            await page.goto("https://www.perekrestok.ru/", wait_until="domcontentloaded")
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

        # ---- Navigate to the selected shop page to establish context ----
        await page.goto("https://www.perekrestok.ru/shops/kazan", wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)

        # ---- 1. Fetch category tree ----
        log("🌳 Загружаем дерево категорий...")
        tree_response = await fetch_json(page, "POST", "/catalog/tree", body={})
        if isinstance(tree_response, dict) and "error" in tree_response:
            log(f"❌ Не удалось получить дерево категорий: {tree_response['error']}")
            await context.close()
            return

        categories = flatten_categories(tree_response)
        log(f"✅ Найдено категорий: {len(categories)}")

        if not categories:
            log("⚠️ Дерево категорий пустое — проверьте сессию / выбранный магазин.")
            await context.close()
            return

        # ---- 2. Scrape each category ----
        for idx, (cat_id, cat_title, cat_path) in enumerate(categories, 1):
            log(f"--- Категория {idx}/{len(categories)}: {' > '.join(cat_path)} (id={cat_id}) ---")

            try:
                products = await fetch_category_products(page, cat_id, cat_path)
            except Exception as exc:
                log(f"❌ Ошибка при обработке категории {cat_path}: {exc}")
                continue

            if not products:
                log("  ⚠️ Товары не найдены.")
                continue

            # Store by full path string so per-category files are readable.
            category_name = " > ".join(cat_path)
            all_categories_data[category_name] = products

            # Save immediately per category.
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

    all_json = RESULTS_DIR / "PEREKRESTOK_ALL_PRODUCTS.json"
    all_csv = RESULTS_DIR / COMBINED_RESULTS.name
    write_json(all_json, all_products)
    write_csv(all_csv, FIELDNAMES, all_products)
    write_csv(COMBINED_RESULTS, FIELDNAMES, all_products)

    log_summary(len(all_categories_data), total_before, len(all_products), COMBINED_RESULTS)


if __name__ == "__main__":
    with run_output("Перекрёсток", RESULTS_DIR, COMBINED_RESULTS):
        asyncio.run(main())