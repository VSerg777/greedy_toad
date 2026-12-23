"""Export displayed Magnit category cards for one shop using Chrome."""
import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urlsplit, urlunsplit, urljoin

from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.support.ui import WebDriverWait

DEFAULT_CATALOG_URL = "https://magnit.ru/categories?shopCode=167443&shopType=1"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
STATE_PATH = PROJECT_ROOT / "service_scripts" / "magnit_state.json"


ROOT = "https://magnit.ru/categories"
EXCLUDED_CATEGORIES = {"вино", "алкоголь", "водка", "крепкий алкоголь"}
PRICE = re.compile(r"(?<!\d)(\d{1,3}(?:\s\d{3})+|\d+)([.,]\d{1,2})?\s*₽")
SIZE = re.compile(r"(?:\d+\s*[xх×*]\s*)?\d+(?:[.,]\d+)?\s*(?:мл|кг|мг|гр|г|л)\b(?:\s*[xх×*]\s*\d+)?", re.I)
OUT = re.compile(r"нет в наличии|нет в продаже|закончился|закончились|раскупили|товар недоступен", re.I)
IN = re.compile(r"в корзину|в наличии", re.I)
FIELDS = ("category", "name", "price_rub", "weight_or_volume", "stock_status")
CATEGORY_ID = re.compile(r"/catalog/(\d+)(?:-[^/]*)?/?$")
SHOP_CODE_RE = re.compile(r"^[0-9]+$")
SHOP_TYPE_RE = re.compile(r"^[A-Za-z0-9_-]+$")

COMBINED_RESULTS = PROJECT_ROOT / "product_lists" / "MAGNIT_ALL_PRODUCTS.csv"

# ---------- state helpers ----------

def _normalize(value):
    """Decode URL-encoding and strip quotes that Magnit sometimes wraps around values."""
    return unquote(value or "").strip().strip('"')


def load_state():
    if not STATE_PATH.exists():
        return None
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def apply_cookies(driver, cookies):
    """Delete current cookies and install the saved ones. Best-effort."""
    driver.delete_all_cookies()
    for c in cookies:
        try:
            driver.add_cookie(c)
        except Exception:
            try:
                driver.add_cookie({
                    "name": c["name"],
                    "value": c["value"],
                    "domain": c.get("domain"),
                    "path": c.get("path", "/"),
                })
            except Exception:
                pass


# ---------- parsing helpers ----------

def clean(text):
    return " ".join(text.split())


def excluded_category(category):
    for name in category:
        normalized = clean(name).casefold()
        if normalized in EXCLUDED_CATEGORIES or "пиво" in normalized:
            return True
    return False


def label(tag):
    return clean(tag.get_text(" ", strip=True))


def links(soup, base):
    for tag in soup.select("a[href]"):
        url = urlsplit(urljoin(base, tag["href"]))
        if url.scheme == "https" and url.netloc == "magnit.ru":
            yield tag, url._replace(fragment="").geturl()


def categories(soup):
    entries = []
    for tag, url in links(soup, ROOT):
        path = urlsplit(url).path.rstrip("/")
        name = label(tag)
        if re.fullmatch(r"/catalog/\d+[^/]*", path) and name:
            entries.append((path, name))
    all_labels = {"все", "всё"}
    parents = {path for path, name in entries if name.casefold() in all_labels}
    paths = {}
    parent = None
    for path, name in entries:
        if name.casefold() in all_labels:
            parent = paths.get(path, (None,))[-1]
        elif path in parents:
            paths[path] = (name,)
            parent = name
        elif parent:
            paths[path] = (parent, name)
        else:
            paths[path] = (name,)
    return paths


def fields(text, name):
    price = PRICE.search(text)
    amount = clean(price.group(0)[:-1]).replace(" ", "").replace(",", ".") if price else ""
    sizes = SIZE.findall(name)
    stock = "out_of_stock" if OUT.search(text) else "in_stock" if IN.search(text) else "unknown"
    return dict(name=name, price_rub=amount, weight_or_volume=sizes[-1] if sizes else "", stock_status=stock)


UNIT_PRICE_BASIS = re.compile(r"₽\s*(?:[·•/]|за)\s*" + SIZE.pattern, re.I)


def listing_fields(text, name):
    row = fields(text, name)
    if not row["weight_or_volume"]:
        sizes = SIZE.findall(UNIT_PRICE_BASIS.sub("", text))
        row["weight_or_volume"] = sizes[-1] if sizes else ""
    return row


