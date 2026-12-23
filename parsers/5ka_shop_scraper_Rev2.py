import asyncio
import json
import os
import csv
import datetime
import re
from patchright.async_api import async_playwright
from pathlib import Path


# ==========================================
# 📦 СПИСОК КАТЕГОРИЙ
# ==========================================
CATEGORIES = {
    "«Пятёрочка» выручает!": "https://5ka.ru/catalog/«pyatyorochka»-vyruchaet!--251C17045/",
    "Скидки недели": "https://5ka.ru/catalog/skidki-nedeli--251C17046/",
    "Выгодно": "https://5ka.ru/catalog/vygodno--251C17047/",
    "Новинки с доставкой": "https://5ka.ru/catalog/novinki-s-dostavkoy--251C17048/",
    "Готовая еда": "https://5ka.ru/catalog/gotovaya-eda--251C12884/",
    "Комбо": "https://5ka.ru/catalog/kombo--251C14820/",
    "Завтраки": "https://5ka.ru/catalog/zavtraki--251C12891/",
    "Перекусы и напитки": "https://5ka.ru/catalog/perekusy-i-napitki--251C13103/",
    "Салаты и закуски": "https://5ka.ru/catalog/salaty-i-zakuski--251C13979/",
    "Основные блюда и супы": "https://5ka.ru/catalog/osnovnye-blyuda-i-supy--251C13980/",
    "Суши и роллы": "https://5ka.ru/catalog/sushi-i-rolly--251C13106/",
    "Наша пекарня": "https://5ka.ru/catalog/nasha-pekarnya--251C13109/",
    "Вся готовая еда": "https://5ka.ru/catalog/vsya-gotovaya-eda--251C16710/",
    "Овощи, фрукты, орехи": "https://5ka.ru/catalog/ovoshchi-frukty-orekhi--251C51627/",
    "Овощи, зелень, грибы": "https://5ka.ru/catalog/ovoshchi-zelen-griby--251C51628/",
    "Фрукты, ягоды": "https://5ka.ru/catalog/frukty-yagody--251C51643/",
    "Орехи, сухофрукты": "https://5ka.ru/catalog/orekhi-sukhofrukty--251C51646/",
    "Замороженные овощи, фрукты": "https://5ka.ru/catalog/zamorozhennye-ovoshchi-frukty--251C51647/",
    "Консервы, соленья": "https://5ka.ru/catalog/konservy-solenya--251C51648/",
    "Молочные продукты, яйца": "https://5ka.ru/catalog/molochnye-produkty-yaytsa--251C51940/",
    "Молоко, сливки": "https://5ka.ru/catalog/moloko-slivki--251C51941/",
    "Творог, сметана": "https://5ka.ru/catalog/tvorog-smetana--251C51979/",
    "Сыр": "https://5ka.ru/catalog/syr--251C51985/",
    "Кефир, ряженка": "https://5ka.ru/catalog/kefir-ryazhenka--251C51994/",
    "Йогурты, сырки, десерты": "https://5ka.ru/catalog/yogurty-syrki-deserty--251C52002/",
    "Масло, маргарин": "https://5ka.ru/catalog/maslo-margarin--251C52027/",
    "Яйца": "https://5ka.ru/catalog/yaytsa--251C52032/",
    "Хлеб и выпечка": "https://5ka.ru/catalog/khleb-i-vypechka--251C12888/",
    "Испекли для вас": "https://5ka.ru/catalog/ispekli-dlya-vas--251C13088/",
    "Хлеб, лаваш": "https://5ka.ru/catalog/khleb-lavash--251C13089/",
    "Сдоба, выпечка": "https://5ka.ru/catalog/sdoba-vypechka--251C13090/",
    "Хлебцы, сухари": "https://5ka.ru/catalog/khlebtsy-sukhari--251C13091/",
    "Мясо, птица, колбасы": "https://5ka.ru/catalog/myaso-ptitsa-kolbasy--251C52037/",
    "Мясо, птица": "https://5ka.ru/catalog/myaso-ptitsa--251C52038/",
    "Фарш, полуфабрикаты": "https://5ka.ru/catalog/farsh-polufabrikaty--251C52396/",
    "Колбасы, деликатесы": "https://5ka.ru/catalog/kolbasy-delikatesy--251C52434/",
    "Тушёнка, консервы": "https://5ka.ru/catalog/tushyonka-konservy--251C52435/",
    "Шашлык, гриль": "https://5ka.ru/catalog/shashlyk-gril--251C52436/",
    "Рыба и морепродукты": "https://5ka.ru/catalog/ryba-i-moreprodukty--251C12890/",
    "Рыба": "https://5ka.ru/catalog/ryba--251C13077/",
    "Морепродукты": "https://5ka.ru/catalog/moreprodukty--251C13078/",
    "Котлеты, фарш": "https://5ka.ru/catalog/kotlety-farsh--251C13079/",
    "Икра, закуски": "https://5ka.ru/catalog/ikra-zakuski--251C13080/",
    "Сладости": "https://5ka.ru/catalog/sladosti--251C12900/",
    "Шоколад, конфеты": "https://5ka.ru/catalog/shokolad-konfety--251C13070/",
    "Печенье, вафли, пряники": "https://5ka.ru/catalog/pechene-vafli-pryaniki--251C13071/",
    "Зефир, мармелад, халва": "https://5ka.ru/catalog/zefir-marmelad-khalva--251C13072/",
    "Торты, пирожные": "https://5ka.ru/catalog/torty-pirozhnye--251C13073/",
    "Мороженое": "https://5ka.ru/catalog/morozhenoe--251C13074/",
    "Жвачка, леденцы, драже": "https://5ka.ru/catalog/zhvachka-ledentsy-drazhe--251C13075/",
    "Варенье, мёд, пасты": "https://5ka.ru/catalog/varene-myod-pasty--251C13076/",
    "Снеки и чипсы": "https://5ka.ru/catalog/sneki-i-chipsy--251C12901/",
    "Чипсы, сухарики": "https://5ka.ru/catalog/chipsy-sukhariki--251C13064/",
    "Соломка, крекеры": "https://5ka.ru/catalog/solomka-krekery--251C13065/",
    "Мясные и сырные снеки": "https://5ka.ru/catalog/myasnye-i-syrnye-sneki--251C13066/",
    "Рыбные снеки": "https://5ka.ru/catalog/rybnye-sneki--251C13067/",
    "Кукурузные снеки": "https://5ka.ru/catalog/kukuruznye-sneki--251C13068/",
    "Орехи, семечки": "https://5ka.ru/catalog/orekhi-semechki--251C13069/",
    "Бакалея": "https://5ka.ru/catalog/bakaleya--251C52954/",
    "Макароны, крупы": "https://5ka.ru/catalog/makarony-krupy--251C52952/",
    "Хлопья, каши, мюсли": "https://5ka.ru/catalog/khlopya-kashi-myusli--251C52955/",
    "Чай, кофе, какао": "https://5ka.ru/catalog/chay-kofe-kakao--251C52956/",
    "Сахар, соль, специи": "https://5ka.ru/catalog/sakhar-sol-spetsii--251C52957/",
    "Масло, уксус": "https://5ka.ru/catalog/maslo-uksus--251C52958/",
    "Майонез, кетчуп, соусы": "https://5ka.ru/catalog/mayonez-ketchup-sousy--251C52959/",
    "Консервы, соленья (бакалея)": "https://5ka.ru/catalog/konservy-solenya--251C52960/",
    "Ингредиенты для выпечки": "https://5ka.ru/catalog/ingredienty-dlya-vypechki--251C52961/",
    "Быстро приготовить": "https://5ka.ru/catalog/bystro-prigotovit--251C52962/",
    "Замороженные продукты": "https://5ka.ru/catalog/zamorozhennye-produkty--251C52970/",
    "Пельмени, вареники": "https://5ka.ru/catalog/pelmeni-vareniki--251C52972/",
    "Котлеты, мясо": "https://5ka.ru/catalog/kotlety-myaso--251C52973/",
    "Рыба, дары моря": "https://5ka.ru/catalog/ryba-dary-morya--251C52974/",
    "Блины, готовые блюда": "https://5ka.ru/catalog/bliny-gotovye-blyuda--251C52975/",
    "Выпечка, тесто": "https://5ka.ru/catalog/vypechka-testo--251C52976/",
    "Овощи, фрукты": "https://5ka.ru/catalog/ovoshchi-frukty--251C52977/",
    "Мороженое, десерты": "https://5ka.ru/catalog/morozhenoe-deserty--251C52978/",
    "Вода и напитки": "https://5ka.ru/catalog/voda-i-napitki--251C12904/",
    "Вода": "https://5ka.ru/catalog/voda--251C13042/",
    "Газировка": "https://5ka.ru/catalog/gazirovka--251C13043/",
    "Соки, морсы": "https://5ka.ru/catalog/soki-morsy--251C13044/",
    "Холодный чай, квас": "https://5ka.ru/catalog/kholodnyy-chay-kvas--251C13045/",
    "Пиво, вино, энергетики": "https://5ka.ru/catalog/pivo-vino-energetiki--251C13047/",
    "Здоровый выбор": "https://5ka.ru/catalog/zdorovyy-vybor--251C12905/",
    "Вкус & Польза": "https://5ka.ru/catalog/vkus-i-polza--251C14206/",
    "Перекус с пользой": "https://5ka.ru/catalog/perekus-s-polzoy--251C13037/",
    "Веган, без глютена": "https://5ka.ru/catalog/vegan-bez-glyutena--251C13038/",
    "Напитки": "https://5ka.ru/catalog/napitki--251C13039/",
    "Спортивное питание": "https://5ka.ru/catalog/sportivnoe-pitanie--251C13040/",
    "Без лактозы, халяль": "https://5ka.ru/catalog/bez-laktozy-khalyal--251C13041/",
    "Бытовая химия, уборка": "https://5ka.ru/catalog/bytovaya-khimiya-uborka--251C55982/",
    "Стирка": "https://5ka.ru/catalog/stirka--251C55986/",
    "Средства для посуды": "https://5ka.ru/catalog/sredstva-dlya-posudy--251C55987/",
    "Чистящие средства": "https://5ka.ru/catalog/chistyashchie-sredstva--251C55988/",
    "Инвентарь для уборки": "https://5ka.ru/catalog/inventar-dlya-uborki--251C55989/",
    "Ароматы для дома": "https://5ka.ru/catalog/aromaty-dlya-doma--251C55990/",
    "Уход за одеждой, обувью": "https://5ka.ru/catalog/ukhod-za-odezhdoy-obuvyu--251C55991/",
    "Красота, гигиена, аптека": "https://5ka.ru/catalog/krasota-gigiena-apteka--251C55984/",
    "Личная гигиена": "https://5ka.ru/catalog/lichnaya-gigiena--251C56081/",
    "Средства для душа, ванной": "https://5ka.ru/catalog/sredstva-dlya-dusha-vannoy--251C56150/",
    "Уход за волосами": "https://5ka.ru/catalog/ukhod-za-volosami--251C56151/",
    "Уход за кожей": "https://5ka.ru/catalog/ukhod-za-kozhey--251C56152/",
    "Бритьё, депиляция": "https://5ka.ru/catalog/brityo-depilyatsiya--251C56153/",
    "Уход за полостью рта": "https://5ka.ru/catalog/ukhod-za-polostyu-rta--251C56154/",
    "Домашняя аптечка": "https://5ka.ru/catalog/domashnyaya-aptechka--251C56155/",
    "Детские товары": "https://5ka.ru/catalog/detskie-tovary--251C55979/",
    "Детское питание": "https://5ka.ru/catalog/detskoe-pitanie--251C56116/",
    "Напитки детям": "https://5ka.ru/catalog/napitki-detyam--251C56117/",
    "Подгузники, уход": "https://5ka.ru/catalog/podguzniki-ukhod--251C56118/",
    "Бытовая химия": "https://5ka.ru/catalog/bytovaya-khimiya--251C56069/",
    "Игрушки, игры": "https://5ka.ru/catalog/igrushki-igry--251C56119/",
    "Канцелярия, творчество": "https://5ka.ru/catalog/kantselyariya-tvorchestvo--251C56120/",
    "Для животных": "https://5ka.ru/catalog/dlya-zhivotnykh--251C12907/",
    "Для кошек": "https://5ka.ru/catalog/dlya-koshek--251C13029/",
    "Для собак": "https://5ka.ru/catalog/dlya-sobak--251C13030/",
    "Для других питомцев": "https://5ka.ru/catalog/dlya-drugikh-pitomtsev--251C13031/",
    "Кухня, дом, дача": "https://5ka.ru/catalog/kukhnya-dom-dacha--251C55985/",
    "Кухня": "https://5ka.ru/catalog/kukhnya--251C56137/",
    "Хозтовары": "https://5ka.ru/catalog/khoztovary--251C57464/",
    "Дача, сад": "https://5ka.ru/catalog/dacha-sad--251C57466/",
    "Декор, праздник": "https://5ka.ru/catalog/dekor-prazdnik--251C57467/",
    "Одежда, аксессуары": "https://5ka.ru/catalog/odezhda-aksessuary--251C57468/",
}

