import asyncio
import json
import os
import csv
import re
import datetime
from patchright.async_api import async_playwright
from pathlib import Path

# ==========================================
# 📦 СПИСОК КАТЕГОРИЙ
# ==========================================
CATEGORIES = {
    "Products of this week": "https://chizhik.club/catalog/tovary-etoy-nedeli--264C43027/",
    "Products of previous week": "https://chizhik.club/catalog/tovary-predydushchey-nedeli--264C43028/",
    "Main catalog": "https://chizhik.club/catalog/osnovnoy-katalog--264C39133/",
    "Everything for New Year": "https://chizhik.club/catalog/vsyo-dlya-novogo-goda--264C71842/",
    "Ready frozen food": "https://chizhik.club/catalog/gotovaya-zamorozka--264C64119/",
    "Ready meals": "https://chizhik.club/catalog/gotovaya-eda--264C39134/",
    "Dairy products, eggs": "https://chizhik.club/catalog/molochnye-produkty-yaytso--264C39140/",
    "Cheeses and butter": "https://chizhik.club/catalog/syry-i-maslo--264C39153/",
    "Cereals and pasta": "https://chizhik.club/catalog/krupy-i-makarony--264C39160/",
    "Bread and bakery": "https://chizhik.club/catalog/khleb-i-vypechka--264C39166/",
    "Butter, sauces, spices": "https://chizhik.club/catalog/maslo-sousy-spetsii--264C39172/",
    "Canned food": "https://chizhik.club/catalog/konservatsiya--264C39207/",
    "Meat and poultry": "https://chizhik.club/catalog/myaso-i-ptitsa--264C39184/",
    "Deli meats": "https://chizhik.club/catalog/myasnaya-gastronomiya--264C39179/",
    "Fish and seafood": "https://chizhik.club/catalog/ryba-i-moreprodukty--264C39189/",
    "Frozen foods": "https://chizhik.club/catalog/zamorozhennye-produkty--264C39201/",
    "Vegetables and fruits": "https://chizhik.club/catalog/ovoshchi-i-frukty--264C39196/",
    "Nuts, chips, snacks": "https://chizhik.club/catalog/orekhi-chipsy-sneki--264C39253/",
    "Sweets, desserts, ice cream": "https://chizhik.club/catalog/sladosti-deserty-morozhenoe--264C39235/",
    "Tea, coffee": "https://chizhik.club/catalog/chay-kofe--264C39224/",
    "Beverages": "https://chizhik.club/catalog/napitki--264C39228/",
    "Baby products": "https://chizhik.club/catalog/detskie-tovary--264C39214/",
    "Household goods": "https://chizhik.club/catalog/tovary-dlya-doma--264C39270/",
    "Personal care": "https://chizhik.club/catalog/sredstva-gigieny--264C39258/",
    "Laundry and cleaning": "https://chizhik.club/catalog/stirka-i-uborka--264C39277/",
    "Pet supplies": "https://chizhik.club/catalog/tovary-dlya-zhivotnykh--264C39282/",
    "Clothing, shoes, textiles": "https://chizhik.club/catalog/odezhda-obuv-tekstil--264C39286/",
    "Energy drinks": "https://chizhik.club/catalog/energetiki--264C39307/"
}

FIELDNAMES = [
    "parent_category", "plu", "name", "price",
    "weight", "rating", "product_url", "in_stock"
]

PROJECT_ROOT = Path(__file__).resolve().parents[1]  # greedy_toads/
COMBINED_RESULTS = PROJECT_ROOT / "product_lists" / "CHIZHIK_ALL_PRODUCTS.csv"
STATE_JSON = PROJECT_ROOT / "service_scripts" / "chizhik_state.json"
RESULTS_DIR = PROJECT_ROOT / "results_chizhik"

log_messages = []

def log(msg):
    print(msg)
    log_messages.append(msg)

def clean_weight(value):
    if not value:
        return value
    s = str(value).strip()
    cleaned = re.sub(
        r"^\s*цена[\s\u00a0]*за[\s\u00a0]*",
        "", s, flags=re.IGNORECASE
    ).strip()
    return cleaned or None

PRODUCT_URL_RE = re.compile(r"^https?://chizhik\.club/product/[^/]+--\d+/?$")

def is_valid_product_url(url: str) -> bool:
    if not url:
        return False
    path = url.split("?")[0].split("#")[0]
    return bool(PRODUCT_URL_RE.match(path))

