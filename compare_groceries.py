"""Generate an offline grocery price dashboard. Run: python3 compare_groceries.py"""
import argparse
import base64
import csv
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from statistics import mean, median


@dataclass(frozen=True)
class Staple:
    name: str
    group: str
    unit: str
    target_quantity: float
    pattern: str
    exclude: str = ''


# Illustrative quantities are editable here. A product can enter only one line.
STAPLES = [
    Staple('Нарезной батон', 'Хлеб', 'kg', .4, r'^батон\b', r'отруб|горчич|изюм|сдоб'),
    Staple('Бородинский хлеб', 'Хлеб', 'kg', .5, r'^хлеб\b.*бородинск'),
    Staple('Пшеничный тостовый хлеб', 'Хлеб', 'kg', .5, r'^хлеб\b.*тостов', r'ржан|зерн|изюм|отруб'),
    Staple('Зерновой хлеб', 'Хлеб', 'kg', .5, r'^хлеб\b.*(?:зернов|мультизлак|\d+\s*злак)'),
    Staple('Молоко 2,5%', 'Молочные продукты и яйца', 'L', 2, r'^молоко .*2[.,]5\s*%', r'безлакт|сгущ|детск|топлен'),
    Staple('Сливочное масло 82,5%', 'Молочные продукты и яйца', 'kg', .18, r'^масло .*сливоч.*82[.,]5\s*%', r'шокол|спред|растительн'),
    Staple('Куриные яйца С1', 'Молочные продукты и яйца', 'egg', 10, r'^(?=.*\b[сc]\s*-?\s*1\b)(?:яйц[оа]\b.*\bкурин|курин\w*\s+яйц[оа]\b)'),
    Staple('Подсолнечное масло', 'Бакалея', 'L', 1, r'^масло .*подсолнеч', r'нерафинир|добав|экстракт|аромат|оливков'),
    Staple('Гречка', 'Бакалея', 'kg', .5, r'^(гречка\b|крупа гречневая)', r'хлопья|зелен|продел|с гриб|с овощ'),
    Staple('Длиннозёрный рис', 'Бакалея', 'kg', .5, r'^рис .*длиннозер', r'басмати|жасмин|бурый|смесь'),
    Staple('Пшеничная мука', 'Бакалея', 'kg', 1, r'^мука .*(пшенич|щедрый год высшего сорта)', r'цельнозер|блин|олад'),
    Staple('Сахар-песок', 'Бакалея', 'kg', .5, r'^сахар[- ].*песок', r'тростник|коричнев'),
    Staple('Курица (филе)', 'Мясо', 'kg', 1,
           r'^(?:(?:филе (?:цыпленка|куриное)|филе грудки\b.*курин)|мясо цыплят\b.*филе грудки)',
           r'су[ -]вид|запеч|копчен|маринад|в собственном соку|в соусе|жарен|слайс|медальон'),
    Staple('Говядина (фарш)', 'Мясо', 'kg', 1, r'^фарш\b.*\b(?:говяж|говядин)',
           r'свин|курин|индей|баран|заморож|растительн'),
    Staple('Свинина (охлаждённые отрубы)', 'Мясо', 'kg', 1,
           r'^(?:лопатка|окорок|карбонад|шейка|вырезка)\b.*\bсвин.*охлажден',
           r'маринад|в соусе|копчен|запеч|на кости'),
    Staple('Картофель', 'Овощи', 'kg', 2, r'^картофель\b', r'\bбатат|\bкартофель\s+сладкий\b'),
    Staple('Репчатый лук', 'Овощи', 'kg', .5, r'^лук репчатый\b'),
    Staple('Морковь', 'Овощи', 'kg', .5, r'^морковь\b'),
    Staple('Белокочанная капуста', 'Овощи', 'kg', 1, r'^капуста белокочанная\b'),
    Staple('Свёкла', 'Овощи', 'kg', .5, r'^свекла\b'),
    Staple('Огурцы', 'Овощи', 'kg', 1, r'^огурцы\b'),
    Staple('Помидоры черри', 'Овощи', 'kg', .5, r'^(?:томаты?|помидоры?)\b.*\b(?:черри|cherry)\b'),
    Staple('Помидоры', 'Овощи', 'kg', .5, r'^(?:томаты?|помидоры?)\b', r'\b(?:черри|cherry)\b'),
]
BASKETS = {
    'Default': [staple.name for staple in STAPLES],
    'Борщевой набор': ['Картофель', 'Белокочанная капуста', 'Репчатый лук', 'Морковь', 'Чеснок'],
}
GARLIC = Staple('Чеснок', 'Овощи', 'kg', 1, r'^чеснок\b', r'сушен|терты|измельчен|копчен|молот')
SHOPS = {
    'Chizhik': ('plu', 'price', 'weight', 'parent_category', 'in_stock', 'True'),
    'Magnit': ('product_url', 'price_rub', 'weight_or_volume', 'category', 'stock_status', 'in_stock'),
    '5Ka': ('plu', 'price', 'weight', 'parent_category', 'in_stock', 'True'),
}
FILES = {shop: f'{shop}_ALL_PRODUCTS.csv' for shop in SHOPS}
FILES['5Ka'] = '5ka_ALL_PRODUCTS.csv'
PREPARED = r'варен|отвар|пастериз|солен|квашен|соус|корейск|маринов|заморож|фри\b|специ|вялен|очищенн|в (?:томатном |собственном )?со(?:ку|ке)|консервир'
MEASURE = r'(\d+(?:[.,]\d+)?)\s*(кг|мл|шт|г|л)\b'
FACTORS = {'кг': ('kg', 1), 'г': ('kg', .001), 'мл': ('L', .001),
           'л': ('L', 1), 'шт': ('egg', 1)}


QUOTED_SIZE = re.compile(r'цена\s+за\s+(' + MEASURE + r')', re.IGNORECASE)


def price_and_basis(price, size):
    """Return the numeric price, display size and any explicit pricing denominator."""
    raw_price = price.strip()
    quote = QUOTED_SIZE.search(raw_price)
    if quote:
        raw_price = (raw_price[:quote.start()] + raw_price[quote.end():]).strip(' ():;,')
    else:
        quote = QUOTED_SIZE.fullmatch(size.strip())
    if quote:
        size = ' '.join(quote[1].split())
    try:
        rub = float(re.sub(r'\s*(?:₽|руб\.?)$', '', raw_price, flags=re.I).replace(',', '.'))
    except ValueError:
        rub = 0
    return rub, size, quote is not None


def amount(match):
    number, label = match.groups()[-2:]
    unit, factor = FACTORS[label]
    return unit, float(number.replace(',', '.')) * factor


def pack_size(name, field, unit, quoted=False):
    """Treat explicit multipacks and egg counts separately from shipping weight."""
    if quoted:
        kind, size = amount(re.fullmatch(MEASURE, field.lower()))
        return (size, 'по указанной мере цены') if kind == unit else (0, 'несовместимые единицы')
    multi = re.search(r'(\d+)\s*(?:пак\w*\.?\s*)?[*хx×]\s*' + MEASURE, name)
    if multi:
        kind, size = amount(multi)
        return (size * int(multi[1]), 'суммарная фасовка из названия') if kind == unit else (0, 'несовместимые единицы')
    title = re.search(MEASURE, name)
    if title and title[2] == 'шт' and unit != 'egg':
        title = next((m for m in re.finditer(MEASURE, name) if amount(m)[0] == unit), title)
    if unit == 'egg':
        count = re.search(r'(\d+)\s*шт\b', name)
        listed_count = re.fullmatch(r'\s*(\d+)\s*шт\.?\s*', field, re.I)
        if count and listed_count and int(count[1]) != int(listed_count[1]):
            return 0, 'расхождение в количестве яиц'
        if count:
            return int(count[1]), 'количество из названия'
        if listed_count:
            return int(listed_count[1]), 'количество из поля фасовки'
        return 0, 'не указано количество яиц'
    listed = re.search(MEASURE, field.lower())
    if title and listed and amount(title) != amount(listed):
        u, a = amount(title)
        v, b = amount(listed)
        if u != v or not math.isclose(a, b):
            return 0, 'расхождение в фасовке'
    for match, source in [(listed, 'из поля фасовки'), (title, 'из названия')]:
        if match and amount(match)[0] == unit:
            return amount(match)[1], source
    return 0, 'неизвестная или несовместимая фасовка'


