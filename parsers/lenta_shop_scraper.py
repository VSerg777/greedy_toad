"""
Lenta (lenta.com) catalog scraper via the official Integration API.

No Qrator, no cookies, no Playwright — plain HTTP requests.

API base: https://integration.api.lenta.com

Required environment variables:
  LENTA_STORE_ID   store ID (default: "220" — Казань, Копылова 1Б)
  LENTA_CHANNEL    "lo" (delivery) or "cc" (pickup) — default: "lo"
  LENTA_BRAND      "lo" (Lenta Online) — default: "lo"

How to find storeId for another shop:
  GET https://integration.api.lenta.com/v1/stores/nearest/hub
      ?latitude=<lat>&longitude=<lon>&retailBrand=lo
  -> use "aliasId" (or "i" from cookie App_Cache_MissionAddressMode)
"""
import json
import os
import re
import sys
import time
from pathlib import Path

import requests


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    # Direct script execution only puts parsers/ on the import path.
    sys.path.insert(0, str(PROJECT_ROOT))

from service_scripts._parser_output import deduplicate_plu, log, log_summary, run_output, write_csv, write_json

# ==========================================
# PROJECT PATHS
# ==========================================
COMBINED_RESULTS = PROJECT_ROOT / "product_lists" / "LENTA_ALL_PRODUCTS.csv"
RESULTS_DIR = PROJECT_ROOT / "product_lists" / "results_lenta"

# ==========================================
# API SETTINGS
# ==========================================
API_BASE = "https://integration.api.lenta.com"

STORE_ID = os.environ.get("LENTA_STORE_ID", "220")
CHANNEL = os.environ.get("LENTA_CHANNEL", "locc")
BRAND = os.environ.get("LENTA_BRAND", "lo")

LIMIT = 40
MAX_PAGES = 200
REQUEST_DELAY = float(os.environ.get("LENTA_REQUEST_DELAY", "0.5"))

# ==========================================
# OUTPUT
# ==========================================
FIELDNAMES = [
    "parent_category", "plu", "name", "price",
    "weight", "rating", "image", "in_stock", "url",
]

# ==========================================
# HTTP SESSION
# ==========================================
SESSION = requests.Session()
SESSION.headers.update({
    "Accept": "application/json",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
})


# ==========================================
# HTTP HELPER
# ==========================================
def api_get(path, params, retries=3):
    """GET JSON from Integration API with retries."""
    url = f"{API_BASE}{path}"
    last_error = None
    for attempt in range(retries):
        try:
            resp = SESSION.get(url, params=params, timeout=30)
            if resp.status_code == 200:
                return resp.json()
            log(f"  ⚠️ HTTP {resp.status_code} на {path}: {resp.text[:200]}")
            if resp.status_code >= 500 or resp.status_code == 429:
                time.sleep(2 ** attempt)
                continue
            return None
        except Exception as e:
            last_error = e
            log(f"  ⚠️ Ошибка запроса: {e}")
            time.sleep(2 ** attempt)
    if last_error:
        log(f"  ❌ Не удалось получить {path}: {last_error}")
    return None


def common_params():
    return {
        "stores": STORE_ID,
        "channel": CHANNEL,
        "retailBrand": BRAND,
    }


# ==========================================
# CATEGORY TREE
# ==========================================
def fetch_categories():
    """Flat list of categories (id, name, parentId, slug, ...)."""
    data = api_get("/catalog/v1/categories", common_params())
    if not data or "categories" not in data:
        return []
    return data["categories"]


def build_tree(categories):
    """
    Build list of (cat_id, cat_name, full_path_list) with parent chain.
    """
    by_id = {c["id"]: c for c in categories}

    def path_for(cat_id):
        chain = []
        seen = set()
        while cat_id and cat_id not in seen:
            seen.add(cat_id)
            c = by_id.get(cat_id)
            if not c:
                break
            chain.append(c.get("name") or str(cat_id))
            cat_id = c.get("parentId") or 0
        chain.reverse()
        return chain

    tree = []
    for c in categories:
        tree.append((c["id"], c.get("name") or str(c["id"]), path_for(c["id"])))
    return tree


