#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Скрапер perekrestok.ru через Chrome CDP + перехват API.
Требует: Chrome с --remote-debugging-port=9222 и открытым perekrestok.ru
с выбранным магазином Казани.
Выход: products/perekrestok_products.csv
"""
import asyncio
import csv
import json
import sys
from pathlib import Path

from patchright.async_api import async_playwright

BASE = "https://www.perekrestok.ru"
CDP = "http://localhost:9222"
OUT = Path("products/perekrestok_products.csv")
MAX_DEPTH = 4  # глубина дерева категорий

# Эндпоинт для получения товаров по категории (из вашего дампа)
# Он ожидает GET с параметром category_id или parent_id
API_PRODUCTS = f"{BASE}/api/customer/1.4.1.0/catalog/product/feed"

async def cdp_connect():
    p = await async_playwright().start()
    browser = await p.chromium.connect_over_cdp(CDP)
    if not browser.contexts:
        print("❌ Нет контекстов. Chrome запущен с --remote-debugging-port=9222?")
        sys.exit(1)
    ctx = browser.contexts[0]
    page = ctx.pages[0] if ctx.pages else await ctx.new_page()
    return p, browser, page

async def fetch_json(page, url):
    try:
        result = await page.evaluate("""
            async (url) => {
                const r = await fetch(url, { credentials: 'include' });
                const t = await r.text();
                return { status: r.status, body: t };
            }
        """, url)
    except Exception as e:
        return {"error": str(e)}

    if result["status"] != 200:
        return {"error": f"HTTP {result['status']}", "body": result["body"][:300]}
    try:
        return json.loads(result["body"])
    except Exception:
        return {"error": "not json", "body": result["body"][:300]}

async def get_categories_tree(page):
    """
    Получаем дерево категорий.
    Если эндпоинт /catalog/tree возвращает 405, используем альтернативный.
    """
    # Пробуем разные варианты
    endpoints = [
        f"{BASE}/api/customer/1.4.1.0/catalog/tree",
        f"{BASE}/api/customer/1.4.1.0/catalog/categories",
    ]
    for url in endpoints:
        data = await fetch_json(page, url)
        if "error" not in data:
            # Ищем категории в ответе
            items = (data.get("content") or {}).get("categories") or []
            if items:
                return parse_tree(items)
    return []

def parse_tree(items):
    result = []
    for wrapper in items:
        cat = wrapper.get("category") or {}
        if not cat.get("id"):
            continue
        result.append({
            "id": cat["id"],
            "title": cat.get("title"),
            "slug": cat.get("slug"),
            "children": parse_children(wrapper.get("children") or []),
        })
    return result

def parse_children(children):
    out = []
    for ch in children:
        cat = ch.get("category") or {}
        if cat.get("id"):
            out.append({
                "id": cat["id"],
                "title": cat.get("title"),
                "slug": cat.get("slug"),
                "children": parse_children(ch.get("children") or []),
            })
    return out

def parse_price(value):
    """Цены приходят строками, например "449.99"."""
    if value is None:
        return None
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None

def parse_product(item, category_id, category_name):
    master = item.get("masterData") or {}
    prices = item.get("prices") or {}
    rating = item.get("rating") or {}
    img_links = item.get("image_links") or {}
    
    # Цена: используем discount, если есть, иначе regular
    price = parse_price(prices.get("discount") or prices.get("regular"))
    old_price = parse_price(prices.get("regular")) if prices.get("discount") else None
    
    # PLU и URL
    plu = master.get("plu") or item.get("plu")
    slug = master.get("slug") or item.get("slug")
    url = f"{BASE}/product/{slug}-{plu}" if plu and slug else None
    
    # Изображение
    small_images = img_links.get("small") or []
    image = small_images[0] if small_images else None
    
    return {
        "category_id": category_id,
        "category_name": category_name,
        "product_id": item.get("id"),
        "plu": plu,
        "name": item.get("name") or item.get("title"),
        "price": price,
        "old_price": old_price,
        "unit": item.get("uom") or master.get("unitName"),
        "weight": item.get("package_quantity") or master.get("quantum"),
        "rating": rating.get("rating_average"),
        "rating_count": rating.get("rates_count"),
        "image": image,
        "url": url,
    }

async def fetch_category_products(page, cat_id, cat_name):
    """Получает товары для категории с пагинацией."""
    rows = []
    seen = set()
    page_num = 1
    
    while page_num <= 100:
        # Пробуем параметр category_id (как в вашем дампе)
        url = f"{API_PRODUCTS}?category_id={cat_id}&page={page_num}&limit=24"
        data = await fetch_json(page, url)
        
        if "error" in data:
            # Пробуем parent_id
            url = f"{API_PRODUCTS}?parent_id={cat_id}&page={page_num}&limit=24"
            data = await fetch_json(page, url)
            if "error" in data:
                print(f"    ⚠️ page {page_num}: {data['error']}")
                break
        
        # Ищем товары в ответе
        products = data.get("products") or data.get("items") or []
        if not products:
            break
        
        new = 0
        for item in products:
            plu = (item.get("masterData") or {}).get("plu") or item.get("plu")
            if not plu or plu in seen:
                continue
            seen.add(plu)
            rows.append(parse_product(item, cat_id, cat_name))
            new += 1
        
        print(f"    page {page_num}: +{new} (всего {len(rows)})")
        
        # Проверка на следующую страницу
        if len(products) < 24:
            break
        page_num += 1
    
    return rows

async def crawl_category(page, cat, depth=0):
    if depth > MAX_DEPTH:
        return []
    
    print(f"\n{'  ' * depth}📂 {cat['title']} (id={cat['id']})")
    rows = await fetch_category_products(page, cat["id"], cat["title"])
    
    for child in cat.get("children") or []:
        rows.extend(await crawl_category(page, child, depth + 1))
    
    return rows

def save(rows):
    if not rows:
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys())
    with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

async def main():
    print("=" * 60)
    print("Perekrestok scraper (CDP)")
    print("=" * 60)
    
    p, browser, page = await cdp_connect()
    
    print(f"Открываю {BASE}/...")
    await page.goto(BASE, wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_timeout(3000)
    
    print("Загружаю дерево категорий...")
    categories = await get_categories_tree(page)
    
    if not categories:
        print("❌ Дерево категорий не получено. Использую fallback-список.")
        # Fallback: основные категории из вашего дампа
        categories = [
            {"id": 113, "title": "Молоко, сыр, яйца", "slug": "moloko-syr-ajca", "children": []},
            {"id": 148, "title": "Овощи, фрукты, грибы", "slug": "ovosi-frukty-griby", "children": []},
            {"id": 132, "title": "Мясо и птица", "slug": "maso-i-ptica", "children": []},
            {"id": 782, "title": "Колбасные изделия", "slug": "kolbasnye-izdelia", "children": []},
            {"id": 174, "title": "Рыба", "slug": "ryba", "children": []},
            {"id": 205, "title": "Соки, воды, напитки", "slug": "soki-vody-napitki", "children": []},
            {"id": 242, "title": "Хлеб и выпечка", "slug": "hleb-i-vypecka", "children": []},
            {"id": 25, "title": "Готовая еда", "slug": "gotovaa-eda", "children": []},
            {"id": 708, "title": "Чипсы, снеки, попкорн", "slug": "cipsy-sneki-popkorn", "children": []},
            {"id": 54, "title": "Замороженные продукты", "slug": "zamorozennye-produkty", "children": []},
        ]
    
    print(f"✅ Категорий: {len(categories)}")
    for c in categories:
        print(f"   • {c['title']} (id={c['id']}, детей: {len(c.get('children', []))})")
    
    # Probe: первая категория
    if categories:
        probe = categories[0]
        print(f"\n--- Probe: {probe['title']} ---")
        sample = await fetch_category_products(page, probe["id"], probe["title"])
        print(f"   товаров: {len(sample)}")
        if sample:
            print(f"   [0] {sample[0]['name']} — {sample[0]['price']} ₽")
            Path("perekrestok_probe.json").write_text(
                json.dumps(sample[:3], ensure_ascii=False, indent=2), encoding="utf-8")
            print("   → perekrestok_probe.json")
        else:
            print("   ⚠️ Товары не получены. Проверьте эндпоинт.")
            return
    
    input("\nEnter для полного обхода (Ctrl+C для отмены)... ")
    
    all_rows = []
    seen = set()
    for i, cat in enumerate(categories, 1):
        print(f"\n=== [{i}/{len(categories)}] {cat['title']} ===")
        try:
            rows = await crawl_category(page, cat)
        except Exception as e:
            print(f"❌ {cat['title']}: {e}")
            continue
        for r in rows:
            key = r["product_id"]
            if key in seen:
                continue
            seen.add(key)
            all_rows.append(r)
        save(all_rows)
        print(f"💾 Всего: {len(all_rows)} строк")
    
    await browser.close()
    await p.stop()
    print(f"\n🎉 Готово: {len(all_rows)} товаров → {OUT}")

if __name__ == "__main__":
    asyncio.run(main())