def classify(name, category):
    for staple in (*STAPLES, GARLIC):
        if not re.search(staple.pattern, name) or (staple.exclude and re.search(staple.exclude, name)):
            continue
        if staple.group == 'Овощи':
            if name.strip() != 'чеснок' and not ('Vegetables and fruits' in category or 'Овощи, грибы, зелень' in category or 'Овощи, фрукты, орехи' in category):
                continue
            if re.search(PREPARED, name):
                continue
        return staple


def catalog_name_key(name):
    name = name.lower().replace('ё', 'е')
    name = re.sub(r'(\d+)\s*(?:пак\w*\.?\s*)?[*хx×]\s*(?=\d)', '', name)
    name = re.sub(MEASURE, ' ', name)
    name = re.sub(r'\b(?:бзмж|пэт|ж/б|ст/б|т/п)\b', ' ', name)
    words = re.findall(r'[^\W_]+(?:[.,]\d+)?%?', name)
    return ' '.join(sorted(word.replace(',', '.') for word in words))


# Reviewed title equivalents across these two catalogs. Keep both original titles
# inspectable; the lookup ignores sale quantities so a pack change can still match.
REVIEWED_TITLE_PAIRS = (
    ('Хлеб БКК Вильят зерновой нарезка, 300г',
     'Хлеб Вильят зерновой бездрожжевой БКК 300г'),
    ('Конфеты Бабаевский белочка 200г',
     'Конфеты Бабаевский Бабаевская белочка 200г'),
    ('Чипсы Русская Картошка Сметана и укроп картофельные 80г',
     'Чипсы Русская картошка Сметана и укроп 80г'),
    ('Корм влажный Perfect Fit Курица в соусе для стерилизованных кошек, 75г',
     'Влажный корм для стерилизованных кошек с курицей в соусе Perfect Fit 75г'),
    ('Влажный корм Pedigree для взрослых собак всех пород с говядиной в соусе 85г',
     'Влажный корм для собак всех пород с говядиной в соусе Pedigree 85г'),
    ('Напиток пивной Балтика №0 Пшеничное нефильтрованный 0.5% 0.45л',
     'Пивной напиток пшеничный нефильтрованный безалкогольный Балтика №0 0.5% 450мл'),
    ('Сдоба Хлебная Страна Австрийская с творожной начинкой 180г',
     'Сдоба Австрийская с творогом Хлебная страна 180г'),
    ('Чистящий гель Доместос для унитаза Свежесть атлантики Защита от бактерий и вирусов 750мл',
     'Чистящий гель защита от бактерий и вирусов Доместос Свежесть Атлантики 750мл'),
    ('Заправка Maggi для борща свекольно-томатная 250г',
     'Заправка для борща свекольно-томатная пастеризованная Maggi 250г'),
    ('Напиток кофейный MacCoffee Original 3в1 растворимый 10x20г',
     'Напиток кофейный MacCoffee Original 3в1 10пак*20г'),
    ('Вода Псыж минеральная лечебно-столовая газированная 1,5л',
     'Вода Псыж минеральная лечебно-столовая природная газированная 1л'),
    ('Сухой полнорационный корм Perfect Fit для стерилизованных кошек с говядиной, 650г',
     'Сухой корм для стерилизованных кошек с говядиной Perfect Fit 650г'),
    ('Приправа Sicilia сок лимона натуральная, 115мл',
     'Сок лимона Sicilia Приправа 115мл'),
    ('Лапша Биг Ланч Соте с курицей и пряными травами 90г',
     'Лапша быстрого приготовления Биг ланч Соте с курицей и пряными травами 90г'),
    ('Перец красный Индана молотый 15г',
     'Приправа Индана Перец красный молотый 15г'),
    ('Напиток Pulpy Апельсин сокосодержащий 450мл',
     'Напиток сокосодержащий Добрый Pulpy Апельсин 450мл'),
    ('Лакомство Dreamies с курицей для взрослых кошек 60г',
     'Лакомство для кошек с курицей Dreamies 30г'),
    ('Спрей Likato Professional для идеальных волос 17в1 250мл',
     'Спрей для волос Likato Professional 17в1 250мл'),
    ('Напиток Coca-Cola газированный 1л',
     'Напиток Coca-Cola 2л'),
    ('Шампунь и бальзам-ополаскиватель Head&Shoulders Основной уход 2в1 500мл',
     'Шампунь и бальзам-ополаскиватель против перхоти 2в1 Основной уход Head & Shoulders 360мл'),
    ('Конфеты Сладуница Тирамиссо глазированные 500г',
     'Конфеты Сладуница Тирамиссо'),
    ('Смесь перцев Индана 15г',
     'Приправа Индана Смесь перцев 15г'),
    ('Пирожное Барни медвежонок с шоколадной начинкой 5х30г',
     'Пирожное Шоколад Барни Медвежонок 150г'),
    ('Фруктовые кусочки ФрутоНяня яблоко-персик 53г',
     'Фруктовые кусочки из яблока и персика Фрутоняня 53г'),
    ('Картофель We Fry по-деревенски со специями замороженный предобжаренный 700г',
     'Картофель По-деревенски со специями We Fry 700г'),
    ('Шампунь Глисс Кур Драгоценное питание 400мл',
     'Шампунь для волос Глисс Кур Драгоценное питание женский 400мл'),
    ('Корм сухой Pedigree с говядиной для взрослых собак маленьких пород 500г',
     'Сухой корм для взрослых собак мелких пород с говядиной Pedigree 500г'),
    ('Сахар белый кусковой 1кг',
     'Сахар прессованный белый кусковой 1кг'),
    ('Конфеты Акконд Отломи 360г',
     'Конфеты Отломи вафельно-карамельные Акконд 360г'),
    ('Корм сухой Pedigree с курицей для щенков от 2 месяцев 500г',
     'Сухой корм для щенков с курицей Pedigree 500г'),
    ('Бальзам Глисс Кур Драгоценное питание 360мл',
     'Бальзам кондиционер для волос Глисс Кур Драгоценное питание женский 360мл'),
    ('Чай Greenfield Golden Ceylon чёрный цейлонский листовой 200г',
     'Чай черный Greenfield Golden Ceylon 200г'),
    ('Вода Borjomi минеральная лечебно-столовая газированная 750мл',
     'Вода минеральная газированная Borjomi 750мл'),
    ('Шоколад Бабаевский горький элитный 75% 90г',
     'Шоколад Элитный 75% какао Бабаевский 75г'),
    ('Вода Святой Источник артезианская природная газированная 1л',
     'Вода газированная Святой Источник 1.5л'),
    ('Куркума Индана 15г',
     'Приправа Индана Куркума молотая 15г'),
    ('Напиток Lipton Черный чай со вкусом лимона 950мл',
     'Чай черный холодный Лимон Lipton 1.5л'),
    ('Дезодорант - антиперспирант Рексона прозрачный кристалл спрей 150мл',
     'Антиперспирант Рексона Прозрачный кристалл аэрозоль 150мл'),
    ('Круассаны 7Days мини с кремом Какао 176г',
     'Мини-круассаны с какао-кремом 7 Days 123г'),
    ('Средство чистящее Бреф сила-актив для унитаза лимонная свежесть 2х50г',
     'Туалетный блок Бреф Сила-Актив Лимонная свежесть шарики для унитаза 50г'),
    ('Мука Makfa Пшеничная высший сорт 1кг',
     'Мука Пшеничная Makfa 2кг'),
    ('Напиток Lipton Зеленый чай негазированный 950мл',
     'Чай зеленый холодный Lipton 1.5л'),
)
REVIEWED_NAMES = {catalog_name_key(a): catalog_name_key(b) for a, b in REVIEWED_TITLE_PAIRS}


def catalog_offer(title, field, price, row, url, quoted=False):
    """Match the remaining title words after removing sale quantity and packaging."""
    name = title.lower().replace('ё', 'е')
    count = re.search(r'(\d+)\s*шт\b', name)
    measured = re.search(MEASURE, field.lower()) if quoted else (re.search(MEASURE, name) or re.search(MEASURE, field.lower()))
    if not measured:
        return None
    if (quoted or not count) and amount(measured)[0] == 'egg':
        size, unit, step = amount(measured)[1], 'piece', 1
        if not size:
            return None
    elif count and not quoted:
        size, unit, step = int(count[1]), 'piece', 1
        if not size:
            return None
    else:
        unit = amount(measured)[0]
        if unit not in ('kg', 'L'):
            return None
        size, _ = pack_size(name, field, unit, quoted)
        step = size_step(size) if size else None
        if step is None:
            return None
    key = catalog_name_key(name)
    key = REVIEWED_NAMES.get(key, key)
    if not key:
        return None
    return (key, unit, step), dict(title=title, listed=field, price=price, size=size, row=row, url=url,
                                  cost=price / size * step)