# ==========================================
# PRODUCT EXTRACTION
# ==========================================
def _safe_float(v):
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", ".").replace(" ", ""))
    except (TypeError, ValueError):
        return None


def _as_price(val):
    """Scalar → rubles. Integers > 1000 treated as kopecks."""
    v = _safe_float(val)
    if v is None or v <= 0:
        return None
    if v > 1000:
        return round(v / 100, 2)
    return round(v, 2)


def _extract_price(it):
    """
    Lenta integration API:
      prices: {
        cost: 13999,        # = price (current)
        costRegular: 21999, # = priceRegular
        price: 13999,       # current (kopecks)
        priceRegular: 21999,
        discount: 8000,
        discountPercentage: 36,
        ...
      }
    Prefer current 'price'; fall back to 'cost' / 'priceRegular'.
    """
    prices = it.get("prices")
    if isinstance(prices, dict):
        for key in (
            "price", "cost", "priceRegular", "costRegular",
            "discounted", "final", "priceAfterDiscount",
            "priceBeforeDiscount", "current", "value",
        ):
            if key in prices and prices[key] is not None:
                p = _as_price(prices[key])
                if p is not None:
                    return p

    # Fallback: scalar at top level
    for key in (
        "price", "priceValue", "price_rub", "regularPrice",
        "currentPrice", "finalPrice", "medianPrice",
    ):
        p = _as_price(it.get(key))
        if p is not None:
            return p

    return None


def _extract_weight(it):
    """
    Lenta integration API:
      weight: {
        gross: 470,
        net: 0,
        package: "425мл"   # human-readable; empty for weighted products
      }
    Prefer 'package'; if empty — use net/gross in grams.
    """
    w = it.get("weight")

    if isinstance(w, dict):
        pkg = w.get("package")
        if pkg and str(pkg).strip():
            return str(pkg).strip()

        net = _safe_float(w.get("net"))
        gross = _safe_float(w.get("gross"))
        if net and net > 0:
            return f"{net:g} г"
        if gross and gross > 0:
            return f"{gross:g} г"

    if isinstance(w, str) and w.strip():
        return w.strip()
    if isinstance(w, (int, float)) and w > 0:
        return f"{w:g} г"

    for key in (
        "weight_g", "weightG", "weightText", "weight_text",
        "volume", "volume_ml", "volumeMl", "unitName", "package",
    ):
        v = it.get(key)
        if v is not None and str(v).strip():
            return str(v).strip()
    return None


def _extract_rating(it):
    """
    NOTE: the /catalog/v1/items endpoint does NOT return a rating field.
    This function is kept for forward-compatibility in case Lenta adds it.
    Returns None when absent.
    """
    r = it.get("rating")
    if isinstance(r, dict):
        for key in ("rating", "average", "value", "rating_average",
                    "ratingAverage", "score"):
            if key in r and r[key] is not None:
                v = _safe_float(r[key])
                if v is not None:
                    return round(v / 100, 2) if v > 5 else round(v, 2)
    elif isinstance(r, (int, float)):
        v = float(r)
        return round(v / 100, 2) if v > 5 else round(v, 2)

    for key in ("averageRating", "ratingValue", "rating_value", "ratingScore"):
        v = _safe_float(it.get(key))
        if v is not None:
            return round(v / 100, 2) if v > 5 else round(v, 2)
    return None