def build_product_url(data):
    for key in ("url", "link", "product_url", "seo_url", "href", "path", "uri", "permalink"):
        val = data.get(key)
        if not val or not isinstance(val, str):
            continue
        val = val.strip()
        if not val:
            continue
        if val.startswith("http"):
            abs_url = val
        elif val.startswith("/"):
            abs_url = f"https://chizhik.club{val}"
        else:
            abs_url = f"https://chizhik.club/{val}"
        if is_valid_product_url(abs_url):
            return abs_url

    plu = data.get("plu")
    if plu is not None:
        for slug_key in ("slug", "seo_slug", "alias", "product_slug",
                         "url_slug", "code", "seo_name", "translit", "seo_url_slug"):
            slug = data.get(slug_key)
            if slug and isinstance(slug, str):
                slug = slug.strip().strip("/")
                if slug:
                    candidate = f"https://chizhik.club/product/{slug}--{plu}/"
                    if is_valid_product_url(candidate):
                        return candidate
    return None

async def try_dismiss_age_gate(page):
    selectors = [
        'button:has-text("Мне 18")',
        'button:has-text("Да, мне 18")',
        'button:has-text("Мне есть 18")',
        'button:has-text("Да, есть 18")',
        'button:has-text("Мне уже 18")',
        'button:has-text("Согласен")',
        'button:has-text("Подтверждаю")',
        'button:has-text("Да, подтверждаю")',
    ]
    for sel in selectors:
        try:
            btn = page.locator(sel).first
            if await btn.is_visible(timeout=400):
                await btn.click()
                await page.wait_for_timeout(1000)
                log(f"   🔞 Возрастной гейт подтверждён: {sel}")
                return True
        except Exception:
            continue
    return False

async def scrape_product_urls_from_dom(page):
    return await page.evaluate(r"""
        () => {
            const result = {};
            const absolutize = (href) => {
                if (!href) return null;
                if (href.startsWith('http')) return href;
                if (href.startsWith('//')) return 'https:' + href;
                if (href.startsWith('/')) return 'https://chizhik.club' + href;
                return 'https://chizhik.club/' + href;
            };
            const cleanPath = (href) => href.split('?')[0].split('#')[0];
            const PRODUCT_RE = /^https?:\/\/chizhik\.club\/product\/[^/]+--(\d+)\/?$/;

            const tryStore = (plu, rawHref) => {
                const abs = absolutize(rawHref);
                if (!abs) return;
                const clean = cleanPath(abs);
                if (PRODUCT_RE.test(clean) && !result[plu]) result[plu] = clean;
            };

            document.querySelectorAll('[data-qa^="product-card-"]').forEach(card => {
                const qa = card.getAttribute('data-qa') || '';
                const pm = qa.match(/^product-card-(\d+)$/);
                if (!pm) return;
                const link = card.querySelector('a[data-qa="product-card-link"]')
                          || card.querySelector('a[href*="/product/"]');
                if (!link) return;
                const href = link.getAttribute('href');
                if (href) tryStore(pm[1], href);
            });

            document.querySelectorAll('a[href*="/product/"]').forEach(a => {
                const href = a.getAttribute('href');
                if (!href) return;
                const clean = cleanPath(href);
                const m = clean.match(/--(\d+)\/?$/);
                if (!m) return;
                tryStore(m[1], href);
            });

            return result;
        }
    """)

LOAD_MORE_SELECTORS = [
    'button:has-text("Показать ещё")',
    'button:has-text("Показать еще")',
    'button:has-text("Загрузить ещё")',
    'button:has-text("Загрузить еще")',
    'button:has-text("Показать все")',
    'button:has-text("Показать всё")',
    'button:has-text("Ещё товары")',
    'button:has-text("Еще товары")',
    'button:has-text("Показать ещё товары")',
    '[data-qa*="load-more"]',
    '[data-qa*="loadMore"]',
    '[data-qa*="show-more"]',
    '[data-qa*="showMore"]',
    '[data-qa*="pagination-next"]',
]

async def click_all_load_more(page):
    total = 0
    for sel in LOAD_MORE_SELECTORS:
        try:
            btns = page.locator(sel)
            count = await btns.count()
            for i in range(count):
                try:
                    btn = btns.nth(i)
                    if await btn.is_visible(timeout=200):
                        try:
                            await btn.scroll_into_view_if_needed(timeout=800)
                        except Exception:
                            pass
                        await btn.click(timeout=2000)
                        await page.wait_for_timeout(500)
                        total += 1
                except Exception:
                    continue
        except Exception:
            continue
    return total