def catalog_shop(url):
    parts = urlsplit(url)
    if (parts.scheme, parts.netloc, parts.path.rstrip("/")) != ("https", "magnit.ru", "/categories"):
        raise ValueError("Expected an https://magnit.ru/categories catalog URL")
    query = parse_qs(parts.query, keep_blank_values=True)
    code_vals = query.get("shopCode", [])
    type_vals = query.get("shopType", [])
    if len(code_vals) != 1 or not SHOP_CODE_RE.match(code_vals[0]):
        raise ValueError("Catalog URL must include one numeric shopCode")
    if len(type_vals) != 1 or not SHOP_TYPE_RE.match(type_vals[0]):
        raise ValueError("Catalog URL must include one shopType (digits or a word like 'express')")
    return code_vals[0], type_vals[0]


def shop_url(url, code, shop_type):
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query.update(shopCode=code, shopType=shop_type)
    return urlunsplit(parts._replace(query=urlencode(query), fragment=""))


DOM = r"""
const visible = el => el && el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden';
const root = document.querySelector('main') || document.body;
const links = [...root.querySelectorAll('a[href]')].filter(visible);
const text = el => (el.innerText || '').trim();
if (arguments[0] === 'index') {
    return links.filter(a => /^\/catalog\/\d/.test(a.pathname))
        .map(a => [a.href, text(a)]);
}
const heading = [...root.querySelectorAll('h1')].find(visible);
if (!heading && arguments[0] !== 'probe') return null;
const after = (a,b) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
const supplemental = /рекомендуем|рекомендации|вам понравится|похожие товары|вы смотрели|с этим покупают|популярные товары/i;
const end = [...root.querySelectorAll('h2,h3,[role=heading]')].find(el =>
    visible(el) && after(heading,el) && supplemental.test(text(el)));
const inListing = el => (!heading || after(heading,el)) && (!end || after(el,end)) &&
    !el.closest('aside,header,footer,[class*="recommend" i],[data-testid*="recommend" i]');
const next = links.filter(inListing).map(a => a.href);
const more = [...root.querySelectorAll('button,a,[role=button]')].find(el =>
    visible(el) && inListing(el) && !el.disabled && el.getAttribute('aria-disabled') !== 'true' &&
    /^показать\s+ещ[её](?:\s+\d+.*)?$/i.test(text(el)));
const empty = /товаров пока нет|товары не найдены|ничего не найдено|нет товаров|товары отсутствуют/i.test(text(root));
const pager = [...root.querySelectorAll('[class*="pagin" i] button,[class*="pagin" i] a,[class*="pagin" i] li,[aria-label*="пагинац" i] button')]
    .filter(el => visible(el) && inListing(el) && /^\d+$/.test(text(el)))
    .map(el => [Number(text(el)), el]);
if (arguments[0] === 'info' || arguments[0] === 'probe') {
    const hasProducts = links.some(el => inListing(el) && /^\/product\/\d/.test(el.pathname));
    if (arguments[0] === 'info' && !empty && !hasProducts) return null;
    return {heading:heading ? text(heading) : '', hasProducts, next, pager, more:!!more};
}
const products = new Map();
for (const a of links.filter(inListing)) {
    const match = a.pathname.match(/^\/product\/(\d+)(?:-[^/]*)?\/?$/);
    if (!match || a.origin !== location.origin) continue;
    const id = match[1];
    if (!products.has(id)) products.set(id, {id, body:'', names:[], url:a.href});
    const card = products.get(id);
    card.body += '\n' + text(a);
    for (const img of a.querySelectorAll('img[alt]')) card.names.push(img.alt);
    const titles = a.querySelectorAll('[itemprop=name],h2,h3,[class*="title" i],[class*="name" i]');
    for (const el of titles) {
        if (visible(el) && !el.closest('button,[role=button]')) card.names.push(text(el));
    }
}
const cards = [...products.values()].filter(card => card.body.trim());
return {cards, next, pager, more:more || null, empty};

"""


CARD_LABEL = re.compile(
    r"быстрый просмотр|в корзину|нет в наличии|^в наличии$|отзыв(?:ы|ов|а)?\b|"
    r"магнит пэй|с премиум|^только у нас$|^финальная цена$|^разный дизайн$",
    re.I,
)


