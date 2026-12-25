"""
Perekrestok (perekrestok.ru) catalog scraper.

Uses the internal customer catalog API:
  https://www.perekrestok.ru/api/customer/1.4.1.0

Authentication:
  The API requires a Bearer token in the 'Auth' header. The token is stored
  inside the 'session' cookie as JSON (field: accessToken). We restore the
  saved session, warm up the page so the SPA refreshes the token, then read
  the 'session' cookie again and extract the freshest accessToken.

Rate limiting:
  Perekrestok rate-limits after ~28 requests. We pause REQUEST_DELAY seconds
  between calls and retry 401/403 with token refresh + page re-warm.

Field extraction:
  Perekrestok uses its own schema — NOT the X5/5ka one:
    price      <- priceTag.price  (kopecks, /100)
    weight     <- masterData.weight / masterData.volume / masterData.unitName
    rating     <- rating          (x100, /100)
    image      <- image.cropUrlTemplate (replace %s with "WxH")
    in_stock   <- balanceStock > 0  / balanceState
    plu        <- masterData.plu  (real article; fall back to id)
    url        <- masterData.slug -> /product/{slug}/
"""
import asyncio
import json
import os
import re
import sys
import urllib.parse
from pathlib import Path

from patchright.async_api import async_playwright


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    # Direct script execution only puts parsers/ on the import path.
    sys.path.insert(0, str(PROJECT_ROOT))

from service_scripts._parser_output import deduplicate_plu, log, log_summary, run_output, write_csv, write_json

# ==========================================
# PROJECT PATHS
# ==========================================
COMBINED_RESULTS = PROJECT_ROOT / "product_lists" / "PEREKRESTOK_ALL_PRODUCTS.csv"
STATE_JSON = PROJECT_ROOT / "service_scripts" / "perekrestok_state.json"
RESULTS_DIR = PROJECT_ROOT / "product_lists" / "results_perekrestok"