FIELDNAMES = [
    "parent_category", "plu", "name", "price",
    "weight", "rating", "image", "in_stock", "url",
]

LIMIT = 500
MAX_OFFSET = 1000
MAX_RETRIES = 3
MAX_DEPTH = 3
MAX_SUBCATS = 60


PROJECT_ROOT = Path(__file__).resolve().parents[1]  # greedy_toads/
COMBINED_RESULTS = PROJECT_ROOT / "product_lists" / "5_KA_ALL_PRODUCTS.csv"
STATE_JSON = PROJECT_ROOT / "service_scripts" / "5ka_state.json"
RESULTS_DIR = PROJECT_ROOT / "results_5ka"

log_messages = []
def log(msg):
    print(msg)
    log_messages.append(msg)

# ---------------- product extractor ----------------
def extract_products(data, parent_name=""):
    items = []
    if isinstance(data, dict):
        if "plu" in data and "name" in data:
            price_info = data.get("prices") or {}
            if isinstance(price_info, dict):
                price = price_info.get("regular") or price_info.get("price") or "Нет в наличии"
            else:
                price = data.get("price", "Нет в наличии")

            image_url = None
            if "image_links" in data and isinstance(data["image_links"], dict):
                small = data["image_links"].get("small", [])
                if small:
                    image_url = small[0]
            elif "image_url" in data:
                image_url = data["image_url"]

            plu_val = data.get("plu")
            slug = data.get("slug") or data.get("url_slug") or data.get("code")
            if slug and plu_val:
                product_url = f"https://5ka.ru/product/{slug}--{plu_val}/"
            elif plu_val:
                product_url = f"https://5ka.ru/product/--{plu_val}/"
            else:
                product_url = None

            unique_id = data.get("plu") or data.get("id") or f"{parent_name}:{data.get('name','')}"
            items.append({
                "parent_category": parent_name,
                "plu": unique_id,
                "name": data.get("name"),
                "price": price,
                "weight": data.get("property_clarification") or data.get("weight"),
                "rating": data.get("rating", {}).get("rating_average", 0)
                          if isinstance(data.get("rating"), dict) else 0,
                "image": image_url,
                "in_stock": data.get("is_available", True),
                "url": product_url,
            })
            return items

        for _k, v in data.items():
            if isinstance(v, (dict, list)):
                sub_parent = v.get("name") if (
                    isinstance(v, dict) and "name" in v and "plu" not in v
                ) else parent_name
                items.extend(extract_products(v, sub_parent))
    elif isinstance(data, list):
        for item in data:
            items.extend(extract_products(item, parent_name))
    return items