def catalog_overlap(left, right):
    points = []
    for key in sorted(left.keys() & right.keys()):
        name, unit, step = key
        groups = [left[key], right[key]]
        if unit != 'piece':
            groups = prefer_comparable_sizes(groups, step)
        points.append(dict(name=name, unit=unit, step=step, offers=groups))
    return points


def read_shop(folder, shop):
    path = folder / FILES[shop]
    identity, price, weight, category, stock, available = SHOPS[shop]
    seen, products, audit = set(), [], Counter()
    catalog = defaultdict(list)
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if missing := set((identity, price, weight, category, stock, 'name')) - set(reader.fieldnames or []):
            raise ValueError(f'{path.name} lacks columns {sorted(missing)}')
        rows = list(reader)
        categories = defaultdict(set)
        def product_key(row):
            return row[identity] or (row['name'], row[weight], row[price])
        for row in rows:
            if row[stock] == available:
                categories[product_key(row)].add(row[category])
        for row_number, row in enumerate(rows, 2):
            audit['Строк в каталоге'] += 1
            if row[stock] != available:
                audit['Нет в наличии'] += 1
                continue
            key = product_key(row)
            if key in seen:
                audit['Повторные записи товара'] += 1
                continue
            seen.add(key)
            name = row['name'].lower().replace('ё', 'е')
            rub, listed_size, quoted = price_and_basis(row[price], row[weight])
            url = (row.get('product_url') or row.get('url') or '').strip()
            if math.isfinite(rub) and rub > 0:
                offer = catalog_offer(row['name'], listed_size, rub, row_number, url, quoted)
                if offer:
                    match_key, listing = offer
                    catalog[match_key].append(listing)
            staple = classify(name, ' | '.join(sorted(categories[key])))
            if not staple:
                audit['Вне состава корзины'] += 1
                continue
            size, basis = pack_size(name, listed_size, staple.unit, quoted)
            if not size or not math.isfinite(rub) or rub <= 0:
                audit[basis if not size else 'некорректная цена'] += 1
                continue
            products.append(dict(shop=shop, line=staple.name, title=row['name'], row=row_number,
                                 url=url, listed_size=listed_size, price=rub, size=size, rate=rub / size, basis=basis, unit=staple.unit))
            audit['Включено товаров'] += 1
    return products, audit, catalog


SIZE_STEPS = (.1, .2, .5, 1.0)  # kg or L


def size_step(size):
    return next((step for step in SIZE_STEPS if size <= step or math.isclose(size, step)), SIZE_STEPS[-1])


def prefer_comparable_sizes(groups, step):
    """Use a larger pack only where a shop lacks an in-band pack."""
    exact = [[p for p in group if math.isclose(p['size'], step)] for group in groups]
    if all(exact):
        return exact
    return [[p for p in group if p['size'] <= step or math.isclose(p['size'], step)] or group
            for group in groups]


def comparable_packs(staple, offers, active):
    if staple.unit == 'egg' or not active:
        return None, offers
    if staple.group in ('Овощи', 'Мясо'):
        return 1.0, offers
    bands = {shop: {size_step(p['size']) for p in offers if p['shop'] == shop} for shop in active}
    shared = set.intersection(*bands.values()) - {None}
    if not shared:
        return None, []
    step = min(shared, key=lambda x: (abs(x - staple.target_quantity), x))
    in_band = [p for p in offers if size_step(p['size']) == step]
    groups = [[p for p in in_band if p['shop'] == shop] for shop in active]
    return step, [p for group in prefer_comparable_sizes(groups, step) for p in group]


def analyze(folder):
    products, audits, catalogs = [], {}, {}
    for shop in SHOPS:
        rows, audits[shop], catalogs[shop] = read_shop(folder, shop)
        products.extend(rows)
    active = [shop for shop in SHOPS if audits[shop]['Строк в каталоге']]
    lines, matched = [], []
    for staple in (*STAPLES, GARLIC):
        offers = [p for p in products if p['line'] == staple.name]
        step, eligible = comparable_packs(staple, offers, active)
        matched.extend(eligible)
        for shop in SHOPS:
            skipped = sum(p['shop'] == shop for p in offers) - sum(p['shop'] == shop for p in eligible)
            if skipped:
                audits[shop]['Вне выбранного диапазона фасовок'] += skipped
                audits[shop]['Включено товаров'] -= skipped
        stats = {}
        for shop in SHOPS:
            rates = [p['rate'] for p in eligible if p['shop'] == shop]
            if rates:
                stats[shop] = dict(n=len(rates), median=median(rates), low=min(rates), average=mean(rates), high=max(rates))
        lines.append(dict(name=staple.name, group=staple.group, unit=staple.unit, qty=staple.target_quantity if staple.unit == 'egg' else step, step=step, stats=stats))
    pairs = [dict(shops=[a, b], points=catalog_overlap(catalogs[a], catalogs[b]))
             for a, b in combinations(SHOPS, 2)]
    return dict(baskets=BASKETS, lines=lines, products=matched, audits=audits, active=active, files=FILES, pairs=pairs)