async def load_and_scrape_products(page, global_url_map, max_rounds=60):
    prev_dom_count = -1
    stable_rounds = 0

    for _ in range(max_rounds):
        try:
            dom_urls = await scrape_product_urls_from_dom(page)
        except Exception:
            dom_urls = {}

        new_this_round = 0
        for plu, url in dom_urls.items():
            if plu not in global_url_map:
                global_url_map[plu] = url
                new_this_round += 1

        await try_dismiss_age_gate(page)

        try:
            dom_count = await page.locator('[data-qa^="product-card-"]').count()
        except Exception:
            dom_count = prev_dom_count

        if new_this_round == 0 and dom_count == prev_dom_count:
            stable_rounds += 1
            if stable_rounds >= 4:
                break
        else:
            stable_rounds = 0
        prev_dom_count = dom_count

        try:
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await page.wait_for_timeout(1200)
        except Exception:
            pass

        clicked = await click_all_load_more(page)
        if clicked:
            try:
                await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                await page.wait_for_timeout(1200)
            except Exception:
                pass

    try:
        for plu, url in (await scrape_product_urls_from_dom(page)).items():
            global_url_map.setdefault(plu, url)
    except Exception:
        pass

async def resolve_missing_via_fetch(page, missing_plus, batch_size=30):
    if not missing_plus:
        return {}

    log(f"\n🔍 Разрешение {len(missing_plus)} PLU через fetch-редиректы...")
    resolved = {}
    plus_list = [str(p) for p in missing_plus]

    for i in range(0, len(plus_list), batch_size):
        batch = plus_list[i:i + batch_size]
        try:
            result = await page.evaluate("""
                async (plus) => {
                    const results = {};
                    const patterns = [
                        (plu) => `/product/${plu}/`,
                        (plu) => `/product/--${plu}/`,
                    ];
                    const promises = [];
                    for (const plu of plus) {
                        promises.push((async () => {
                            for (const pat of patterns) {
                                try {
                                    const resp = await fetch(pat(plu), {
                                        method: 'GET',
                                        redirect: 'follow',
                                        credentials: 'include'
                                    });
                                    if (resp.ok && resp.url) {
                                        const m = resp.url.match(/\\/product\\/[^/]+--\\d+\\/?$/);
                                        if (m) {
                                            results[plu] = resp.url.split('?')[0].split('#')[0];
                                            return;
                                        }
                                    }
                                } catch (e) {}
                            }
                        })());
                    }
                    await Promise.all(promises);
                    return results;
                }
            """, batch)

            for plu, url in (result or {}).items():
                if is_valid_product_url(url):
                    resolved[plu] = url
        except Exception as e:
            log(f"   ⚠️ Батч-ошибка: {e}")

        done = min(i + batch_size, len(plus_list))
        log(f"   🔗 {done}/{len(plus_list)} обработано, найдено: {len(resolved)}")

    return resolved

def extract_products(data, parent_name=""):
    items = []
    if isinstance(data, dict):
        if "plu" in data and "name" in data:
            price_info = data.get("prices")
            price = price_info.get("regular") if price_info else "Нет в наличии"
            items.append({
                "parent_category": parent_name,
                "plu": data.get("plu"),
                "name": data.get("name"),
                "price": price,
                "weight": clean_weight(data.get("property_clarification")),
                "rating": data.get("rating", {}).get("rating_average", 0) if data.get("rating") else 0,
                "product_url": build_product_url(data),
                "in_stock": data.get("is_available")
            })
            return items
        for k, v in data.items():
            if isinstance(v, (dict, list)):
                sub_parent = v.get("name") if isinstance(v, dict) and "name" in v and "plu" not in v else parent_name
                items.extend(extract_products(v, sub_parent))
    elif isinstance(data, list):
        for item in data:
            items.extend(extract_products(item, parent_name))
    return items

def _find_product_raws(node, out=None, limit=20):
    if out is None:
        out = []
    if len(out) >= limit:
        return out
    if isinstance(node, dict):
        if "plu" in node and "name" in node:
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