# ==========================================
# API
# ==========================================
API_BASE = "https://www.perekrestok.ru/api/customer/1.4.1.0"
API_HEADERS_BASE = {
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

LIMIT = 100
MAX_PAGES = 60
REQUEST_DELAY = float(os.environ.get("PEREKRESTOK_REQUEST_DELAY", "5.0"))
RETRY_BASE_WAIT = 4.0

PROXY = os.environ.get("PEREKRESTOK_PROXY") or None


# ==========================================
# FIELD EXTRACTORS
# ==========================================
def clean_text(value):
    if not value:
        return ""
    return " ".join(str(value).split())


def _as_float(v):
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", ".").replace(" ", ""))
    except (TypeError, ValueError):
        return None


def _extract_price(data):
    """Perekrestok: priceTag.price is in kopecks (20999 -> 209.99)."""
    pt = data.get("priceTag")
    if isinstance(pt, dict):
        for key in ("price", "discountedPrice", "pricePerQuantum", "grossPrice"):
            val = _as_float(pt.get(key))
            if val is not None and val > 0:
                return round(val / 100, 2) if val > 1000 else round(val, 2)

    for key in ("medianPrice", "price", "priceValue", "priceRub"):
        val = _as_float(data.get(key))
        if val is not None and val > 0:
            return round(val / 100, 2) if val > 1000 else round(val, 2)

    return None


def _extract_weight(data):
    """Perekrestok: masterData.weight (g), masterData.volume (ml), unitName."""
    md = data.get("masterData") if isinstance(data.get("masterData"), dict) else {}

    weight = _as_float(md.get("weight"))
    volume = _as_float(md.get("volume"))
    unit = md.get("unitName")

    parts = []
    if weight and weight > 0:
        parts.append(f"{weight:g} г")
    if volume and volume > 0:
        parts.append(f"{volume:g} мл")
    if not parts and unit:
        parts.append(str(unit))

    return " / ".join(parts) if parts else None


def _extract_rating(data):
    """Perekrestok: rating is x100 (485 -> 4.85)."""
    r = data.get("rating")
    if isinstance(r, dict):
        for key in ("rating_average", "ratingAverage", "average", "value", "score"):
            if key in r and r[key] is not None:
                v = _as_float(r[key])
                if v is not None:
                    return round(v / 100, 2) if v > 5 else round(v, 2)
    elif isinstance(r, (int, float)):
        v = float(r)
        return round(v / 100, 2) if v > 5 else round(v, 2)
    for key in ("ratingValue", "rating_value", "score"):
        v = _as_float(data.get(key))
        if v is not None:
            return round(v / 100, 2) if v > 5 else round(v, 2)
    return None


def _extract_image(data):
    """Perekrestok: image.cropUrlTemplate with %s size placeholder."""
    img = data.get("image")
    if isinstance(img, dict):
        tmpl = img.get("cropUrlTemplate")
        if tmpl:
            if "%s" in tmpl:
                w = img.get("width") or 800
                h = img.get("height") or 800
                return tmpl.replace("%s", f"{w}x{h}")
            return tmpl
        if img.get("publicUrl"):
            return img["publicUrl"]
    if isinstance(img, str):
        return img
    return None


def _extract_stock(data):
    """Perekrestok: balanceStock > 0, or balanceState not 'none'/'zero'."""
    stock = _as_float(data.get("balanceStock"))
    if stock is not None:
        return stock > 0

    state = data.get("balanceState")
    if isinstance(state, str):
        s = state.lower()
        if s in ("none", "zero", "empty", "out", "out_of_stock"):
            return False
        return True

    return None


def extract_products(data, parent_name=""):
    """Recursively extract Perekrestok product dicts (require masterData)."""
    items = []

    if isinstance(data, dict):
        md = data.get("masterData") if isinstance(data.get("masterData"), dict) else {}
        has_name = bool(data.get("name") or data.get("title") or data.get("productName"))
        # Real products always carry masterData / priceTag / balanceStock.
        has_product_markers = bool(
            md or data.get("priceTag") or data.get("balanceStock") is not None
        )
        is_product = has_name and has_product_markers and "categories" not in data

        if is_product:
            name = clean_text(
                data.get("name") or data.get("title") or data.get("productName")
            )

            # Real PLU lives in masterData.plu; fall back to id.
            plu = md.get("plu") or data.get("plu") or data.get("id") or data.get("sku")

            if name and plu is not None:
                slug = md.get("slug") or data.get("slug")
                if slug:
                    url = f"https://www.perekrestok.ru/product/{slug}/"
                elif plu:
                    url = f"https://www.perekrestok.ru/product/{plu}/"
                else:
                    url = None

                items.append({
                    "parent_category": parent_name,
                    "plu": str(plu),
                    "name": name,
                    "price": _extract_price(data),
                    "weight": _extract_weight(data),
                    "rating": _extract_rating(data),
                    "image": _extract_image(data),
                    "in_stock": _extract_stock(data),
                    "url": url,
                })
                return items

        for key, value in data.items():
            if isinstance(value, (dict, list)):
                sub_parent = parent_name
                if (isinstance(value, dict)
                        and not value.get("masterData")
                        and not value.get("id")
                        and (value.get("title") or value.get("name"))):
                    sub_parent = (
                        clean_text(value.get("title") or value.get("name")) or parent_name
                    )
                items.extend(extract_products(value, sub_parent))

    elif isinstance(data, list):
        for entry in data:
            items.extend(extract_products(entry, parent_name))

    return items


def _find_product_raws(node, out=None, limit=3):
    """Find the first N product-like dicts for the diagnostic dump."""
    if out is None:
        out = []
    if len(out) >= limit:
        return out
    if isinstance(node, dict):
        has_name = bool(node.get("name") or node.get("title"))
        has_id = bool(node.get("plu") or node.get("id") or node.get("sku"))
        if has_name and has_id and "categories" not in node:
            out.append(node)
            if len(out) >= limit:
                return out
        for v in node.values():
            if isinstance(v, (dict, list)):
                _find_product_raws(v, out, limit)
                if len(out) >= limit:
                    return out
    elif isinstance(node, list):
        for item in node:
            _find_product_raws(item, out, limit)
            if len(out) >= limit:
                return out
    return out


# ==========================================
# TOKEN / AUTH
# ==========================================
def extract_access_token(cookies):
    """Pull accessToken out of the 'session' cookie (JSON, possibly URL-encoded)."""
    for cookie in cookies:
        if cookie.get("name") != "session":
            continue
        raw = cookie.get("value", "")
        candidates = [raw]
        try:
            dec = urllib.parse.unquote(raw)
            if dec != raw:
                candidates.append(dec)
        except Exception:
            pass
        for cand in candidates:
            try:
                data = json.loads(cand)
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(data, dict):
                token = data.get("accessToken") or data.get("access_token")
                if token:
                    return token
    return None


async def get_fresh_token(context):
    cookies = await context.cookies()
    return extract_access_token(cookies)


# ==========================================
# HTTP WITH RETRY + RATE LIMIT
# ==========================================
async def _do_fetch(page, method, path, body, access_token):
    url = f"{API_BASE}{path}"
    headers = dict(API_HEADERS_BASE)
    if access_token:
        headers["Auth"] = f"Bearer {access_token}"
        headers["Authorization"] = f"Bearer {access_token}"

    payload = {"method": method, "url": url, "headers": headers, "body": body}

    try:
        return await page.evaluate("""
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
        """, payload)
    except Exception as exc:
        return {"error": "exception", "body": str(exc)}


async def fetch_json(page, context, method, path, body=None, access_token=None, retries=4):
    """
    Rate-limited fetch with 401/403 retry:
      * 401 → refresh accessToken from cookie, retry immediately
      * 403 → refresh token, re-warm page, exponential backoff
    """
    for attempt in range(retries):
        if attempt == 0:
            await asyncio.sleep(REQUEST_DELAY)
        else:
            wait = min(RETRY_BASE_WAIT * (2 ** (attempt - 1)), 30)
            log(f"  ⏳ Пауза {wait:.0f}s перед повтором ({attempt + 1}/{retries})")
            await asyncio.sleep(wait)

        result = await _do_fetch(page, method, path, body, access_token)

        if not (isinstance(result, dict) and "error" in result):
            return result

        err = result["error"]
        body_snippet = str(result.get("body", ""))[:300]

        
        # === SERVICE PIPE CHALLENGE DETECTION ===
        if err == 403 and (
            "servicepipe" in body_snippet.lower()
            or "id_spinner" in body_snippet
            or "x-sp-crid" in body_snippet
        ):
            log("🛡️ Обнаружена ServicePipe challenge-страница!")
            log("   Откройте браузер, решите captcha вручную.")
            log("   После решения нажмите ENTER в терминале.")
            await asyncio.to_thread(
                input,
                "\n⏳ Решите captcha в браузере, затем нажмите ENTER... "
            )
            # После ручного решения — перечитываем cookie и повторяем
            fresh = await get_fresh_token(context)
            if fresh:
                access_token = fresh
            continue

        if err in (401, 403):
            log(f"  🚫 {err} — пробуем обновить сессию. Ответ: {body_snippet[:150]}")

            fresh = await get_fresh_token(context)
            if fresh and fresh != access_token:
                log(f"  🔑 Токен обновлён из cookie")
                access_token = fresh
                continue

            log(f"  🔥 Перезагружаем страницу для обновления сессии...")
            try:
                await page.goto("https://www.perekrestok.ru/",
                                wait_until="domcontentloaded")
                await page.wait_for_timeout(5000)
                fresh = await get_fresh_token(context)
                if fresh:
                    access_token = fresh
                    log(f"  🔑 Токен обновлён после re-warm")
                    continue
            except Exception as exc:
                log(f"  ⚠️ Re-warm failed: {exc}")

            if attempt == retries - 1:
                return result
            continue

        if err == "network" or (isinstance(err, int) and err >= 500):
            if attempt < retries - 1:
                continue
            return result

        return result

    return result


# ==========================================
# CATEGORY TREE
# ==========================================
def flatten_categories(tree_response):
    result = []

    def walk(node, path):
        if isinstance(node, dict):
            category = node.get("category") if "category" in node else node
            if isinstance(category, dict):
                cat_id = category.get("id")
                cat_title = clean_text(category.get("title") or category.get("name"))
                if cat_id is not None and cat_title:
                    current_path = path + [cat_title]
                    result.append((cat_id, cat_title, current_path))

                for child_key in ("categories", "children", "items", "subCategories"):
                    children = category.get(child_key)
                    if isinstance(children, list):
                        for child in children:
                            walk(child, path + ([cat_title] if cat_title else []))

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
        if not result:
            walk(tree_response, [])
    return result


# ==========================================
# FETCH PRODUCTS FOR ONE CATEGORY
# ==========================================
async def fetch_category_products(page, context, category_id, category_path,
                                   access_token, sample_dump):
    """Fetch all products for a category with pagination + rate limit."""
    all_products = []
    page_num = 1
    parent_name = " > ".join(category_path) if category_path else str(category_id)
    consecutive_errors = 0

    while page_num <= MAX_PAGES:
        body = {
            "filter": {
                "categoryId": int(category_id),
                "includeSubcategories": True,
            },
            "page": page_num,
            "perPage": LIMIT,
        }

        log(f"  📄 {parent_name}: страница {page_num}")
        data = await fetch_json(
            page, context, "POST", "/catalog/product/feed",
            body=body, access_token=access_token,
        )

        # Refresh token if it got updated during retry
        new_token = await get_fresh_token(context)
        if new_token:
            access_token = new_token

        if isinstance(data, dict) and "error" in data:
            err = data["error"]
            log(f"  ⚠️ Ошибка feed (page {page_num}): {err}")
            consecutive_errors += 1
            if consecutive_errors >= 3:
                log(f"  ❌ 3 ошибки подряд — прерываем категорию")
                break
            continue

        consecutive_errors = 0

        # Diagnostic dump of first 3 raw products
        if not sample_dump["done"]:
            raws = _find_product_raws(data, limit=3)
            if raws:
                try:
                    dump_path = RESULTS_DIR / "_sample_products_raw.json"
                    dump_path.write_text(
                        json.dumps(raws, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    sample_dump["done"] = True
                    log(f"  📝 Дамп 3 товаров → {dump_path}")
                    log(f"  📋 Ключи первого товара:")
                    for k in sorted(raws[0].keys()):
                        vstr = str(raws[0][k])[:80]
                        log(f"     {k}: {vstr}")
                except Exception as exc:
                    log(f"  ⚠️ Ошибка дампа: {exc}")

        products = extract_products(data, parent_name=parent_name)
        if not products:
            log(f"  ✅ {parent_name}: пустая страница (page={page_num})")
            break

        all_products.extend(products)
        log(f"     +{len(products)} (всего {len(all_products)})")

        if len(products) < LIMIT:
            break
        page_num += 1

    return all_products, access_token


# ==========================================
# MAIN
# ==========================================
async def main():
    log("🚀 PEREKRESTOK SCRAPER ЗАПУЩЕН")
    log(f"📂 Результаты: {RESULTS_DIR}")
    log(f"📄 Общий файл: {COMBINED_RESULTS}")

    if not STATE_JSON.exists():
        log(f"❌ Файл сессии не найден: {STATE_JSON}")
        log("   Сначала запустите service_scripts/perekrestok_create_profile.py и выберите магазин.")
        return

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    with open(STATE_JSON, "r", encoding="utf-8") as f:
        state = json.load(f)

    all_categories_data = {}
    sample_dump = {"done": False}

    launch_kwargs = dict(
        user_data_dir=PROJECT_ROOT / "service_scripts" / "profiles" / "chrome_profile_perekrestok",
        channel="chrome",
        headless=False,
        viewport={"width": 1440, "height": 900},
    )
    if PROXY:
        launch_kwargs["proxy"] = {"server": PROXY}
        log(f"🌐 Используем прокси: {PROXY}")

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(**launch_kwargs)

        # Restore cookies
        cookies = state.get("cookies", [])
        if cookies:
            await context.add_cookies(cookies)
            log(f"✅ Восстановлено {len(cookies)} cookie.")

        # Restore localStorage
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
                """(data) => {
                    for (const key in data) {
                        window.localStorage.setItem(key, data[key]);
                    }
                }""",
                js_ls_data,
            )
            log("🔄 Перезагружаем страницу, чтобы применился магазин...")
            await page.reload(wait_until="domcontentloaded")
            await page.wait_for_timeout(3000)

        # Warm up + read fresh token
        log("🌐 Прогреваем страницу Перекрёстка...")
        await page.goto("https://www.perekrestok.ru/", wait_until="domcontentloaded")
        await page.wait_for_timeout(4000)

        fresh_cookies = await context.cookies()
        access_token = extract_access_token(fresh_cookies)
        if access_token:
            log(f"🔑 accessToken найден (длина {len(access_token)})")
        else:
            log("⚠️ accessToken НЕ найден в cookie 'session'")
            await context.close()
            return

        # Category tree
        log("🌳 Загружаем дерево категорий...")
        tree_response = await fetch_json(
            page, context, "POST", "/catalog/tree",
            body={}, access_token=access_token,
        )

        if isinstance(tree_response, dict) and "error" in tree_response:
            log(f"❌ Не удалось получить дерево: {tree_response['error']}")
            await context.close()
            return

        categories = flatten_categories(tree_response)
        log(f"✅ Найдено категорий: {len(categories)}")

        if not categories:
            log("⚠️ Дерево категорий пустое.")
            await context.close()
            return

        # Scrape each category
        for idx, (cat_id, cat_title, cat_path) in enumerate(categories, 1):
            log(f"--- Категория {idx}/{len(categories)}: {' > '.join(cat_path)} (id={cat_id}) ---")

            try:
                products, access_token = await fetch_category_products(
                    page, context, cat_id, cat_path, access_token, sample_dump,
                )
            except Exception as exc:
                log(f"❌ Ошибка категории {cat_path}: {exc}")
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
            log(f"  💾 Сохранено: {csv_path.name} ({len(products)} шт.)")

        await context.close()

    # Combined
    log("\n💾 Собираем общий файл с дедупликацией по PLU...")
    total_before = sum(len(v) for v in all_categories_data.values())
    all_products = deduplicate_plu(all_categories_data)

    all_json = RESULTS_DIR / "PEREKRESTOK_ALL_PRODUCTS.json"
    all_csv = RESULTS_DIR / COMBINED_RESULTS.name
    write_json(all_json, all_products)
    write_csv(all_csv, FIELDNAMES, all_products)

    log_summary(len(all_categories_data), total_before, len(all_products), COMBINED_RESULTS)


if __name__ == "__main__":
    with run_output("Перекрёсток", RESULTS_DIR, COMBINED_RESULTS, FIELDNAMES):
        asyncio.run(main())