# ---------------- HTTP helper ----------------
async def _fetch_json(page, url, headers, retries=MAX_RETRIES):
    last = None
    for attempt in range(retries):
        try:
            r = await page.evaluate("""
                async (params) => {
                    try {
                        const resp = await fetch(params.url, {
                            method: 'GET', headers: params.headers, credentials: 'include'
                        });
                        if (!resp.ok) {
                            const t = await resp.text();
                            return { error: resp.status, body: t.substring(0, 400) };
                        }
                        return await resp.json();
                    } catch (e) { return { error: 'network', body: String(e) }; }
                }
            """, {"url": url, "headers": headers})

            if isinstance(r, dict) and "error" in r:
                last = r
                err = r["error"]
                retryable = (isinstance(err, int) and (err >= 500 or err == 429)) or err == "network"
                if retryable and attempt < retries - 1:
                    wait = 2 ** attempt
                    log(f"  ⟳ Повтор {attempt+1}/{retries} через {wait}s (err={err})")
                    await asyncio.sleep(wait)
                    continue
                return r
            return r
        except Exception as e:
            last = {"error": "exception", "body": str(e)}
            if attempt < retries - 1:
                await asyncio.sleep(2 ** attempt)
    return last

# ---------------- subcategory discovery ----------------
async def extract_subcategory_links(page, exclude_id):
    try:
        result = await page.evaluate("""
            (excludeId) => {
                const seen = new Map();
                const pattern = /^https:\\/\\/5ka\\.ru\\/catalog\\/[^\\/]+--([0-9A-Za-z]+)\\/?$/;
                const add = (a) => {
                    const href = a.href.split('?')[0].split('#')[0];
                    const m = href.match(pattern);
                    if (!m) return;
                    const id = m[1];
                    if (id === excludeId) return;
                    if (seen.has(id)) return;
                    const name = (a.textContent || '').trim().replace(/\\s+/g, ' ');
                    if (!name || name.length > 120) return;
                    seen.set(id, { id: id, url: href, name: name });
                };
                document.querySelectorAll(
                    '[class*="ubcategor" i], [data-testid*="ubcategor" i], ' +
                    '[class*="category-list" i], [class*="categoryList" i], ' +
                    '[class*="categories-list" i]'
                ).forEach(c => c.querySelectorAll('a[href*="/catalog/"]').forEach(add));
                if (seen.size === 0) {
                    document.querySelectorAll('a[href*="/catalog/"]').forEach(a => {
                        if (!a.querySelector('img, picture, [style*="background-image"]')) return;
                        add(a);
                    });
                }
                return Array.from(seen.values());
            }
        """, exclude_id)
        return result or []
    except Exception as e:
        log(f"  ⚠️ Ошибка извлечения подкатегорий: {e}")
        return []