def is_title(value):
    return (re.search(r"[а-яёa-z]", value, re.I) and not CARD_LABEL.search(value)
            and "₽" not in value and "\n" not in value and not SIZE.fullmatch(value))


def extract_card(card):
    body = card["body"]
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    titles = [value.strip() for value in card["names"] if is_title(value.strip())]
    name = next((title for title in titles if title in lines), "")
    if not name:
        name = next(iter(titles), "")
    if not name:
        prices = list(PRICE.finditer(body))
        description = body[prices[-1].end():] if prices else body
        name = next((line.strip() for line in description.splitlines() if is_title(line.strip())), "")
    if not name:
        raise ValueError(f"Cannot identify the displayed product name at {card['url']}")
    row = listing_fields(body, name)
    row["product_url"] = card["url"]
    return row


def snapshot(driver, previous=None):
    last = None
    since = 0

    def ready(browser):
        nonlocal last, since
        data = browser.execute_script(DOM, "listing")
        if not data or not (data["cards"] or data["empty"]):
            return False
        state = tuple((c["id"], c["body"]) for c in data["cards"])
        if previous is not None and frozenset(c["id"] for c in data["cards"]) == previous:
            return False
        if state != last:
            last, since = state, time.monotonic()
            return False
        if time.monotonic() - since < 1:
            return False
        return data

    return wait_for_listing(driver, ready)


def wait_for_listing(driver, ready):
    try:
        return WebDriverWait(driver, 30).until(ready)
    except TimeoutException:
        probe = driver.execute_script(DOM, "probe")
        if not (probe["hasProducts"] or probe["pager"] or probe["more"] or page_links(probe, driver.current_url)):
            return None
        raise


def listing_key(url):
    parts = urlsplit(url)
    path = parts.path.rstrip("/")
    match = CATEGORY_ID.fullmatch(path)
    return (parts.netloc, match[1] if match else path)


def page_links(data, url):
    pages = {}
    for link in data["next"]:
        page = parse_qs(urlsplit(link).query).get("page", [""])[0]
        if listing_key(link) == listing_key(url) and page.isdecimal():
            pages[int(page)] = link
    return pages


