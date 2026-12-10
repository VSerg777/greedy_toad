import asyncio
import json
import os
import sys
import csv
import re
from patchright.async_api import async_playwright
import datetime

# ==========================================
# 🏪 STORE LIST
# ==========================================
SHOPS = {
    "Казань, Закиева ул., Здание 1": "https://chizhik.club/catalog/kazan-zakieva-1-42628--42628/",
    "Казань, Сафиуллина ул., Дом 5": "https://chizhik.club/catalog/kazan-safiullina-5-42837--42837/",
    "Казань, Айдарова ул., Здание 18А": "https://chizhik.club/catalog/kazan-aidarova-18a-32316--32316/",
    "Казань, Лукина ул., Здание 11Д": "https://chizhik.club/catalog/kazan-lukina-11d-29632--29632/",
    "Казань, Сабан ул., Дом 2Г": "https://chizhik.club/catalog/kazan-saban-19-35520--35520/",
    "Казань, Четаева ул., Здание 62Б": "https://chizhik.club/catalog/kazan-chetaeva62b-29162--29162/",
    "Казань, Волгоградская ул., Здание 8": "https://chizhik.club/catalog/kazan-volgogradskaia-8-42811--42811/",
    "Казань, Бондаренко ул., Здание 26": "https://chizhik.club/catalog/kazan-bondarenko-26-43427--43427/",
    "Казань, Беломорская ул., Дом 33": "https://chizhik.club/catalog/kazan-karagandinskaia-37349--37349/",
    "Казань, Мира ул., Дом 7": "https://chizhik.club/catalog/kazan-mira-7-40918--40918/",
    "Казань, Коммунаров ул., Дом 1/6": "https://chizhik.club/catalog/kazan-kommunarov-16-38933--38933/",
    "Казань, Глазунова ул., Дом 6а": "https://chizhik.club/catalog/kazan-glazunova-6a-33161--33161/",
    "Казань, Залесная ул., Дом 44": "https://chizhik.club/catalog/kazan-zalesnaia-44-43373--43373/",
    "Казань, Ботаническая ул., Дом 9": "https://chizhik.club/catalog/kazan-botanicheskaia-9-42421--42421/",
    "Казань, Адоратского ул., Дом 38": "https://chizhik.club/catalog/kazan-adoratskogo38-29363--29363/",
    "Казань, Четаева ул., Дом 16, Корпус 2": "https://chizhik.club/catalog/kazan-chetaeva-16-40916--40916/",
    "Казань, Фрунзе ул., Дом 17": "https://chizhik.club/catalog/kazan-frunze-17-34938--34938/",
    "Казань, Серова ул., Дом 41А, Корпус 2": "https://chizhik.club/catalog/kazan-serova-41a-39117--39117/",
    "Казань, Мира ул., Дом 59": "https://chizhik.club/catalog/kazan-mira-59-36698--36698/",
    "Казань, Пушкина ул., Дом 19": "https://chizhik.club/catalog/kazan-pushkina-19-34469--34469/",
    "Казань, Гудованцева ул., Здание 43Г": "https://chizhik.club/catalog/kazan-gudovantseva43g-29453--29453/",
    "Казань, Аметьевская ул., Дом 72": "https://chizhik.club/catalog/kazan-ametevskaia-72-45770--45770/",
    "Казань, Беломорская ул., Дом 69А": "https://chizhik.club/catalog/kazan-belomorskaia-69a-37229--37229/",
    "Казань, Белинского ул., Здание 18": "https://chizhik.club/catalog/kazan-belinskogo18-29236--29236/",
    "Казань, Спартаковская ул., Здание 84, Корпус 2": "https://chizhik.club/catalog/kazan-spartakovskaia-84-44951--44951/",
    "Казань, Ярышлар ул., Дом 10, Корпус 2": "https://chizhik.club/catalog/kazan-iaryshlar-10-41797--41797/",
    "Казань, Дементьева ул., Дом 72": "https://chizhik.club/catalog/kazan-dementeva-72-35606--35606/",
    "Казань, Революционная ул., Дом 14": "https://chizhik.club/catalog/kazan-revoliutsionnaia14-37758--37758/",
    "Казань, Краснококшайская ул., Дом 119": "https://chizhik.club/catalog/kazan-krasnokokshai-119-35024--35024/",
    "Казань, Воровского ул., Дом 21": "https://chizhik.club/catalog/kazan-vorovskogo-21-43758--43758/",
    "Казань, Мусина ул., Дом 61в": "https://chizhik.club/catalog/kazan-musina-61v-42424--42424/",
    "Казань, Атнинская ул., Дом 1": "https://chizhik.club/catalog/kazan-atninskaia-1-44412--44412/",
    "Казань, Гвардейская ул., Дом 48А": "https://chizhik.club/catalog/kazan-gvardeiskaia-48a-43151--43151/",
    "Казань, Гаврилова ул., Дом 12А": "https://chizhik.club/catalog/kazan-gavrilova12a-29633--29633/",
    "Казань, Мидхата Булатова ул., Дом 1А": "https://chizhik.club/catalog/kazan-bulatova-1a-34088--34088/",
    "Габишево с., Яблоневая ул., Здание 1Д": "https://chizhik.club/catalog/gabishevo-iablonevaia-1g-38934--38934/",
    "Казань, Юлиуса Фучика ул., Здание 92а": "https://chizhik.club/catalog/kazan-fuchika-92a-42229--42229/",
    "Казань, Рашида Нежметдинова ул., Дом 1А": "https://chizhik.club/catalog/kazan-nezhmetdinova-1a-34676--34676/",
    "Казань, Ноксинский Спуск ул., Дом 45": "https://chizhik.club/catalog/kazan-noksin-spusk-4-41312--41312/",
    "Казань, Рихарда Зорге ул., Дом 77": "https://chizhik.club/catalog/kazan-rikharda-zorge-77-33439--33439/",
    "Казань, Братьев Батталовых ул., Дом 20Б, Корпус 2": "https://chizhik.club/catalog/kazan-battalovykh-20b-45568--45568/",
    "Казань, Зур Урам ул., Дом 1К, Корпус 2": "https://chizhik.club/catalog/kazan-zur-uram-1k2-29081--29081/",
    "Казань, Салиха Батыева ул., Дом 2": "https://chizhik.club/catalog/kazan-salikha-batyeva-1-38918--38918/",
    "Казань, Наиля Юсупова ул., Дом 5": "https://chizhik.club/catalog/kazan-nailia-iusupova5-29618--29618/",
    "Казань, Виктора Сажинова ул., Здание 3А": "https://chizhik.club/catalog/kazan-sazhinova-3a-40867--40867/",
    "Пестрецы с., Мелиораторов ул., Дом 40Б": "https://chizhik.club/catalog/pestretsy-melioratorov-35164--35164/",
    "Казань, Аделя Кутуя ул., Дом 72": "https://chizhik.club/catalog/kazan-adelia-kutuia-72-45220--45220/",
    "Казань, Маршала Чуйкова ул., Дом 4": "https://chizhik.club/catalog/kazan-marshchuikova-4-29889--29889/",
    "Казань, Азата Аббасова ул., Дом 4": "https://chizhik.club/catalog/kazan-azata-abbasova-4-43468--43468/",
    "Казань, Академика Павлова ул., Дом 29": "https://chizhik.club/catalog/kazan-akpavlova-29-44950--44950/",
    "Казань, Рихарда Зорге ул., Дом 33": "https://chizhik.club/catalog/kazan-rikharda-zorge-33-38036--38036/",
    "Казань, Галимджана Баруди ул., Дом 8": "https://chizhik.club/catalog/kazan-barudi-8-37747--37747/",
    "Казань, Фатыха Амирхана ул., Дом 40А": "https://chizhik.club/catalog/kazan-fatykha-amirkhana-31003--31003/",
    "Казань, Академика Глушко ул., Дом 9В": "https://chizhik.club/catalog/kazan-akademikglushko9v-31192--31192/",
    "Казань, Юлиуса Фучика ул., Дом 55Б": "https://chizhik.club/catalog/kazan-fuchika-55b-40953--40953/",
    "Казань, Рашида Вагапова ул., Дом 3": "https://chizhik.club/catalog/kazan-vagapova-3-41979--41979/",
    "Казань, Маршала Чуйкова ул., Здание 54А": "https://chizhik.club/catalog/kazan-marshalchuikova54a-31173--31173/",
    "Казань, Нурихана Фаттаха ул., Дом 21/1": "https://chizhik.club/catalog/kazan-nurikhfattakha211-29586--29586/",
    "Казань, Мустая Карима ул., Дом 3": "https://chizhik.club/catalog/kazan-mustaia-karima-3-44378--44378/",
    "Старое Шигалеево с., Камская ул., Здание 2": "https://chizhik.club/catalog/stshigaleevo-kamskaia-2-42292--42292/",
    "Казань, Победы пр-кт, Дом 220Д": "https://chizhik.club/catalog/kazan-pobedy-220d-43436--43436/",
    "Казань, Ямашева пр-кт, Здание 100г": "https://chizhik.club/catalog/kazan-iamasheva-100-42049--42049/",
    "Казань, Победы пр-кт, Дом 50А": "https://chizhik.club/catalog/kazan-pobedy-50a-42192--42192/",
    "Казань, Победы пр-кт, Дом 116, Корпус 2": "https://chizhik.club/catalog/kazan-pobedy-116-32352--32352/",
    "Казань, Победы пр-кт, Дом 90Б": "https://chizhik.club/catalog/kazan-pobedy90b-29315--29315/",
    "Казань, Победы пр-кт, Дом 147": "https://chizhik.club/catalog/kazan-pobedy-147-34089--34089/",
    "Казань, Ямашева пр-кт, Дом 65а": "https://chizhik.club/catalog/kazan-iamasheva-65a-30403--30403/",
    "Казань, Ямашева пр-кт, Дом 76": "https://chizhik.club/catalog/kazan-iamasheva-76-45825--45825/",
    "Казань, Универсиады пр-кт, Дом 16": "https://chizhik.club/catalog/kazan-universiady-16-34016--34016/",
    "Казань, Ибрагимова пр-кт, Дом 59": "https://chizhik.club/catalog/kazan-ibragimova-59-31995--31995/",
    "Казань, Саид-Галеева ул., Дом 6": "https://chizhik.club/catalog/kazan-said-galeeva6-28992--28992/",
    "Куюки д., Олимпийская ул., Здание 1": "https://chizhik.club/catalog/kuiuki-olimpiiskaia-1-35736--35736/",
    "Казань, Центрально-Мариупольская ул., Дом 87": "https://chizhik.club/catalog/kazan-tsentr-mariup-87-42435--42435/",
    "Высокая Гора с., Б.Красная ул., Здание 74Б": "https://chizhik.club/catalog/vysokaia-gora-bkrasnaia-35542--35542/",
    "Высокая Гора с., Б.Красная ул., Здание 166": "https://chizhik.club/catalog/vysokaia-gora-bkrasn168-38843--38843/",
    "Казань, 2-я Старо-Аракчинская ул., Дом 33А, Корпус 2": "https://chizhik.club/catalog/kazan-2iastarakchin-33a-29193--29193/",
    "Высокая Гора с., Б.Красная ул., Здание 33": "https://chizhik.club/catalog/vysokaia-gora-bkrasn-33-42388--42388/",
    "Высокая Гора с., Степная 1-я ул., Здание 1Г": "https://chizhik.club/catalog/vgora-1ia-stepnaia-1g-43198--43198/",
    "Куюки д., 31-й Квартал ул., Здание 1В": "https://chizhik.club/catalog/kuiuki-kvartal-11-38844--38844/",
    "Москва, Красный Казанец ул., Дом 1Б": "https://chizhik.club/catalog/moskva-krasn-kazanets-1b-39280--39280/",
    "Казанцево д., Уфимская ул., Дом 14Б": "https://chizhik.club/catalog/kazantsevo-ufimskaia-1-43732--43732/",
    "Бийск, Максима и Николая Казанцевых ул., Здание 58/1": "https://chizhik.club/catalog/biisk-kazantsevykh-58-40907--40907/",
    "Набережные Челны, Казанский пр-кт, Здание 106": "https://chizhik.club/catalog/nabchelny-kazanskii-106-39300--39300/",
    "Вышний Волочек, Казанский пр-кт, Дом 151а": "https://chizhik.club/catalog/vyshnvolochekkazansk151a-44538--44538/"
}

