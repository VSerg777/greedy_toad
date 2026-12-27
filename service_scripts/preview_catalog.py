"""Alcohol offers for the preview's catalog and recipe calculator."""
import math
import re

from service_scripts.catalog_groups import ALCOHOL
from service_scripts.grocery_catalog import catalog_files, iter_shop_rows, price_and_basis, SHOP_NAMES

# Translate the grocery classifier's labels to the groups used by the recipe rules.
GROUPS = {
    'Вино игристое': 'Игристое вино', 'Вино плодовое': 'Винные и плодовые напитки',
    'Винный напиток': 'Винные и плодовые напитки', 'Пивной напиток': 'Пиво',
    'Сидр': 'Сидр и медовуха', 'Медовуха': 'Сидр и медовуха', 'Пуаре': 'Сидр и медовуха',
    'Коньяк': 'Коньяк и бренди', 'Бренди': 'Коньяк и бренди',
    'Настойка': 'Настойки и бальзамы', 'Бальзам алкогольный': 'Настойки и бальзамы',
    'Коктейль алкогольный': 'Алкогольные коктейли', 'Ликёр': 'Ликёры',
    'Соджу': 'Соджу и напитки с ним', 'Напиток спиртной': 'Другие алкогольные напитки',
    'Аперитив': 'Другие алкогольные напитки',
}
COLOR = (('Красное', r'красн|кр\.'), ('Белое', r'бел'), ('Розовое', r'розов|роз\.'))
SUGAR = (('Полусухое', r'полусух|п/сух'), ('Полусладкое', r'полуслад|п/сл'),
         ('Сухое', r'сух'), ('Сладкое', r'слад'), ('Брют', r'брют|brut'))


def category_for(line):
    if line in GROUPS:
        return GROUPS[line]
    if line.startswith('Вино'):
        return 'Вино'
    if line.startswith('Пиво'):
        return 'Пиво'
    return line


def attribute(text, patterns):
    return next((value for value, pattern in patterns if re.search(r'\b(?:' + pattern + ')', text)), None)


def alcohol_offer(item, shop, filename):
    row = item.source
    name = row['name']
    title = name.lower().replace('ё', 'е')
    category = category_for(item.staple.name)
    volume = item.size if item.size > 0 and not item.quoted else None
    strengths = re.findall(r'(?<![\d.,-])(\d+(?:[.,]\d+)?)\s*%', row.get('abv') or name)
    # "100% агава" and similar claims are not alcohol strengths.
    abv = next((value for token in strengths if 0 < (value := float(token.replace(',', '.'))) < 100), None)
    old = price_and_basis(row.get('old_price') or '', '')[0]
    old = old if math.isfinite(old) and old > 0 else None
    price = item.price
    wine = category in ('Вино', 'Игристое вино')
    stock = row.get('availability') or row.get('in_stock')
    if stock in ('True', 'in_stock'):
        stock = 'В наличии по CSV'
    elif stock in ('unknown', ''):
        stock = None
    return dict(
        uid=f'{shop}:{item.number}', shop=shop, id=item.identifier, name=name,
        line=item.staple.name, category=category, sourceCategory=item.category, source=filename, sourceRows=[item.number],
        price=price, oldPrice=old, discount=1 - price / old if old and old > price else None,
        volume=volume, perL=round(price / volume, 4) if volume else None, abv=abv,
        country=row.get('country') or None, availability=stock,
        color=attribute(title, COLOR) if wine else None, sweetness=attribute(title, SUGAR) if wine else None,
        url=row.get('product_url') or row.get('url') or '',
        promoFlag=(row['is_discount'] == 'True') if row.get('is_discount') else None,
        multipack=bool(re.search(r'\b\d+\s*[xх×*]\s*\d|\b\d+\s*шт\b', title)),
    )


def alcohol_catalog(folder):
    """Use only the dashboard's active CSV sources and their row-level classifications."""
    products = []
    shops = {}
    for shop, filename in catalog_files(folder).items():
        path = folder / filename
        if not path.is_file():
            continue
        for item in iter_shop_rows(path, shop, include_unknown_stock=True):
            if item.excluded or not item.staple or item.staple.group != ALCOHOL:
                continue
            if not math.isfinite(item.price) or item.price <= 0:
                continue
            if item.source.get('availability', '').strip().lower() == 'нет в наличии':
                continue
            shops[shop] = SHOP_NAMES.get(shop, shop)
            products.append(alcohol_offer(item, shop, filename))
    return dict(shops=shops, products=products, matches=[], audit=[])