def batches(driver, selected_url, shop, report=print):
    processed = 0
    path = urlsplit(selected_url).path.rstrip("/")
    if path == "/categories":
        entries = WebDriverWait(driver, 30).until(lambda d: d.execute_script(DOM, "index"))
        index = BeautifulSoup("", "html.parser")
        for url, name in entries:
            a = index.new_tag("a", href=url)
            a.string = name
            index.append(a)
        catalog = categories(index)
        if not catalog:
            raise ValueError("No displayed categories found")
    elif path == "/catalog" or CATEGORY_ID.fullmatch(path):
        catalog = {path: ()}
    else:
        raise ValueError(f"Open a Magnit catalog or category during the selection pause: {selected_url}")
    for path, category in catalog.items():
        if excluded_category(category):
            continue
        category_rows = []
        target = urljoin(selected_url, path) if category else selected_url
        number = int(parse_qs(urlsplit(target).query).get("page", ["1"])[0])
        operation = "opening the category"
        try:
            if category:
                if shop:
                    target = shop_url(target, *shop)
                driver.get(target)
            start = driver.current_url
            target = start
            operation = "reading category pagination"
            info = wait_for_listing(driver, lambda d: d.execute_script(DOM, "info"))
            if info is None or not (info["hasProducts"] or info["pager"] or info["more"] or page_links(info, start)):
                report(f"Skipping {' / '.join(category) or path} — no products or pagination at {start}")
                continue
            category = category or (info["heading"],)
            if excluded_category(category):
                continue
            number = int(parse_qs(urlsplit(start).query).get("page", ["1"])[0])
            numbers = {*page_links(info, start), *(n for n, _ in info["pager"]), number}
            highest = max(numbers)
            count = "unknown" if highest == number and info["more"] else str(highest)
            report(f"{' / '.join(category)} — pages shown: {count}; starting page: {number}\n{start}")
            operation = "waiting for product cards"
            data = snapshot(driver)
            retained_ids = frozenset()
            while True:
                if data is None or not (data["cards"] or data["pager"] or data["more"] or page_links(data, driver.current_url)):
                    report(f"Skipping remainder of {' / '.join(category)} — no products or pagination at {driver.current_url}")
                    break
                if listing_key(driver.current_url) != listing_key(start):
                    raise ValueError(f"Unexpected catalog at {driver.current_url}")
                if shop and parse_qs(urlsplit(driver.current_url).query).get("shopCode", [shop[0]]) != [shop[0]]:
                    raise ValueError(f"Shop changed at {driver.current_url}")
                before = len(category_rows)
                for card in data["cards"]:
                    codes = parse_qs(urlsplit(card["url"]).query).get("shopCode")
                    if shop and codes and codes != [shop[0]]:
                        raise ValueError(f"Product link points to a different shop: {card['url']}")
                    if card["id"] in retained_ids:
                        continue
                    category_rows.append(dict(extract_card(card), product_id=card["id"],
                                              category=" > ".join(category)))
                page_count = len(category_rows) - before
                if number > 1 and not page_count:
                    raise ValueError(f"Pagination added no products at {driver.current_url}")
                pages = page_links(data, driver.current_url)
                buttons = dict(data["pager"])
                highest = max(highest, *pages, *buttons, number)
                previous = frozenset(c["id"] for c in data["cards"])
                processed += page_count
                page_total = "?" if highest == number and data["more"] else str(highest)
                report(f"{' / '.join(category)} — page {number}/{page_total} | "
                       f"Found items on page: {page_count} | "
                       f"Total items in category: {len(category_rows)} | Total items processed: {processed}")
                retained_ids = frozenset()
                next_page = number + 1
                if next_page in pages:
                    number = next_page
                    operation = "opening the page link"
                    target = pages[number]
                    if shop:
                        target = shop_url(target, *shop)
                    driver.get(target)
                elif next_page in buttons:
                    number = next_page
                    operation = "clicking the page button"
                    buttons[number].click()
                elif data["more"]:
                    number = next_page
                    operation = "loading more products"
                    driver.execute_script("arguments[0].scrollIntoView({block:'center'})", data["more"])
                    data["more"].click()
                    retained_ids = previous
                elif highest > number:
                    raise ValueError(f"Missing link to page {number + 1} at {driver.current_url}")
                else:
                    break
                target = driver.current_url
                operation = "waiting for product cards"
                data = snapshot(driver, previous)
        except TimeoutException:
            report(f"TimeoutException — skipping remainder of {' / '.join(category) or path}, "
                   f"page {number}, while {operation}. URL: {target}. "
                   f"Keeping {len(category_rows)} rows.")
            if category_rows:
                yield path, category, category_rows
            continue
        if category_rows:
            report(f"Finished {category[-1]} with {len(category_rows)} products.")
            yield path, category, category_rows