# ---------------- paginated fetch ----------------
async def fetch_all_pages(page, api_base, store_id, cat_id, parent_name, device_id, include_subcategories=True):
    all_products = {}
    offset = 0
    page_count = 0
    hit_cap = False
    seen_signatures = set()

    headers = {
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        "X-Platform": "webapp",
        "X-Device-Id": device_id,
        "X-App-Version": "tc5-v250312-31214353",
        "Origin": "https://5ka.ru",
        "Referer": "https://5ka.ru/",
    }

    while True:
        if offset >= MAX_OFFSET:
            break
        api_url = (
            f"{api_base}/stores/{store_id}/categories/{cat_id}/products"
            f"?mode=delivery&include_subcategories={str(include_subcategories).lower()}"
            f"&include_restrict=true&limit={LIMIT}&offset={offset}"
        )
        data = await _fetch_json(page, api_url, headers)

        if isinstance(data, dict) and "error" in data:
            body = str(data.get("body", ""))
            if "limit + offset" in body:
                hit_cap = True
                log(f"  🚧 API-лимит 1000 достигнут (offset={offset}) — декомпозиция.")
            else:
                log(f"  ⚠️ Ошибка fetch (offset={offset}): {data['error']}. Ответ: {body[:200]}")
            break

        products = extract_products(data, parent_name=parent_name)
        if not products:
            log(f"  ✅ Конец списка (offset={offset}).")
            break

        sig = tuple(sorted(p["plu"] for p in products))
        if sig in seen_signatures:
            log(f"  ⚠️ Повторная страница (offset={offset}).")
            break
        seen_signatures.add(sig)

        new = 0
        for p in products:
            if p["plu"] not in all_products:
                all_products[p["plu"]] = p
                new += 1
        page_count += 1
        log(f"  📄 Стр. {page_count}: +{new} (всего {len(all_products)}, offset={offset})")

        if len(products) < LIMIT:
            log("  ✅ Последняя страница.")
            break
        offset += LIMIT

    return list(all_products.values()), page_count, hit_cap