def _extract_image(it):
    """
    Lenta integration API:
      images: [
        {
          id: 503139,
          pathIcon:     "...100x100...",
          pathLarge:    "...900x900...",
          pathMedium:   "...500x500...",
          pathOriginal: "...0x0...",
          pathPreview:  "...250x250...",
          position: 1
        },
        { ... position: 99 ... }
      ]
    Sort by 'position', take first, prefer pathLarge.
    """
    imgs = it.get("images")
    if isinstance(imgs, list) and imgs:
        def pos_key(img):
            if isinstance(img, dict):
                p = img.get("position")
                return p if isinstance(p, (int, float)) else 999
            return 999

        for img in sorted(imgs, key=pos_key):
            if isinstance(img, dict):
                for key in (
                    "pathLarge", "pathMedium", "pathOriginal",
                    "pathPreview", "pathIcon",
                ):
                    if img.get(key):
                        s = str(img[key]).strip()
                        if s.startswith("//"):
                            return "https:" + s
                        return s
            elif isinstance(img, str) and img.strip():
                s = img.strip()
                if s.startswith("//"):
                    return "https:" + s
                return s

    # Fallbacks if 'images' missing
    for key in ("image", "imageUrl", "image_url", "imageSrc", "photo"):
        v = it.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, dict):
            for sub in ("url", "src", "large", "original"):
                if v.get(sub):
                    return v[sub]
    return None


def _extract_stock(it):
    """
    Lenta integration API returns 'count' — quantity available at the store.
      count: 10   -> in stock
      count: 150  -> in stock
      count: 30   -> in stock
      count: 0    -> out of stock
    Also supports legacy balance/stock/state fields as fallbacks.
    """
    count = it.get("count")
    if isinstance(count, (int, float)):
        return count > 0

    for key in ("balance", "stock", "isAvailable", "is_available", "available"):
        v = it.get(key)
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)):
            return v > 0
        if isinstance(v, str):
            s = v.lower()
            if any(x in s for x in ("none", "zero", "out", "нет", "отсут")):
                return False
            if any(x in s for x in ("many", "few", "in stock", "в наличии", "available")):
                return True

    state = it.get("balanceState") or it.get("stockState") or it.get("availability")
    if isinstance(state, str):
        s = state.lower()
        if any(x in s for x in ("none", "zero", "out")):
            return False
        if any(x in s for x in ("many", "few", "available")):
            return True

    return None


def _extract_url(it, plu):
    """Build https://lenta.com/product/{slug}-{id}/ from slug + id."""
    for key in ("url", "link", "productUrl", "product_url", "href"):
        v = it.get(key)
        if isinstance(v, str) and v.strip():
            s = v.strip()
            if s.startswith("http"):
                return s
            if s.startswith("/"):
                return "https://lenta.com" + s
            return "https://lenta.com/" + s

    slug = (
        it.get("slug")
        or it.get("code")
        or it.get("urlSlug")
        or it.get("alias")
    )
    if slug and plu:
        return f"https://lenta.com/product/{slug}-{plu}/"
    if plu:
        return f"https://lenta.com/product/{plu}/"
    return None


def extract_items(data, parent_name):
    """Extract product dicts from /catalog/v1/items response."""
    if not isinstance(data, dict):
        return []

    raw_items = (
        data.get("items")
        or data.get("products")
        or data.get("content")
        or []
    )
    if not isinstance(raw_items, list):
        return []

    items = []
    for it in raw_items:
        if not isinstance(it, dict):
            continue

        # PLU is 'id' in the Lenta integration API
        plu = (
            it.get("id")
            or it.get("sku")
            or it.get("plu")
            or it.get("code")
            or it.get("itemId")
        )
        name = (it.get("name") or it.get("title") or "").strip()
        if not name:
            continue

        items.append({
            "parent_category": parent_name,
            "plu": str(plu) if plu is not None else None,
            "name": name,
            "price": _extract_price(it),
            "weight": _extract_weight(it),
            "rating": _extract_rating(it),
            "image": _extract_image(it),
            "in_stock": _extract_stock(it),
            "url": _extract_url(it, plu),
        })

    return items