def write_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False, mode="w",
                            newline="", encoding="utf-8-sig") as stream:
        temp = Path(stream.name)
        try:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
            stream.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def export_categories(batches, directory, extra_output=None, *, columns=FIELDS):
    directory.mkdir(parents=True, exist_ok=True)
    files = []
    used_names = {"all_products"}
    for path, category, rows in batches:
        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", category[-1]).strip(" .") or "Категория"
        name = stem
        if name.casefold() in used_names:
            category_id = CATEGORY_ID.fullmatch(path)[1]
            name = f"{stem} ({category_id})"
            while name.casefold() in used_names:
                name += "_"
        used_names.add(name.casefold())
        file = directory / f"{name}.csv"
        write_csv(file, ("product_id", *columns), rows)
        files.append((file, category))

    products = {}
    memberships = {}
    for file, category in files:
        with file.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                key = row.pop("product_id")
                products.setdefault(key, row)
                memberships.setdefault(key, set()).add(category)
    for key, paths in memberships.items():
        parents = {p[0] for p in paths if len(p) > 1}
        products[key]["category"] = " | ".join(
            " > ".join(p) for p in sorted(paths) if len(p) > 1 or p[0] not in parents
        )

    combined = directory / "Magnit_ALL_PRODUCTS.csv"
    write_csv(combined, columns, products.values())
    write_csv(COMBINED_RESULTS, columns,products.values())
    
    if extra_output and extra_output.resolve() != combined.resolve():
        if any(extra_output.resolve() == file.resolve() for file, _ in files):
            raise ValueError("The additional output path matches a category CSV")
        write_csv(extra_output, columns, products.values())
    print(f"Saved {len(files)} category files and {len(products)} unique products to {combined}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--catalog-url", default=DEFAULT_CATALOG_URL,
                        help=f"Store catalog URL (default: {DEFAULT_CATALOG_URL})")
    source.add_argument("--shop-code", help="Use a different shop code with shopType=1")
    parser.add_argument("--select-shop", action="store_true",
                        help="Pause to let the user pick a shop in the browser "
                             "(ignored when --shop-code is given)")
    args = parser.parse_args()

    state = load_state()
    shop = None

    if args.shop_code is not None:
        catalog_url = shop_url(DEFAULT_CATALOG_URL, args.shop_code, "1")
        shop = (args.shop_code, "1")
        try:
            catalog_shop(catalog_url)
        except ValueError as exc:
            parser.error(str(exc))
    elif state and not args.select_shop:
        code = _normalize(state.get("shopCode", ""))
        shop_type = _normalize(state.get("shopType", ""))
        if SHOP_CODE_RE.match(code) and SHOP_TYPE_RE.match(shop_type):
            catalog_url = shop_url(DEFAULT_CATALOG_URL, code, shop_type)
            shop = (code, shop_type)
            print(f"♻️  Используем сохранённый магазин: shopCode={code}, shopType={shop_type}")
        else:
            catalog_url = args.catalog_url
            state = None
        try:
            catalog_shop(catalog_url)
        except ValueError as exc:
            parser.error(str(exc))
    else:
        catalog_url = args.catalog_url
        try:
            catalog_shop(catalog_url)
        except ValueError as exc:
            parser.error(str(exc))

    options = webdriver.ChromeOptions()
    options.add_argument("--window-size=1440,1000")
    with webdriver.Chrome(options=options) as driver:
        driver.set_page_load_timeout(50)

        # If we have saved cookies, open magnit.ru first so Selenium can
        # accept them, then go to the catalog.
        if state and state.get("cookies"):
            driver.get("https://magnit.ru/")
            apply_cookies(driver, state["cookies"])

        driver.get(catalog_url)

        if shop is None:
            print("You have 45 seconds to select the shop and open the catalog in this Chrome tab.",
                  flush=True)
            time.sleep(45)

        selected = driver.current_url
        parts = urlsplit(selected)
        if parts.scheme != "https" or parts.netloc != "magnit.ru":
            raise ValueError(f"Expected a Magnit page, got {selected}")
        query = parse_qs(parts.query)
        detected_code = _normalize(query.get("shopCode", [""])[0])
        detected_type = _normalize(query.get("shopType", [""])[0])

        if not (SHOP_CODE_RE.match(detected_code) and SHOP_TYPE_RE.match(detected_type)):
            detected_code = _normalize((driver.get_cookie("shopCode") or {}).get("value", ""))
            detected_type = _normalize((driver.get_cookie("shopType") or {}).get("value", ""))

        detected_shop = (
            (detected_code, detected_type)
            if SHOP_CODE_RE.match(detected_code) and SHOP_TYPE_RE.match(detected_type)
            else None
        )

        if shop is None:
            shop = detected_shop
        elif detected_shop and detected_shop != shop:
            print(f"⚠️  Shop changed during navigation: expected {shop}, detected {detected_shop}")
            shop = detected_shop

        folder = shop[0] if shop and re.fullmatch("[0-9]+", shop[0]) else datetime.now().strftime("manual_%Y%m%d_%H%M%S")
        destination = Path(__file__).resolve().parent / "magnit_shop_results" / folder
        destination.mkdir(parents=True, exist_ok=True)
        started = datetime.now()
        log_path = destination / f"_parsing_magnit_{started:%d-%m-%Y}.txt"
        with log_path.open("a", encoding="utf-8", buffering=1) as log:
            def report(message):
                print(message, flush=True)
                print(message, file=log, flush=True)

            report(f"Started {started:%Y-%m-%d %H:%M:%S}\nSelected page: {selected}\nLog: {log_path}")
            try:
                export_categories(batches(driver, selected, shop, report), destination, columns=(*FIELDS, "product_url"))
            except (ValueError, OSError, WebDriverException, KeyboardInterrupt) as exc:
                report(f"Stopped: {type(exc).__name__} {exc}")
                raise
            report(f"Completed {datetime.now():%Y-%m-%d %H:%M:%S}. Saved {destination / 'Magnit_ALL_PRODUCTS.csv'}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, TimeoutException, WebDriverException) as exc:
        sys.exit(f"Shop export failed: {exc}")