# ---------------- recursive fetch ----------------
async def fetch_category_complete(page, api_base, store_id, cat_id, cat_name, device_id, cat_url, depth=0):
    if depth > MAX_DEPTH:
        log(f"  ⚠️ Максимальная глубина рекурсии ({MAX_DEPTH}).")
        return [], 0

    products, pages, hit_cap = await fetch_all_pages(
        page, api_base, store_id, cat_id, cat_name, device_id, include_subcategories=True,
    )

    if not hit_cap:
        return products, pages

    log(f"  🔍 Поиск подкатегорий для «{cat_name}» (depth={depth})...")

    if depth > 0 and cat_url:
        try:
            await page.goto(cat_url, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(3000)
        except Exception as e:
            log(f"  ⚠️ Не удалось открыть {cat_url}: {e}")
            return products, pages

    subcats = await extract_subcategory_links(page, cat_id)
    if len(subcats) > MAX_SUBCATS:
        log(f"  ⚠️ Найдено {len(subcats)} «подкатегорий» — обрезаю до {MAX_SUBCATS}.")
        subcats = subcats[:MAX_SUBCATS]

    if not subcats:
        log(f"  ⚠️ Подкатегории не найдены — «{cat_name}» остаётся неполной ({len(products)} шт.).")
        return products, pages

    log(f"  📂 Найдено подкатегорий: {len(subcats)}")
    for sc in subcats:
        log(f"     • {sc['name']} ({sc['id']})")

    all_products = {p["plu"]: p for p in products}
    total_pages = pages

    for i, sub in enumerate(subcats, 1):
        log(f"  ↳ [{i}/{len(subcats)}] {sub['name']}")
        try:
            sub_products, sub_pages = await fetch_category_complete(
                page, api_base, store_id, sub["id"], cat_name, device_id, sub["url"], depth + 1,
            )
        except Exception as e:
            log(f"     ❌ Ошибка: {e}")
            continue

        added = 0
        for p in sub_products:
            if p["plu"] not in all_products:
                all_products[p["plu"]] = p
                added += 1
        total_pages += sub_pages
        log(f"     +{added} новых (итого {len(all_products)})")

    return list(all_products.values()), total_pages

# ---------------- save category ----------------
def save_category(cat_name, products):
    safe = cat_name.replace(" ", "_")
    json_path = os.path.join(RESULTS_DIR, f"{safe}.json")
    csv_path = os.path.join(RESULTS_DIR, f"{safe}.csv")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(products, f, ensure_ascii=False, indent=2)
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDNAMES)
        w.writeheader()
        w.writerows(products)
    return json_path, csv_path