# ==========================================
# PER-CATEGORY FETCH
# ==========================================
def fetch_category_products(category_id, category_path, sample_dump):
    """Fetch all products for one category with pagination."""
    parent_name = " > ".join(category_path) if category_path else str(category_id)
    all_products = []
    offset = 0
    page_num = 1

    while page_num <= MAX_PAGES:
        params = common_params()
        params.update({
            "categoryId": category_id,
            "limit": LIMIT,
            "offset": offset,
        })

        log(f"  📄 {parent_name}: страница {page_num} (offset={offset})")
        data = api_get("/catalog/v1/items", params)

        if not data:
            raise ValueError(f"Пустой ответ для категории {category_id}, страница {page_num}")

        # One-time dump of raw first items for diagnostics
        if not sample_dump["done"] and data.get("items"):
            try:
                sample = data["items"][:3]
                dump_path = RESULTS_DIR / "_sample_items_raw.json"
                dump_path.write_text(
                    json.dumps(sample, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                sample_dump["done"] = True
                log(f"  📝 Дамп raw items → {dump_path.name}")
                log(f"  📋 Ключи первого товара: {list(sample[0].keys())}")
            except Exception as exc:
                log(f"  ⚠️ Ошибка дампа: {exc}")

        items = extract_items(data, parent_name)
        if not items:
            log(f"  ✅ {parent_name}: конец списка")
            break

        all_products.extend(items)
        log(f"     +{len(items)} (всего {len(all_products)})")

        total = data.get("total")
        if isinstance(total, int) and offset + len(items) >= total:
            log(f"  ✅ Достигнут total={total}")
            break

        if len(items) < LIMIT:
            log("  ✅ Последняя страница")
            break

        offset += LIMIT
        page_num += 1
        time.sleep(REQUEST_DELAY)

    return all_products


# ==========================================
# SAFE FILENAME
# ==========================================
def safe_name(text):
    return re.sub(r"[^\w\-]+", "_", text, flags=re.UNICODE).strip("_")[:120] or "category"


# ==========================================
# MAIN
# ==========================================
def main():
    log("🚀 LENTA SCRAPER ЗАПУЩЕН (Integration API)")
    log(f"🏪 Магазин: storeId={STORE_ID}, channel={CHANNEL}, brand={BRAND}")
    log(f"📂 Результаты: {RESULTS_DIR}")
    log(f"📄 Общий файл: {COMBINED_RESULTS}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    # ---- 1. Categories ----
    log("🌳 Загружаем дерево категорий...")
    categories = fetch_categories()
    if not categories:
        raise ValueError("Категории не получены — проверьте STORE_ID / channel")

    log(f"✅ Категорий: {len(categories)}")

    tree = build_tree(categories)
    log(f"📋 Категорий с путями: {len(tree)}")

    sample_dump = {"done": False}
    all_categories_data = {}
    failed_categories = []

    # ---- 2. Each category ----
    for idx, (cat_id, cat_name, cat_path) in enumerate(tree, 1):
        log(f"--- {idx}/{len(tree)}: {' > '.join(cat_path)} (id={cat_id}) ---")

        try:
            products = fetch_category_products(cat_id, cat_path, sample_dump)
        except Exception as e:
            failed_categories.append(cat_id)
            log(f"❌ Ошибка категории: {e}")
            continue

        if not products:
            log("  ⚠️ Товары не найдены")
            continue

        category_name = " > ".join(cat_path)
        all_categories_data[category_name] = products

        fname = safe_name(category_name)
        write_json(RESULTS_DIR / f"{fname}.json", products)
        write_csv(RESULTS_DIR / f"{fname}.csv", FIELDNAMES, products)
        log(f"  💾 Сохранено: {fname}.csv ({len(products)} шт.)")

    if failed_categories:
        raise ValueError(f"Не получены данные для {len(failed_categories)} категорий Ленты")

    # ---- 3. Combined ----
    log("\n💾 Собираем общий файл...")
    total_before = sum(len(v) for v in all_categories_data.values())
    all_products = deduplicate_plu(all_categories_data)

    write_json(RESULTS_DIR / "LENTA_ALL_PRODUCTS.json", all_products)
    write_csv(RESULTS_DIR / COMBINED_RESULTS.name, FIELDNAMES, all_products)

    log_summary(len(all_categories_data), total_before, len(all_products), COMBINED_RESULTS)


if __name__ == "__main__":
    with run_output("Лента", RESULTS_DIR, COMBINED_RESULTS, FIELDNAMES):
        main()