HTML = '''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Greedy Toad — сравнение цен на продукты</title><style>
:root{--ink:#172e29;--green:#146453;--rose:#a33e49;--muted:#53665f;--line:#cfd9d0}*{box-sizing:border-box}body{margin:0;background:#f6f7f1;color:var(--ink);font:16px/1.5 system-ui,sans-serif}main{max-width:1180px;margin:auto;padding:35px clamp(15px,4vw,54px) 65px}header{display:flex;justify-content:space-between;border-bottom:1px solid var(--ink);padding-bottom:12px;gap:15px}a{color:inherit}nav a{margin-left:15px}.hero{background:#183e35;color:white;border-radius:16px;padding:clamp(20px,4vw,46px);margin-top:24px}.eyebrow,th{font-size:.77rem;letter-spacing:.07em;text-transform:uppercase}h1,h2{font-family:Georgia,serif;font-weight:500;line-height:1.12}h1{font-size:clamp(2rem,5vw,4rem);margin:.22em 0}h2{font-size:2rem;margin:0 0 8px}p{margin:6px 0 16px}.totals{display:flex;gap:clamp(20px,5vw,85px);border-top:1px solid #76968a;margin-top:24px;padding-top:18px;flex-wrap:wrap}.totals b{font-size:1.55rem;display:block}.toolbar{margin:18px 0;display:flex;gap:12px;align-items:center;flex-wrap:wrap}select{font:inherit;padding:7px 12px;border:1px solid #96aba1;border-radius:6px;background:white;color:var(--ink)}section,details.method{margin-top:36px}.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{text-align:right;border-bottom:1px solid var(--line);padding:10px 8px}th{color:var(--muted)}td:first-child,th:first-child{text-align:left}td:first-child{font-weight:550}td{white-space:nowrap}small{display:block;color:var(--muted);font-size:.8rem}summary{cursor:pointer;font-weight:650}summary:focus-visible,select:focus-visible{outline:3px solid #f49b41}.c{color:var(--green)}.m{color:var(--rose)}.method{background:#e8eee6;padding:18px;border-radius:8px}.method p{max-width:82ch}.ledger td:first-child{white-space:normal;min-width:210px}.ledger td{font-size:.89rem}footer{margin-top:34px;color:var(--muted);font-size:.85rem}@media(max-width:600px){header{display:block}nav a{margin:0 14px 0 0}th,td{padding:9px 5px}}
.price-source summary{display:inline-block;color:var(--green);text-decoration:underline dotted;text-underline-offset:4px;padding:3px}
.price-source[open] .source-list{width:clamp(170px,22vw,260px);margin:6px 0 6px auto;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:white;text-align:left;white-space:normal;overflow-wrap:anywhere}
.source-list article{margin-top:12px}.source-list article+article{border-top:1px solid var(--line);margin-top:16px;padding-top:16px}.source-list .price-role{color:var(--green);font-weight:650}
.panel{background:#fffefa;border:1px solid var(--line);border-radius:16px;padding:clamp(16px,3vw,32px)}
.scenario-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));gap:26px;margin-top:24px}
.scenario h3,.scenario h4{margin:0 0 12px;font-size:1.04rem;font-weight:700}.scenario h4{border-top:2px solid var(--ink);padding-top:12px}
.bar-label{display:flex;justify-content:space-between;font-size:.9rem}.rail{background:#e8ebe4;border-radius:4px;margin:4px 0 12px;height:13px;overflow:hidden}
.fill{display:block;height:100%;background:var(--green)}[data-shop="Chizhik"]{--shop-color:var(--green)}[data-shop="Magnit"]{--shop-color:var(--rose)}[data-shop="5Ka"]{--shop-color:#4764a3}
.hero [data-shop="Chizhik"]{--shop-color:#98e9ca}.hero [data-shop="Magnit"]{--shop-color:#ffb6bc}.hero [data-shop="5Ka"]{--shop-color:#b9ceff}
[data-shop]{color:var(--shop-color)}.fill[data-shop]{background:var(--shop-color)}#availability{margin-top:12px}.gap-track{height:9px;background:#edf0e9;border-radius:4px;overflow:hidden}
.delta-row,.delta-head{display:grid;grid-template-columns:minmax(105px,1.3fr) minmax(100px,3fr) minmax(95px,1fr);align-items:center;gap:12px}
.delta-row{padding:7px 0;border-top:1px solid #e8ebe4;font-size:.88rem}.delta-row strong{text-align:right;font-variant-numeric:tabular-nums}
.delta-head{margin:20px 0 6px;font-size:.76rem;color:var(--muted)}.direction{display:flex;justify-content:space-between;gap:5px}
.diverge{height:20px;position:relative;background:linear-gradient(to right,transparent calc(50% - 1px),#85958b 50%,transparent calc(50% + 1px))}
.diverge i{position:absolute;height:10px;top:5px;border-radius:3px}.leftbar{right:50%;background:var(--green)}.rightbar{left:50%;background:var(--rose)}
.math{padding:14px 18px;border-left:3px solid var(--green);background:#e9efe7;margin:15px 0}.line-cost{font-weight:700;font-variant-numeric:tabular-nums}
@media(max-width:620px){.scenario-grid{grid-template-columns:1fr}.delta-row,.delta-head{gap:5px;grid-template-columns:minmax(80px,1fr) minmax(82px,1.2fr) 83px}.delta-row{font-size:.79rem}.delta-head{font-size:.69rem}}
thead button{background:transparent;border:0;color:inherit;font:inherit;letter-spacing:inherit;text-transform:inherit;text-align:inherit;cursor:pointer;padding:5px 0}
thead button::after{content:" ↕";color:#607569}th[aria-sort="ascending"] button::after{content:" ↑";color:var(--green)}th[aria-sort="descending"] button::after{content:" ↓";color:var(--green)}
thead button:hover{text-decoration:underline}thead button:focus-visible{outline:2px solid var(--green);outline-offset:3px}
.cloud-grid{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(205px,.8fr);gap:24px;align-items:start}.cloud-grid svg{width:100%;height:auto}.cloud-detail{padding:16px;background:#f1f4ed;border-radius:10px}.cloud-detail select{display:block;width:100%;margin:8px 0 16px}.cloud-detail article{margin:12px 0}.cloud-detail small{margin-top:5px}.cloud-grid circle{cursor:pointer;stroke:white;stroke-width:1.6}.cloud-grid circle:focus,.cloud-grid circle.selected{stroke:#172e29;stroke-width:3}.cloud-grid+details{margin-top:16px}@media(max-width:700px){.cloud-grid{grid-template-columns:1fr}}
.product-link,.product-link:visited{color:#1454ad;text-decoration:underline;text-underline-offset:2px}
#listing-popup{position:fixed;z-index:20;width:min(330px,calc(100vw - 24px));max-height:48vh;overflow:auto;overscroll-behavior:contain;border:1px solid var(--line);border-radius:8px;background:white;padding:12px 16px;box-shadow:0 6px 20px #17372b26;font-size:.92rem}
.rank-chip{display:inline-block;padding:2px 8px;border-radius:6px;color:#28352e}
.rank-lowest{background:#dcebdd}.rank-middle{background:#f1e8cd}.rank-highest{background:#efdcd9}.rank-equal{background:#e5e7e4}
.rank-legend{display:flex;align-items:center;flex-wrap:wrap;gap:6px;margin:12px 0;font-size:.82rem}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap;border:0}
.price-gradient-key{display:inline-block;width:90px;height:10px;border-radius:4px;background:linear-gradient(to right,#dcebdd,#f1e8cd,#efdcd9)}
.brand{display:flex;align-items:center;gap:12px}.brand img{object-fit:contain;display:block}.brand h1{font-size:clamp(2rem,4vw,3.8rem);margin:0;letter-spacing:-.04em}header{align-items:center;flex-wrap:wrap}.hero h2{font-size:clamp(1.9rem,4.2vw,3.5rem);margin:.25em 0}nav{display:flex;flex-wrap:wrap;gap:12px}nav a{margin:0}@media(max-width:600px){header nav{margin-top:10px}.brand img{width:96px;height:96px}}
.basket-note{display:block;margin-top:24px}
.saving-line{margin:8px 0 0;font-size:.9rem}
.savings-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:24px}
@media(max-width:850px){.savings-grid{grid-template-columns:1fr}}
#prices table,#products table{table-layout:fixed}
:is(#prices,#products) :is(td,th){white-space:normal;overflow-wrap:anywhere;min-width:0}
#products th:first-child{width:32%}
#prices thead th:nth-child(2){width:8.5rem}
#prices thead th:nth-child(2) button{white-space:nowrap}
:is(#prices,#products) .source-list{max-width:100%}
:is(#prices,#products) summary{max-width:100%}
@media(max-width:720px){
  :is(#prices,#products) :is(table,thead,tbody,tfoot){display:block}
  :is(#prices,#products) tr{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px 14px;padding:12px 0;border-bottom:1px solid var(--line)}
  :is(#prices,#products) :is(th,td){width:auto;text-align:left;border:0;padding:2px 0}
  #products th:first-child,#prices thead th:nth-child(2){width:auto}
  :is(#prices,#products) tbody td:first-child,#prices tfoot th{grid-column:1/-1}
  :is(#prices,#products) td[data-label]::before{content:attr(data-label);display:block;font-size:.75rem;color:var(--muted)}
}
.basket-controls>div{display:grid;gap:4px}
#back-to-top{position:fixed;right:max(12px,env(safe-area-inset-right));bottom:max(16px,env(safe-area-inset-bottom));z-index:10;width:46px;height:46px;border:1.5px solid var(--green);border-radius:50%;background:rgba(255,254,250,.72);backdrop-filter:blur(4px);color:var(--green);font:1.6rem/1 system-ui;cursor:pointer}
#back-to-top:focus-visible{outline:3px solid var(--green);outline-offset:3px}
</style><main id="page-top" tabindex="-1"><header><div class="brand"><img src="__LOGO__" alt="" width="144" height="144"><h1>Greedy Toad</h1></div><nav><a href="#overlap">Совпадения</a><a href="#prices">Цены</a><a href="#products">Товары</a><a href="#method">Методика</a></nav></header>
<div class="hero"><span class="eyebrow"><span data-shop="Chizhik">Чижик</span> &nbsp;/&nbsp; <span data-shop="Magnit">Магнит</span> &nbsp;/&nbsp; <span data-shop="5Ka">Пятёрочка</span></span><h2 id="headline"></h2><p id="verdict"></p><div class="totals" id="totals"></div><div id="availability"></div></div>
<div class="toolbar basket-controls"><div><label for="basket">Продуктовая корзина</label><select id="basket"></select></div><div><label for="metric">Какую цену сравнивать</label><select id="metric"></select></div></div>
<section class="panel"><h2>Сколько стоит одна корзина</h2><p>Во всех магазинах сравниваем одинаковое количество продуктов. Для каждого продукта берём цену за единицу. Минимум и максимум — самая низкая и самая высокая цена в магазине. Среднее учитывает все предложения с одинаковым весом, а медиана показывает середину ряда цен.</p><div id="scenarios" class="scenario-grid"></div><small class="basket-note">Длина полос показывает стоимость в рублях на общей шкале от нуля. Итог рассчитан для указанного количества продуктов. На кассе при покупке целых упаковок сумма может отличаться.</small></section>
<section class="panel" id="overlap"><h2>Где одинаковые товары дешевле?</h2>
<div class="toolbar"><label for="cloud-pair">Сравнить магазины</label><select id="cloud-pair"></select></div><p id="cloud-summary"></p><div class="cloud-grid"><div><svg id="cloud" viewBox="0 0 510 480" role="group" aria-labelledby="cloud-title"></svg>
<small id="cloud-guide"></small></div>
<div class="cloud-detail"><label for="cloud-select">Выбрать товар</label><select id="cloud-select"></select><div id="cloud-evidence"></div></div></div>
<details><summary>Как мы находим одинаковые товары</summary><p>Сопоставляем товары в наличии из двух выбранных каталогов. Учитываем продукты и хозяйственные товары. Каждая карточка учитывается один раз. Для поиска совпадений убираем из названий фасовку и обозначения упаковки, приводим слова к одному регистру и сравниваем их без учёта порядка. Также используем вручную проверенные пары названий. Оригинальные названия видны при выборе точки.</p><p>Каждая пара «товар и размер» учитывается один раз. Сравниваем цены за 100, 200, 500 или 1 000 г либо мл. Если в обоих магазинах есть упаковки точно такого размера, берём их. Штучные товары сравниваем поштучно. Более крупные упаковки пересчитываем на 1 кг или 1 л, если других в верхнем диапазоне нет. Предложения с неизвестной или противоречивой фасовкой пропускаем. Когда предложений несколько, применяем выбранный способ расчёта. Равенство определяем с точностью до копейки.</p></details></section>
<section class="panel"><h2>На каких продуктах можно сэкономить</h2>
<p id="chart-caption"></p>
<p>Для сравнения с ближайшей ценой берём два самых дешёвых магазина. Если их цены совпадают, экономия равна нулю.</p>
<div class="savings-grid"><div><h3>По сравнению с самым дорогим магазином</h3>
<div id="drivers"></div></div>
<div><h3>По сравнению с ближайшим по цене магазином</h3>
<div id="nearest-drivers"></div></div></div></section>
<section id="prices"><h2>Из чего складывается стоимость корзины</h2><p>Для каждого продукта указано количество, которое входит в корзину. Верхняя цена в ячейке относится к этому количеству. При выборе минимума или максимума под ней видны исходная цена и фасовка соответствующего предложения. Нажмите на подчёркнутую строку, чтобы посмотреть все предложения магазина.</p><div id="example" class="math"></div><div class="rank-legend"><span>Цена среди магазинов</span><span class="rank-chip rank-lowest">Низкая</span><span class="rank-chip rank-middle">Средняя</span><span class="rank-chip rank-highest">Высокая</span><span class="rank-chip rank-equal">Цены равны</span></div><div class="scroll"><table><thead><tr><th>Продукт</th><th>Количество</th><th data-shop="Chizhik">Чижик</th><th data-shop="Magnit">Магнит</th><th data-shop="5Ka">Пятёрочка</th><th>Где дешевле / экономия</th></tr></thead><tbody id="lines"></tbody><tfoot id="foot"></tfoot></table></div></section>
<section id="products"><h2>Предложения магазинов</h2><div class="toolbar"><label for="line">Выбрать продукт</label><select id="line"></select></div><div class="rank-legend" id="evidence-scale"></div><div class="scroll"><table class="ledger"><thead><tr><th>Название в каталоге</th><th>Магазин</th><th>Цена упаковки, ₽</th><th>Фасовка</th><th id="measured-price">₽ / меру сравнения</th><th>Карточка товара</th></tr></thead><tbody id="evidence"></tbody></table></div></section>
<details id="method" class="method"><summary>Методика и состав каталогов</summary>
<p>Количество продуктов в корзине выбрано для примера. Данных о частоте покупок и объёмах продаж в каталогах нет. Внутри магазина каждый доступный товар учитывается один раз по его идентификатору. Для каждой позиции берём минимальную, среднюю, медианную или максимальную цену за единицу.</p>
<p>Для каждой позиции умножаем цену за единицу на количество и складываем результаты. В итог входят только позиции, доступные во всех участвующих магазинах. Покупка целых упаковок может обойтись в другую сумму. В карточках экономии делим разницу на стоимость той корзины, с которой сравниваем: ближайшей по цене или самой дорогой. Округляем только при выводе.</p>
<p>По названиям и категориям отбираем сопоставимые продукты, например молоко 2,5%, сливочное масло 82,5% и яйца С1. Для подсолнечного масла исключаем смеси, ароматизированные варианты и явно указанное нерафинированное масло. Для курицы сравниваем сырое филе, для говядины — говяжий фарш, для свинины — охлаждённые отрубы. Цены на мясо пересчитываем на 1 кг. Свежие овощи сравниваем по всем подходящим фасовкам в пересчёте на килограмм. Готовые и консервированные овощи исключаем. Помидоры черри сравниваем отдельно. Коктейльные томаты без пометки «черри» входят в категорию «Помидоры».</p>
<p>Для фасованных продуктов выбираем общий для магазинов размер из ряда 100, 200, 500 и 1 000 г или мл. Если подходят несколько размеров, берём ближайший к целевому количеству, при равном расстоянии — меньший. В корзину входит одна такая мера. При наличии точной фасовки во всех магазинах используем её. Иначе пересчитываем цену по фактическому весу или объёму. Яйца считаем поштучно.</p>
<p>Граммы пересчитываем в килограммы, миллилитры — в литры. Для наборов учитываем суммарный размер упаковки из названия. Количество яиц берём из названия или поля фасовки. Для весовых товаров используем меру, за которую указана цена. Пропускаем противоречивые данные и молоко с весом без указания объёма.</p>
<p>Источники — Chizhik_ALL_PRODUCTS.csv, Magnit_ALL_PRODUCTS.csv и 5ka_ALL_PRODUCTS.csv. Цены, наличие и ссылки на товары взяты из этих файлов.</p><div class="scroll"><table><thead><tr><th>Строки каталогов</th><th data-shop="Chizhik">Чижик</th><th data-shop="Magnit">Магнит</th><th data-shop="5Ka">Пятёрочка</th></tr></thead><tbody id="audit"></tbody></table></div></details><footer><span data-shop="Chizhik">Чижик</span> × <span data-shop="Magnit">Магнит</span> × <span data-shop="5Ka">Пятёрочка</span> · Сравнение цен на продукты · ₽</footer></main>
<button id="back-to-top" type="button" aria-label="Наверх" title="Наверх" hidden>↑</button>
<div id="listing-popup" class="source-list" hidden></div>
<script type="application/json" id="data">__DATA__</script><script>
const data=JSON.parse(document.querySelector('#data').textContent), shops=Object.keys(data.files), active=data.active;
const el=id=>document.getElementById(id), fmt=n=>n.toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2});
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const shopName=s=>({Chizhik:'Чижик',Magnit:'Магнит','5Ka':'Пятёрочка'}[s]||s);
const unitName=u=>({kg:'кг',L:'л',egg:'шт.',piece:'шт.'}[u]||u);
const roundedPrice=n=>Number(n.toLocaleString('en-US',{useGrouping:false,maximumFractionDigits:2}));
function amountLabel(quantity,unit){
 if(quantity===null) return '—';
 if(unit==='egg') return quantity+' шт.';
 if(quantity<1) return Math.round(quantity*1000)+(unit==='L'?' мл':' г');
 return quantity+' '+unitName(unit);
}
function shopLabel(shop){
 return `<span data-shop="${esc(shop)}">${esc(shopName(shop))}</span>`;
}
const sortState=new Map();
const collator=new Intl.Collator(['ru','en'],{numeric:true,sensitivity:'base'});
function sortedRows(id,rows,columns){
 const state=sortState.get(id);
 if(!state) return rows;
 const value=columns[state.column];
 return [...rows].sort((a,b)=>{
   const x=value(a),y=value(b);
   if(x==null || y==null) return Number(x==null)-Number(y==null);
   return state.direction*(typeof x==='number'?x-y:collator.compare(x,y));
 });
}
function enableSorting(id,refresh){
 const headers=el(id).closest('table').tHead.rows[0].cells;
 Array.from(headers).forEach((header,column)=>{
   const button=document.createElement('button');
   button.type='button';
   button.textContent=header.textContent;
   button.title='Сортировка: '+button.textContent;
   header.replaceChildren(button);
   button.onclick=()=>{
     const previous=sortState.get(id);
     const direction=previous?.column===column ? -previous.direction : 1;
     sortState.set(id,{column,direction});
     for(const th of headers) th.removeAttribute('aria-sort');
     header.setAttribute('aria-sort',direction===1?'ascending':'descending');
     refresh();
   };
 });
}
const strategies={
 low:{label:'Минимальная цена',title:'Нищеброд'},
 average:{label:'Средняя цена',title:'Математик'},
 median:{label:'Медианная цена',title:'Продвинутый математик'},
 high:{label:'Максимальная цена',title:'Мажор'}
};
el('metric').innerHTML=Object.entries(strategies).map(([key,{label}])=>
 `<option value="${key}">${label}</option>`).join('');
el('metric').value='low';
function listingHint(lineName,shop,metric,caption,selectedRow){
 const sorted=data.products.filter(p=>p.line===lineName && p.shop===shop)
   .sort((a,b)=>a.rate-b.rate || a.row-b.row);
 const n=sorted.length;
 const label=strategies[metric].label+' за единицу';
 function role(index){
   if(metric==='low' && sorted[index].rate===sorted[0].rate) return 'Минимальная цена';
   if(metric==='high' && sorted[index].rate===sorted[n-1].rate) return strategies.high.label;
   if(metric==='median' && index>=Math.floor((n-1)/2) && index<=Math.floor(n/2)){
     return n%2 ? 'Центральное предложение' : 'Одно из двух центральных предложений';
   }
   return '';
 }
 function annotation(index){
   return [sorted[index].row===selectedRow?'Выбранное предложение':'',role(index)].filter(Boolean).join(' · ');
 }
 const entries=sorted.map((p,i)=>`<article>${annotation(i)?'<small class="price-role">'+annotation(i)+'</small>':''}<strong lang="ru">${esc(p.title)}</strong>
   <small>Фасовка · ${esc(p.listed_size || 'не указана')}</small>
   <small>Цена в каталоге · ₽${fmt(p.price)}</small>
   <small>В пересчёте ${packLabel(p.size,p.unit)} · ₽${fmt(p.rate)}/${unitName(p.unit)}</small>${productLink(p)}</article>`).join('');
 return `<details class="price-source"><summary aria-label="${esc(shopName(shop)+' '+caption+', предложения магазина')}">${esc(caption)}</summary>
   <div class="source-list"><small>${label}</small>${entries}</div></details>`;
}
function priceRanks(line,metric){
 const ranks={};
 if(active.length<2 || !active.every(shop=>line.stats[shop])) return ranks;
 // Rank the displayed amounts so two prices shown to the same kopeck share a color.
 const costs=active.map(shop=>roundedPrice(line.qty*line.stats[shop][metric]));
 const low=Math.min(...costs), high=Math.max(...costs);
 active.forEach((shop,i)=>{
   if(low===high) ranks[shop]='equal';
   else if(costs[i]===low) ranks[shop]='lowest';
   else if(costs[i]===high) ranks[shop]='highest';
   else ranks[shop]='middle';
 });
 return ranks;
}
function priceCell(line,shop,metric,rank){
 const stats=line.stats[shop];
 if(!stats) return '<td>—</td>';
 let caption='₽'+fmt(stats[metric])+'/'+unitName(line.unit);
 if(metric==='low' || metric==='high'){
   const selected=data.products.filter(p=>p.line===line.name && p.shop===shop && p.rate===stats[metric]);
   const packs=selected.map(p=>'₽'+fmt(p.price)+' · '+(p.listed_size || amountLabel(p.size,p.unit)));
   caption='В каталоге: '+[...new Set(packs)].join(' / ');
 }
 const rankLabel=rank==='equal'?'Во всех магазинах цена одинакова':({lowest:'Самая низкая цена',middle:'Средняя по рангу цена',highest:'Самая высокая цена'}[rank]||'');
 const badge=rank?' rank-chip rank-'+rank:'';
 const note=rank?`<span class="sr-only">, ${rankLabel}</span>`:'';
 const cost=active.every(s=>line.stats[s]) ? `<div class="line-cost${badge}"${rank?' title="'+rankLabel+'"':''}>₽${fmt(line.qty*stats[metric])}${note}</div><small>за ${amountLabel(line.qty,line.unit)}</small>` : '<small>Вне корзины</small>';
 return '<td>'+cost+listingHint(line.name,shop,metric,caption)+'<small>Предложений: '+stats.n+'</small></td>';
}
function basketTotals(lines, metric){
 return shops.map(shop=>active.includes(shop) && lines.length ? lines.reduce((total,line)=>total+line.qty*line.stats[shop][metric],0) : null);
}
function ranking(values){
 const priced=values.filter(v=>v!==null);
 if(priced.length<2) return null;
 const low=Math.min(...priced), high=Math.max(...priced);
 const winners=shops.filter((shop,i)=>values[i]!==null && Math.abs(values[i]-low)<.005);
 return {winners,gap:high-low,percent:100*(high-low)/high};
}
function basketSavings(totals){
 const ranked=shops.map((shop,i)=>({shop,cost:totals[i]}))
   .filter(entry=>entry.cost!==null).sort((a,b)=>a.cost-b.cost);
 if(ranked.length<2) return '<p>Недостаточно данных</p>';
 const [cheapest,nearest]=ranked, highest=ranked[ranked.length-1];
 function comparison(label,other){
   const gap=other.cost-cheapest.cost;
   return `<p class="saving-line">${label} (${shopLabel(other.shop)})<br><b>${fmt(gap)} ₽ · ${fmt(100*gap/other.cost)}%</b></p>`;
 }
 return `<b>Экономия в магазине ${shopLabel(cheapest.shop)}</b>`+
   comparison('К ближайшей по цене корзине',nearest)+comparison('К самой дорогой корзине',highest);
}
function scenarioChart(lines){
 const scenarios=Object.entries(strategies).map(([key,profile])=>({...profile,totals:basketTotals(lines,key)}));
 const max=Math.max(1,...scenarios.flatMap(s=>s.totals));
 el('scenarios').innerHTML=scenarios.map(({title,label,totals})=>{
   const bars=totals.map((cost,i)=>`<div class="bar-label">${shopLabel(shops[i])}<b>${cost===null?'—':'₽'+fmt(cost)}</b></div>
     <div class="rail" aria-hidden="true"><i class="fill" data-shop="${esc(shops[i])}" style="width:${100*cost/max}%"></i></div>`).join('');
   return `<div class="scenario"><h3>${title}</h3><h4>${label}</h4>${bars}${basketSavings(totals)}</div>`;
 }).join('');
}
function differenceChart(changes,key){
 const max=Math.max(1,...changes.map(x=>x.gap));
 el('chart-caption').textContent=strategies[key].label+' · Длина полосы показывает экономию за указанное количество продукта. Шкала в рублях одинакова на обоих графиках.';
 function draw(id,nearest){
   const rows=changes.map(line=>{
     const stores=shops.filter(shop=>line.stats[shop]).sort((a,b)=>line.stats[a][key]-line.stats[b][key]);
     const first=stores[0], other=nearest?stores[1]:stores[stores.length-1];
     const gap=nearest?line.qty*(line.stats[other][key]-line.stats[first][key]):line.gap;
     const labels=shopLabel(first)+' / '+shopLabel(other);
     return {line,first,gap,labels};
   }).sort((a,b)=>b.gap-a.gap);
   const header=nearest?'Дешевле / ближайший':'Дешевле / самый дорогой';
   el(id).innerHTML='<div class="delta-head"><span>Продукт и количество</span><span>Разница между ценами</span><span style="text-align:right">'+header+'</span></div>'+rows.map(({line,first,gap,labels})=>
     `<div class="delta-row"><span>${esc(line.name)}<small>${amountLabel(line.qty,line.unit)}</small></span><div class="gap-track" aria-hidden="true"><i class="fill" data-shop="${esc(first)}" style="width:${100*gap/max}%"></i></div><strong>₽${fmt(gap)}<small>${labels}</small></strong></div>`).join('');
 }
 draw('drivers',false);
 draw('nearest-drivers',true);
}
function cloudCost(group,metric){
 const costs=group.map(p=>p.cost).sort((a,b)=>a-b);
 if(metric==='low') return costs[0];
 if(metric==='high') return costs[costs.length-1];
 if(metric==='average') return costs.reduce((a,b)=>a+b,0)/costs.length;
 return (costs[Math.floor((costs.length-1)/2)]+costs[Math.floor(costs.length/2)])/2;
}
function packLabel(size,unit){
 if(unit==='piece') return size+' шт.';
 if(size>=1) return size.toLocaleString('ru-RU')+' '+unitName(unit);
 return Number((size*1000).toFixed(6)).toLocaleString('ru-RU')+(unit==='L'?' мл':' г');
}
function cloudMeasure(point){
 return packLabel(point.step,point.unit);
}
function catalogChart(metric){
 const pair=data.pairs[Number(el('cloud-pair').value)];
 const names=pair.shops;
 const palette={Chizhik:'#146453',Magnit:'#a33e49','5Ka':'#4764a3'};
 const colors=names.map(shop=>palette[shop]);
 el('cloud-guide').textContent=`Выше диагонали дешевле в магазине «${shopName(names[0])}», ниже — в магазине «${shopName(names[1])}». Одна точка — один товар в общем размере. На обеих осях одинаковая логарифмическая шкала цен в рублях.`;
 const points=pair.points.map(p=>({...p,prices:p.offers.map(g=>cloudCost(g,metric))}));
 const select=el('cloud-select'), svg=el('cloud');
 const prior=Number(select.value)||0;
 if(!points.length){
   el('cloud-summary').textContent='В выбранных каталогах нет совпадений по названию и фасовке.';
   select.innerHTML='';svg.innerHTML='';el('cloud-evidence').innerHTML='';
   select.disabled=true;return;
 }
 select.disabled=false;
 const counts=[0,0,0];
 for(const p of points){
   const [c,m]=p.prices.map(v=>Math.round(v*100));
   p.side=c===m?2:c<m?0:1;
   counts[p.side]++;
 }
 el('cloud-summary').innerHTML=`Совпадений по товару и размеру: <b>${points.length}</b>. Дешевле в магазине ${shopLabel(names[0])} — <b>${counts[0]}</b>, в магазине ${shopLabel(names[1])} — <b>${counts[1]}</b>. Одинаковая цена — <b>${counts[2]}</b>.`;
 select.innerHTML=points.map((p,i)=>`<option value="${i}">${esc(p.offers[0][0].title)} · ${cloudMeasure(p)}</option>`).join('');
 const logs=points.flatMap(p=>p.prices.map(v=>Math.log10(v)));
 const lo=Math.min(...logs)-.09, hi=Math.max(...logs)+.09;
 const dist=v=>365*(Math.log10(v)-lo)/(hi-lo);
 const x=v=>72+dist(v),y=v=>413-dist(v);
 let grid='';
 for(let power=Math.floor(lo);power<=Math.ceil(hi);power++){
   for(const base of [1,2,5]){
     const v=base*10**power;
     if(Math.log10(v)<lo||Math.log10(v)>hi)continue;
     grid+=`<path d="M${x(v)} 48 V413 M72 ${y(v)} H437" stroke="#d7ded6"/><text x="${x(v)}" y="433" text-anchor="middle">${v}</text><text x="64" y="${y(v)+4}" text-anchor="end">${v}</text>`;
   }
 }
 const dots=points.map((p,i)=>`<circle tabindex="0" data-i="${i}" cx="${x(p.prices[0])}" cy="${y(p.prices[1])}" r="5.8" fill="${colors[p.side]||'#778179'}"><title>${esc(p.offers[0][0].title)} · ${cloudMeasure(p)} · ${shopName(names[0])} ₽${fmt(p.prices[0])} / ${shopName(names[1])} ₽${fmt(p.prices[1])}</title></circle>`).join('');
 svg.innerHTML=`<title id="cloud-title">Сравнение цен: ${shopName(names[0])} и ${shopName(names[1])}</title><path d="M72 48H437L72 413Z" fill="${colors[0]}" fill-opacity=".08"/><path d="M437 48V413H72Z" fill="${colors[1]}" fill-opacity=".08"/><g fill="#53665f" font-size="12">${grid}</g><path d="M72 413L437 48" stroke="#6b776f" stroke-dasharray="5 4"/><text x="250" y="462" text-anchor="middle" fill="${colors[0]}">${shopName(names[0])} · ₽</text><text transform="translate(22 231) rotate(-90)" text-anchor="middle" fill="${colors[1]}">${shopName(names[1])} · ₽</text>${dots}`;
 function inspect(index){
   const p=points[index];
   select.value=String(index);
   svg.querySelector('.selected')?.classList.remove('selected');
   svg.querySelector('[data-i="'+index+'"]').classList.add('selected');
   el('cloud-evidence').innerHTML=p.offers.map((group,i)=>`<article>${shopLabel(names[i])} <b>₽${fmt(p.prices[i])} / ${cloudMeasure(p)}</b>${group.map(o=>`<small><span lang="ru">${esc(o.title)}</span><br>₽${fmt(o.price)} ÷ ${packLabel(o.size,p.unit)} × ${cloudMeasure(p)} = <b>₽${fmt(o.cost)}</b> · ${productLink(o,names[i])}</small>`).join('')}</article>`).join('');
 }
 for(const dot of svg.querySelectorAll('circle')){
   const show=()=>inspect(Number(dot.dataset.i));
   dot.onfocus=show;dot.onclick=show;dot.onpointerenter=show;
 }
 select.onchange=()=>inspect(Number(select.value));
 inspect(prior<points.length?prior:0);
}
function workedExample(lines,key){
 const line=lines[0];
 if(!line){el('example').textContent='Нет общих продуктов для сравнения.';return;}
 const offers=data.products.filter(p=>p.line===line.name && p.shop===active[0]).sort((a,b)=>a.rate-b.rate);
 const offer=key==='high'?offers[offers.length-1]:offers[0], stat=line.stats[active[0]];
 const selection=`${strategies[key].label} по предложениям магазина — ${fmt(stat[key])} ₽/${unitName(line.unit)}.`;
 el('example').innerHTML=`<strong>${esc(line.name)} · ${shopLabel(active[0])}</strong><br>
   Цена одной упаковки — ${fmt(offer.price)} ₽ за ${packLabel(offer.size,line.unit)}, или ${fmt(offer.rate)} ₽/${unitName(line.unit)}.
   ${selection} В корзине ${amountLabel(line.qty,line.unit)} этого продукта стоят <b>${fmt(line.qty*stat[key])} ₽</b>.`;
}
function render(){
 const key=el('metric').value, lines=basketLines(), common=lines.filter(l=>active.length>=2 && active.every(s=>l.stats[s]));
 const sums=basketTotals(common,key);
 const rank=ranking(sums);
 el('headline').innerHTML=!rank?'Нет общей корзины':rank.gap<.005?'Стоимость корзины одинакова':rank.winners.map(shopLabel).join(' / ')+' — самая дешёвая корзина';
 el('verdict').textContent=rank?`В корзине позиций: ${common.length}. Разница между самой дешёвой и самой дорогой корзиной — ${fmt(rank.gap)} ₽ (${fmt(rank.percent)}%).`:'Для сравнения нужны общие позиции хотя бы в двух магазинах.';
 el('totals').innerHTML=shops.map((s,i)=>'<div>'+shopLabel(s)+'<b>'+(sums[i]===null?'—':'₽'+fmt(sums[i]))+'</b></div>').join('');
 el('availability').innerHTML=shops.filter(s=>!active.includes(s)).map(s=>shopLabel(s)+' · нет товаров в файле '+esc(data.files[s])+'.').join(' ');
 const changes=common.map(l=>({...l,...ranking(shops.map(s=>l.stats[s]?l.qty*l.stats[s][key]:null))})).sort((a,b)=>b.gap-a.gap);
 catalogChart(key);
 scenarioChart(common);
 differenceChart(changes,key);
 workedExample(common,key);
 el('foot').innerHTML=`<tr><th colspan="2">Итого · позиций: ${common.length}</th>${sums.map(n=>'<td><b>'+(n===null?'—':'₽'+fmt(n))+'</b></td>').join('')}<td>${rank?'₽'+fmt(rank.gap):'—'}</td></tr>`;
 const cost=shop=>line=>line.stats[shop] && common.includes(line) ? line.qty*line.stats[shop][key] : null;
 const savings=line=>changes.find(x=>x.name===line.name)?.gap;
 const ordered=sortedRows('lines',lines,[l=>l.name,l=>l.qty,...shops.map(cost),savings]);
 el('lines').innerHTML=ordered.map(l=>{
 const result=changes.find(x=>x.name===l.name);
 const ranks=priceRanks(l,key);
 return '<tr><td>'+esc(l.name)+'<small>'+l.group+' · ₽/'+unitName(l.unit)+'</small></td><td>'+amountLabel(l.qty,l.unit)+'</td>'+shops.map(s=>priceCell(l,s,key,ranks[s])).join('')+'<td>'+(result?result.winners.map(shopLabel).join(' / ')+'<small>₽'+fmt(result.gap)+'</small>':'Вне корзины')+'</td></tr>'}).join('');
 labelTableCells('prices');
}
function labelTableCells(section){
 const table=el(section).querySelector('table');
 const headers=Array.from(table.tHead.rows[0].cells,cell=>cell.textContent.trim());
 for(const group of [...table.tBodies,table.tFoot].filter(Boolean)){
   for(const row of group.rows){
     let column=0;
     for(const cell of row.cells){
       if(column>0) cell.dataset.label=headers[column];
       column+=cell.colSpan;
     }
   }
 }
}
function productLink(p,shop=p.shop){
 if(!p.url) return '—';
 try{
   const url=new URL(p.url);
   if(!['http:','https:'].includes(url.protocol)) return '—';
 }catch{return '—';}
 return `<a class="product-link" href="${esc(p.url)}" target="_blank" rel="noopener noreferrer" aria-label="${esc('Карточка товара '+p.title+', '+shopName(shop))}">ссылка</a>`;
}
function measuredPriceBadge(value,low,high){
 const text=fmt(value);
 if(low===high) return `<strong class="rank-chip rank-equal" title="Все цены равны">${text}</strong>`;
 const position=(value-low)/(high-low);
 const weight=100*(position<=.5 ? position*2 : position*2-1);
 const [start,end]=position<=.5 ? ['#dcebdd','#f1e8cd'] : ['#f1e8cd','#efdcd9'];
 const [inkStart,inkEnd]=position<=.5 ? ['#29583a','#635121'] : ['#635121','#763e40'];
 const mix=(a,b)=>`color-mix(in srgb,${a},${b} ${weight}%)`;
 const description=value===low?'Самая низкая цена':value===high?'Самая высокая цена':Math.round(position*100)+'% диапазона от минимума до максимума';
 return `<strong class="rank-chip" title="${description}" style="background:${mix(start,end)};color:${mix(inkStart,inkEnd)}">${text}</strong>`;
}
function evidence(){
 const line=data.lines.find(l=>l.name===el('line').value);
 const header=el('measured-price').querySelector('button');
 header.textContent=line?.qty!=null?'₽ / '+amountLabel(line.qty,line.unit):'₽ / меру сравнения';
 header.title='Сортировка: '+header.textContent;
 const measuredCost=p=>p.rate*line.qty;
 const rows=data.products.filter(p=>p.line===el('line').value).sort((a,b)=>a.shop.localeCompare(b.shop)||a.rate-b.rate);
 const displayedCost=p=>roundedPrice(measuredCost(p));
 const prices=rows.map(displayedCost);
 const low=Math.min(...prices), high=Math.max(...prices);
 el('evidence-scale').innerHTML=!prices.length?'':low===high
   ? `<span class="rank-chip rank-equal">Все предложения · ₽${fmt(low)}</span>`
   : `<span>Минимум · ₽${fmt(low)}</span><i class="price-gradient-key" aria-hidden="true"></i><span>Максимум · ₽${fmt(high)}</span>`;
 const ordered=sortedRows('evidence',rows,[p=>p.title,p=>p.shop,p=>p.price,p=>p.size,measuredCost,p=>p.url||null]);
 el('evidence').innerHTML=ordered.map(p=>'<tr><td>'+listingHint(p.line,p.shop,el('metric').value,p.title,p.row)+'</td><td>'+shopLabel(p.shop)+'</td><td>'+fmt(p.price)+'</td><td>'+packLabel(p.size,p.unit)+'<small>'+esc(p.basis)+'</small></td><td>'+measuredPriceBadge(displayedCost(p),low,high)+'</td><td>'+productLink(p)+'</td></tr>').join('');
 labelTableCells('products');
}
const lineByName=new Map(data.lines.map(line=>[line.name,line]));
el('basket').innerHTML=Object.keys(data.baskets).map(name=>'<option>'+esc(name)+'</option>').join('');
function basketLines(){
 return data.baskets[el('basket').value].map(name=>lineByName.get(name));
}
function selectBasket(){
 const select=el('line'), previous=select.value, lines=basketLines();
 select.replaceChildren(...lines.map(line=>new Option(line.name,line.name)));
 if(lines.some(line=>line.name===previous)) select.value=previous;
 render();
 evidence();
}
el('basket').onchange=selectBasket;
const reasons=new Set(shops.flatMap(s=>Object.keys(data.audits[s])));
function audit(){
 const ordered=sortedRows('audit',[...reasons],[k=>k,...shops.map(s=>k=>data.audits[s][k]||0)]);
 el('audit').innerHTML=ordered.map(k=>'<tr><td>'+esc(k)+'</td>'+shops.map(s=>'<td>'+(data.audits[s][k]||0)+'</td>').join('')+'</tr>').join('');
}
// A native title tooltip cannot contain a clickable link. Keep click-to-expand
// details for touch and keyboard, and show the same entries on mouse hover.
function enableListingHover(){
 const popup=el('listing-popup');
 let owner=null, timer;
 function close(){clearTimeout(timer);popup.hidden=true;owner=null;}
 function scheduleClose(){clearTimeout(timer);timer=setTimeout(close,180);}
 document.addEventListener('pointerover',event=>{
   if(event.pointerType!=='mouse') return;
   if(popup.contains(event.target)){clearTimeout(timer);return;}
   const summary=event.target.closest('.price-source > summary');
   if(!summary || summary.parentElement.open) return;
   clearTimeout(timer);
   if(owner===summary) return;
   owner=summary;
   popup.innerHTML=summary.nextElementSibling.innerHTML;
   popup.hidden=false;
   const box=summary.getBoundingClientRect();
   popup.style.left=Math.max(8,Math.min(box.left,innerWidth-popup.offsetWidth-8))+'px';
   const below=box.bottom+popup.offsetHeight+6<=innerHeight;
   popup.style.top=Math.max(8,below?box.bottom+3:box.top-popup.offsetHeight-3)+'px';
   popup.scrollTop=0;
 });
 document.addEventListener('pointerout',event=>{
   if(owner && (owner.contains(event.target)||popup.contains(event.target)) &&
      !popup.contains(event.relatedTarget) && !owner.contains(event.relatedTarget)) scheduleClose();
 });
 document.addEventListener('click',event=>{if(!popup.contains(event.target)) close();});
 document.addEventListener('keydown',event=>{if(event.key==='Escape') close();});
 window.addEventListener('resize',close);
 document.addEventListener('scroll',event=>{if(!popup.contains(event.target)) close();},true);
}
el('cloud-pair').innerHTML=data.pairs.map((p,i)=>`<option value="${i}">${p.shops.map(shopName).join(' / ')}</option>`).join('');
el('cloud-pair').onchange=()=>{
 el('cloud-select').selectedIndex=0;
 catalogChart(el('metric').value);
};
enableListingHover();
enableSorting('lines',render);
enableSorting('evidence',evidence);
enableSorting('audit',audit);
audit();
el('line').onchange=evidence;el('metric').onchange=()=>{render();evidence();};
document.querySelector('a[href="#method"]').onclick=()=>el('method').open=true;
const backToTop=el('back-to-top');
function updateBackToTop(){backToTop.hidden=window.scrollY<160;}
window.addEventListener('scroll',updateBackToTop,{passive:true});
window.addEventListener('pageshow',updateBackToTop);
backToTop.onclick=()=>{
 el('page-top').focus({preventScroll:true});
 window.scrollTo({top:0,behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
};
selectBasket();
updateBackToTop();
</script></html>'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    project_dir = Path(__file__).resolve().parent
    parser.add_argument('--folder', type=Path, help='CSV input directory (default: product_lists beside the script)')
    parser.add_argument('--output', type=Path, help='HTML output path (default: beside the script, or in an explicit --folder)')
    args = parser.parse_args()
    data = analyze(args.folder or project_dir / 'product_lists')
    output = args.output or (args.folder or project_dir) / 'grocery_dashboard.html'
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False).replace('<', r'\u003c')
    logo = base64.b64encode((project_dir / 'logo.png').read_bytes()).decode('ascii')
    page = HTML.replace('__LOGO__', 'data:image/png;base64,' + logo).replace('__DATA__', payload)
    output.write_text(page, encoding='utf-8')
    shared = [line for line in data['lines'] if line['name'] in BASKETS['Default'] and len(data['active']) >= 2 and all(s in line['stats'] for s in data['active'])]
    print(f'{output} | {len(shared)} shared staples')
    for key in ('low', 'average', 'median', 'high'):
        print(key, {s: round(sum(l['qty'] * l['stats'][s][key] for l in shared), 2) for s in data['active']})


if __name__ == '__main__':
    main()