async def main():
    os.makedirs(RESULTS_DIR, exist_ok=True)
    log(f"📂 Папка результатов: {RESULTS_DIR}")

    all_categories_data = {}
    global_url_map = {}
    sample_dumped = {"done": False}

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir="./chrome_profile_chizhik",
            channel="chrome",
            headless=False,
            viewport={"width": 1440, "height": 900},
        )

        page = context.pages[0] if context.pages else await context.new_page()

        # === ЗАГРУЗКА СЕССИИ (COOKIES + LOCALSTORAGE) ===
        if os.path.exists(STATE_JSON):
            log("♻️ Загружаем сохраненную сессию из chizhik_state.json...")
            with open(STATE_JSON, "r", encoding="utf-8") as f:
                state = json.load(f)
            
            # 1. Восстанавливаем cookie
            if state.get("cookies"):
                await context.add_cookies(state["cookies"])
                log(f"✅ Восстановлено {len(state['cookies'])} cookie.")

            # 2. Восстанавливаем localStorage
            origins = state.get("origins", [])
            ls_items = []
            for origin in origins:
                if origin.get("origin") == "https://chizhik.club":
                    ls_items = origin.get("localStorage", [])
                    break
            
            if ls_items:
                log("🌐 Открываем сайт для применения localStorage...")
                await page.goto("https://chizhik.club/", wait_until="domcontentloaded")
                await page.wait_for_timeout(1000)
                
                # Впрыскиваем данные (жестко)
                js_ls_data = {item["name"]: item["value"] for item in ls_items}
                await page.evaluate(f"""
                    () => {{
                        const data = {json.dumps(js_ls_data)};
                        for (const key in data) {{
                            window.localStorage.setItem(key, data[key]);
                        }}
                    }}
                """)
                log("🔄 Перезагружаем страницу, чтобы сайт применил магазин...")
                await page.reload(wait_until="domcontentloaded")
                await page.wait_for_timeout(3000)
                log("✅ localStorage успешно применен.")
        else:
            log("⚠️ Файл chizhik_state.json не найден. Запустите скрипт сохранения.")

        captured_products = {}
        current_cat_name = ""

        async def handle_response(response):
            if "app.chizhik.club" in response.url and response.status == 200:
                try:
                    data = await response.json()
                    found = extract_products(data, parent_name=current_cat_name)
                    if found:
                        for item in found:
                            captured_products[item["plu"]] = item
                        if not sample_dumped["done"]:
                            raws = _find_product_raws(data, limit=20)
                            if raws:
                                try:
                                    with open(f"{RESULTS_DIR}/_sample_products_api.json", "w", encoding="utf-8") as f:
                                        json.dump(raws, f, ensure_ascii=False, indent=2)
                                    sample_dumped["done"] = True
                                    keys = sorted(raws[0].keys())
                                    log(f"   📝 Дамп 20 товаров API → _sample_products_api.json")
                                    log(f"   📋 Поля первого товара: {keys}")
                                except Exception:
                                    pass
                except Exception:
                    pass

        page.on("response", handle_response)

        # === CATEGORY SCRAPING ===
        for cat_name, url in CATEGORIES.items():
            log(f"\n--- Обработка категории: {cat_name} ---")
            current_cat_name = cat_name
            captured_products.clear()

            try:
                await page.goto(url, wait_until="domcontentloaded")
                await page.wait_for_timeout(3500)
                await try_dismiss_age_gate(page)

                await load_and_scrape_products(page, global_url_map)
                log(f"   🌍 Глобальная карта PLU→URL: {len(global_url_map)}")

                next_data_str = await page.evaluate("""
                    () => {
                        try {
                            const el = document.getElementById('__NEXT_DATA__');
                            return el ? el.textContent : null;
                        } catch (e) { return null; }
                    }
                """)
                if next_data_str:
                    next_data = json.loads(next_data_str)
                    found = extract_products(next_data, parent_name=cat_name)
                    if found:
                        for item in found:
                            captured_products[item["plu"]] = item

                final_products = list(captured_products.values())
                matched_here = 0
                for p in final_products:
                    plu_key = str(p["plu"]) if p.get("plu") is not None else None
                    if plu_key and plu_key in global_url_map:
                        p["product_url"] = global_url_map[plu_key]
                        matched_here += 1

                if final_products:
                    all_categories_data[cat_name] = final_products
                    log(f"✅ Из API: {len(final_products)} | совпало с картой: {matched_here}")

            except Exception as e:
                log(f"❌ Ошибка при обработке {cat_name}: {e}")

        # ==========================================
        # 🔍 FALLBACK: fetch products that still have no URL
        # ==========================================
        missing_plus = set()
        for products in all_categories_data.values():
            for p in products:
                plu_key = str(p["plu"]) if p.get("plu") is not None else None
                if plu_key and not p.get("product_url") and plu_key not in global_url_map:
                    missing_plus.add(plu_key)

        if missing_plus:
            resolved = await resolve_missing_via_fetch(page, missing_plus)
            if resolved:
                log(f"   ✅ Разрешено через fetch: {len(resolved)}")
                for plu, url in resolved.items():
                    global_url_map[plu] = url
            else:
                log(f"   ⚠️ fetch не помог — 0 разрешено")

        await context.close()

    # Apply the global URL map
    log("\n🌍 Применяю глобальную карту URL...")
    globally_filled = 0
    for products in all_categories_data.values():
        for p in products:
            plu_key = str(p["plu"]) if p.get("plu") is not None else None
            if plu_key and plu_key in global_url_map and not p.get("product_url"):
                p["product_url"] = global_url_map[plu_key]
                globally_filled += 1
            if p.get("product_url") and not is_valid_product_url(p["product_url"]):
                p["product_url"] = None
    log(f"✨ Дозаполнено: {globally_filled}")

    # Save individual files
    log("\n💾 Сохранение индивидуальных файлов...")
    for cat_name, products in all_categories_data.items():
        safe_filename = re.sub(r"[^\w\-]+", "_", cat_name).strip("_")
        with open(f"{RESULTS_DIR}/{safe_filename}.json", "w", encoding="utf-8") as f:
            json.dump(products, f, ensure_ascii=False, indent=2)
        with open(f"{RESULTS_DIR}/{safe_filename}.csv", "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
            writer.writeheader()
            writer.writerows(products)

    # Remove duplicates
    log("\n🧹 Очистка дубликатов...")
    VIRTUAL_CATS = {"Main catalog", "Products of previous week", "Products of this week"}
    real_category_plus = set()
    for cat_name, products in all_categories_data.items():
        if cat_name not in VIRTUAL_CATS:
            for p in products:
                real_category_plus.add(p["plu"])

    cleaned_data = {}
    removed_count = 0
    for cat_name, products in all_categories_data.items():
        seen_plus = set()
        cleaned_products = []
        for p in products:
            plu = p["plu"]
            if cat_name in VIRTUAL_CATS and plu in real_category_plus:
                removed_count += 1
                continue
            if plu not in seen_plus:
                seen_plus.add(plu)
                cleaned_products.append(p)
        if cleaned_products:
            cleaned_data[cat_name] = cleaned_products
    log(f"✨ Удалено из виртуальных: {removed_count}")

    # Combined files
    all_products_flat = []
    for cat_name, products in cleaned_data.items():
        all_products_flat.extend(products)

    with open(f"{RESULTS_DIR}/CHIZHIK_ALL_PRODUCTS.json", "w", encoding="utf-8") as f:
        json.dump(cleaned_data, f, ensure_ascii=False, indent=2)
    with open(f"{RESULTS_DIR}/CHIZHIK_ALL_PRODUCTS.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(all_products_flat)
    with open(COMBINED_RESULTS, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(all_products_flat)

    # Separate file for products without a link
    without_list = [x for x in all_products_flat if not x.get("product_url")]
    with open(f"{RESULTS_DIR}/_missing_urls.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(without_list)

    total = len(all_products_flat)
    with_url = total - len(without_list)

    log(f"\n🎉 Готово! Всего товаров: {total}")
    log(f"🔗 Со ссылкой: {with_url}")
    log(f"⚠️ Без ссылки: {len(without_list)}")
    log(f"📝 Список без ссылки → {RESULTS_DIR}/_missing_urls.csv")

    if without_list:
        log("\n📊 Без ссылки по категориям:")
        stats = []
        for cat_name, products in cleaned_data.items():
            missing = sum(1 for p in products if not p.get("product_url"))
            if missing:
                stats.append((missing, len(products), cat_name))
        stats.sort(reverse=True)
        for missing, cat_total, cat_name in stats:
            log(f"   • {cat_name}: {missing}/{cat_total}")

    summary_path = f"{RESULTS_DIR}/_run_summary.txt"
    with open(summary_path, "w", encoding="utf-8") as f:
        f.write("Отчет о выполнении парсера Чижик\n")
        f.write(f"Дата: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Всего: {total} | Со ссылкой: {with_url} | Без ссылки: {len(without_list)}\n")
        f.write(f"Размер глобальной карты: {len(global_url_map)}\n")
        f.write("=" * 50 + "\n")
        for msg in log_messages:
            f.write(msg + "\n")

if __name__ == "__main__":
    asyncio.run(main())