# ==========================================
# 📦 CATEGORY LIST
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

DEFAULT_SHOP = "Казань, Закиева ул., Здание 1"
SELECTED_SHOP = (
    sys.argv[1] if len(sys.argv) > 1
    else os.getenv("CHIZHIK_SHOP", DEFAULT_SHOP)
)

if SELECTED_SHOP not in SHOPS:
    print(f"❌ Магазин '{SELECTED_SHOP}' не найден в SHOPS.")
    print("Доступные магазины:")
    for k in SHOPS:
        print(f"  - {k}")
    sys.exit(1)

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


# ==========================================
# 🔗 URL FROM THE API — direct field OR slug
# ==========================================
def build_product_url(data):
    # 1. Direct URL fields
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

    # 2. Slug fields: build /product/{slug}--{plu}/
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


# ==========================================
# 🔞 DISMISS THE AGE CONFIRMATION DIALOG
# ==========================================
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


# ==========================================
# 🔗 COLLECT URLs FROM THE DOM
# ==========================================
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


# ==========================================
# 🖱️ CLICK EVERY SHOW MORE BUTTON, INCLUDING THOSE AFTER THE FIRST
# ==========================================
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
    """Кликает ВСЕ видимые кнопки «Показать ещё». Возвращает число кликов."""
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