# ---------------- main ----------------
async def main():
    print("🚀 СКРИПТ ЗАПУЩЕН")
    
    # 1. Проверка папки
    print(f"📁 Папка результатов: {os.path.abspath(RESULTS_DIR)}")
    os.makedirs(RESULTS_DIR, exist_ok=True)
    
    # 2. Проверка файла сессии
    if os.path.exists(STATE_JSON):
        print("✅ Файл 5ka_state.json найден")
    else:
        print("⚠️ Файл 5ka_state.json НЕ НАЙДЕН (адрес не будет выбран)")
        
    # 3. Проверка списка категорий
    print(f"📦 Загружено категорий: {len(CATEGORIES)}")
    
    # 4. Проверка браузера
    print("🌐 Запускаем браузер...")
    
    os.makedirs(RESULTS_DIR, exist_ok=True)
    all_categories_data = {}

    log(f"ℹ️ LIMIT={LIMIT}, MAX_OFFSET={MAX_OFFSET}, MAX_DEPTH={MAX_DEPTH}")

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir="./chrome_profile_5ka",
            channel="chrome",
            headless=False,
            viewport={"width": 1440, "height": 900},
        )

        # === ЗАГРУЗКА СЕССИИ ===
        if os.path.exists(STATE_JSON):
            print("♻️ Загружаем сохраненную сессию из 5ka_state.json...")
            with open(STATE_JSON, "r", encoding="utf-8") as f:
                state = json.load(f)
            if state.get("cookies"):
                await context.add_cookies(state["cookies"])
                print(f"✅ Восстановлено {len(state['cookies'])} cookie.")
        else:
            print("⚠️ Файл 5ka_state.json не найден. Возможно, адрес не выбран.")

        page = context.pages[0] if context.pages else await context.new_page()

        first_request_info = {}

        async def handle_response(response):
            nonlocal first_request_info
            if ("5d.5ka.ru/api/catalog" in response.url
                    and "/products" in response.url
                    and response.status == 200
                    and not first_request_info):
                m = re.search(r"/stores/([^/]+)/categories/([^/]+)/products", response.url)
                if m:
                    first_request_info["store_id"] = m.group(1)
                    first_request_info["cat_id"] = m.group(2)
                    log(f"  🔍 store_id={m.group(1)}, cat_id={m.group(2)}")

        page.on("response", handle_response)

        for cat_name, url in CATEGORIES.items():
            log(f"\n--- Обработка категории: {cat_name} ---")
            first_request_info.clear()

            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=60000)
                await page.wait_for_timeout(8000)

                if not first_request_info:
                    log(f"⚠️ Не удалось перехватить запрос для {cat_name}.")
                    continue

                store_id = first_request_info["store_id"]
                cat_id = first_request_info["cat_id"]

                device_id = await page.evaluate("""
                    () => localStorage.getItem('x-device-id')
                       || localStorage.getItem('device-id')
                       || localStorage.getItem('deviceId') || null;
                """)
                if not device_id:
                    for c in await context.cookies():
                        if "device" in c["name"].lower():
                            device_id = c["value"]
                            break
                if not device_id:
                    device_id = "web-1234567890"
                log(f"  🆔 x-device-id: {device_id}")

                api_base = "https://5d.5ka.ru/api/catalog/v2"
                final_products, pages_count = await fetch_category_complete(
                    page, api_base, store_id, cat_id, cat_name, device_id, url,
                )

                if final_products:
                    all_categories_data[cat_name] = final_products
                    log(f"✅ Итого: {len(final_products)} товаров (страниц: {pages_count})")

                    json_path, csv_path = save_category(cat_name, final_products)
                    log(f"  💾 Сохранено сразу: {os.path.basename(json_path)} / "
                        f"{os.path.basename(csv_path)} ({len(final_products)} шт.)")
                else:
                    log("⚠️ Товары не найдены.")

            except Exception as e:
                log(f"❌ Ошибка при обработке {cat_name}: {e}")

        await context.close()

    # ---- FINAL: ALL_PRODUCTS ----
    log("\n💾 Собираем ALL_PRODUCTS с дедупликацией по PLU...")
    total_before = sum(len(v) for v in all_categories_data.values())
    seen = {}
    for _cat_name, prods in all_categories_data.items():
        for p in prods:
            key = str(p.get("plu"))
            if key not in seen:
                seen[key] = p
    all_products = list(seen.values())
    duplicates_removed = total_before - len(all_products)

    all_json = os.path.join(RESULTS_DIR, "5KA_ALL_PRODUCTS.json")
    all_csv = os.path.join(RESULTS_DIR, "5_KA_ALL_PRODUCTS.csv")
    all_csv_product_lists = COMBINED_RESULTS
    with open(all_json, "w", encoding="utf-8") as f:
        json.dump(all_products, f, ensure_ascii=False, indent=2)
    with open(all_csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDNAMES)
        w.writeheader()
        w.writerows(all_products)
    with open(all_csv_product_lists, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDNAMES)
        w.writeheader()
        w.writerows(all_products)

    log(f"  Всего строк по категориям: {total_before}")
    log(f"  Уникальных PLU:            {len(all_products)}")
    log(f"  Дубликатов удалено:        {duplicates_removed}")
    log(f"  → {os.path.basename(all_json)} / {os.path.basename(all_csv)}")

    log("\n🎉 Готово!")
    log(f"   Категорий обработано: {len(all_categories_data)}")
    log(f"   Уникальных товаров:   {len(all_products)}")

    with open(os.path.join(RESULTS_DIR, "run_summary.txt"), "w", encoding="utf-8") as f:
        f.write

if __name__ == "__main__":
    asyncio.run(main())