# ==========================================
# 🌀 SCROLL, COLLECT URLs, AND CLICK EVERY SHOW MORE BUTTON
# ==========================================
async def load_and_scrape_products(page, global_url_map, max_rounds=60):
    prev_dom_count = -1
    stable_rounds = 0

    for _ in range(max_rounds):
        # 1. Collect URLs from the current DOM
        try:
            dom_urls = await scrape_product_urls_from_dom(page)
        except Exception:
            dom_urls = {}

        new_this_round = 0
        for plu, url in dom_urls.items():
            if plu not in global_url_map:
                global_url_map[plu] = url
                new_this_round += 1

        # 2. Age confirmation dialog
        await try_dismiss_age_gate(page)

        # 3. Number of product cards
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

        # 4. Scroll down
        try:
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await page.wait_for_timeout(1200)
        except Exception:
            pass

        # 5. CLICK EVERY SHOW MORE BUTTON on the page
        clicked = await click_all_load_more(page)
        if clicked:
            try:
                await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                await page.wait_for_timeout(1200)
            except Exception:
                pass

    # Final URL collection
    try:
        for plu, url in (await scrape_product_urls_from_dom(page)).items():
            global_url_map.setdefault(plu, url)
    except Exception:
        pass


# ==========================================
# 🔍 FALLBACK: fetch /product/{plu}/ and capture the redirect
# ==========================================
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
    safe_shop = re.sub(r"[^\w\-]+", "_", SELECTED_SHOP).strip("_")
    output_dir = f"results_chizhik/{safe_shop}"
    os.makedirs(output_dir, exist_ok=True)

    log(f"🏬 Имя папки результатов (магазин): {SELECTED_SHOP}")
    log(f"📂 Папка результатов: {output_dir}")

    all_categories_data = {}
    global_url_map = {}
    sample_dumped = {"done": False}

    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=False)
        page = await browser.new_page()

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
                                    with open(f"{output_dir}/_sample_products_api.json", "w", encoding="utf-8") as f:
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

        # === MANUAL STORE SELECTION ===
        log("\n🏪 Открываю сайт. У вас есть 20 секунд, чтобы выбрать магазин в браузере.")
        await page.goto("https://chizhik.club/", wait_until="domcontentloaded")
        for remaining in range(60, 0, -1):
            log(f"   ⏳ Осталось: {remaining:>2} сек")
            await page.wait_for_timeout(1000)
        log("✅ Время вышло. Продолжаю парсинг.")
        await try_dismiss_age_gate(page)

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

        await browser.close()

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
        with open(f"{output_dir}/{safe_filename}.json", "w", encoding="utf-8") as f:
            json.dump(products, f, ensure_ascii=False, indent=2)
        with open(f"{output_dir}/{safe_filename}.csv", "w", encoding="utf-8-sig", newline="") as f:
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

    with open(f"{output_dir}/ALL_CATEGORIES.json", "w", encoding="utf-8") as f:
        json.dump(cleaned_data, f, ensure_ascii=False, indent=2)
    with open(f"{output_dir}/ALL_CATEGORIES.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(all_products_flat)

    # Separate file for products without a link
    without_list = [x for x in all_products_flat if not x.get("product_url")]
    with open(f"{output_dir}/_missing_urls.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(without_list)

    total = len(all_products_flat)
    with_url = total - len(without_list)

    log(f"\n🎉 Готово! Всего товаров: {total}")
    log(f"🔗 Со ссылкой: {with_url}")
    log(f"⚠️ Без ссылки: {len(without_list)}")
    log(f"📝 Список без ссылки → {output_dir}/_missing_urls.csv")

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

    summary_path = f"{output_dir}/_run_summary.txt"
    with open(summary_path, "w", encoding="utf-8") as f:
        f.write("Отчет о выполнении парсера Чижик\n")
        f.write(f"Магазин: {SELECTED_SHOP}\n")
        f.write(f"Дата: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Всего: {total} | Со ссылкой: {with_url} | Без ссылки: {len(without_list)}\n")
        f.write(f"Размер глобальной карты: {len(global_url_map)}\n")
        f.write("=" * 50 + "\n")
        for msg in log_messages:
            f.write(msg + "\n")


if __name__ == "__main__":
    asyncio.run(main())