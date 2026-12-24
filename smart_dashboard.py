"""Run the existing Greedy Toad dashboard with a local Ollama shopping assistant."""
import argparse
import json
import math
import re
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from lingua import Language, LanguageDetectorBuilder

from compare_groceries import COMPARISON_ITEMS, analyze, catalog_name_key, offer_name, render_page, REVIEWED_NAMES

ROOT = Path(__file__).resolve().parent
LOCAL_CHAT = 'http://127.0.0.1:11434/api/chat'
MODEL = 'qwen3:4b'
UNITS = {'kg', 'L', 'egg', 'piece', 'bag', 'roll'}

# These distinctions supplement the existing catalog taxonomy. They are also
# available to the model as separate alternatives.
EXTRA_GROUPS = {
    'Говядина для бульона (на кости)': ('kg', r'говядин|говяж', r'суповой набор|голяшк|грудинк|ребр|на кости', r'стейк|тушен|копчен|маринад|колбас|корм|готов|фарш|свин|курин|индей'),
    'Говядина для супа (мякоть)': ('kg', r'говядин|говяж', r'мякоть|лопатк|гуляш|азу|тазобедрен|бедр|жаркое|охлажден', r'стейк|стриплойн|рибай|вырезк|фарш|тушен|копчен|маринад|колбас|корм|готов|свин|курин|индей|котлет|бургер|пельмен|лапша|суп |суповой|на кости|холодец|вялен|соус|запеч|ветчин'),
    'Рафинированное подсолнечное масло': ('L', r'^масло\b.*подсолнеч', r'рафинир', r'нерафинир|оливков|смесь|космет|с добавлен'),
    'Нерафинированное подсолнечное масло': ('L', r'^масло\b.*подсолнеч', r'нерафинир', r'оливков|смесь|космет'),
    'Рафинированное оливковое масло': ('L', r'^масло\b.*оливков', r'рафинир', r'нерафинир|подсолнеч|смесь|космет'),
    'Растительное масло из смеси': ('L', r'^масло\b', r'смесь|с добавлен', r'сливоч|космет|моторн'),
}
# Broad searches should expose the catalog's actual alternatives, including
# less common oils, rather than relying on the model to enumerate them.
OIL_TYPES = {
    'Топлёное масло (гхи)': ('kg', r'топлен|гхи'),
    'Кукурузное масло': ('L', r'кукуруз'),
    'Горчичное масло': ('L', r'горчич'),
    'Льняное масло': ('L', r'льнян'),
    'Кунжутное масло': ('L', r'кунжут'),
    'Масло виноградных косточек': ('L', r'виноград'),
    'Тыквенное масло': ('L', r'тыквен'),
    'Рыжиковое масло': ('L', r'рыжик'),
    'Кокосовое масло (по массе)': ('kg', r'кокос'),
    'Кокосовое масло (по объёму)': ('L', r'кокос'),
}
EXTRA_GROUPS.update({
    name: (unit, r'^масло\b', pattern, r'космет|для тела|для губ|для волос|эфирн|смесь|с добавлен')
    for name, (unit, pattern) in OIL_TYPES.items()
})
OIL_FAMILY = (
    'Подсолнечное масло', 'Сливочное масло', 'Оливковое масло',
    'Рафинированное подсолнечное масло', 'Нерафинированное подсолнечное масло',
    'Рафинированное оливковое масло', 'Растительное масло из смеси', *OIL_TYPES,
)
MILK_TYPES = {
    'Молоко 1,5%': r'(?<!\d)1[,.]5\s*%',
    'Молоко 2,5%': r'(?<!\d)2[,.]5\s*%',
    'Молоко 3,2%': r'(?<!\d)3[,.]2\s*%',
    'Молоко цельное': r'цельное|отборное|3[,.][34]\s*[-–]',
    'Молоко безлактозное': r'безлактоз',
    'Молоко топлёное': r'топлен',
}
EXTRA_GROUPS.update({
    name: ('L', r'^молоко\b', pattern,
           r'сгущ|сухое|кокос|соев|миндаль|овсян|рисов|гречнев|детск|для детей|козье'
           + (r'|безлактоз|топлен' if name not in ('Молоко безлактозное', 'Молоко топлёное') else ''))
    for name, pattern in MILK_TYPES.items()
})
PLANT_MILKS = {
    'Овсяный напиток': r'овсян',
    'Миндальный напиток': r'миндаль',
    'Соевый напиток': r'соев',
    'Кокосовый напиток': r'кокос',
}
EXTRA_GROUPS.update({
    name: ('L', r'^(?:молоко|напиток)\b', pattern,
           r'желе|бабл|газиров|сок|волчок|алкогол')
    for name, pattern in PLANT_MILKS.items()
})
MILK_FAMILY = ('Молоко', *MILK_TYPES, *PLANT_MILKS)
EGG_FAMILY = ('Куриные яйца С1', 'Куриные яйца С0', 'Куриные яйца С2')
SOUP_BEEF = 'Говядина для супа (любые подходящие отрубы)'
# Common family aliases supplement the catalog's own category and group names.
FAMILY_TERMS = {
    'bread': 'хлеб', 'tea': 'чай', 'coffee': 'кофе', 'cheese': 'сыр',
    'chocolate': 'шоколад', 'juice': 'сок', 'mince': 'фарш',
    'chicken': 'курица', 'beef': 'говядина', 'eggs': 'яйца',
    'tomato juice': 'томатный сок', 'apple juice': 'яблочный сок',
    'orange juice': 'апельсиновый сок',
}
FAMILY_PATTERNS = {
    'курица': r'\bкуриц|\bкурин',
    'говядина': r'\bговядин|\bговяж',
    'яйца': r'\bяйц',
    'сок': r'^сок\b',
}
ENGLISH_GROUPS = {
    SOUP_BEEF: 'Beef for soup (any suitable cut)',
    'Говядина для бульона (на кости)': 'Bone-in beef for broth',
    'Говядина для супа (мякоть)': 'Boneless beef for soup',
    'Подсолнечное масло': 'Sunflower oil',
    'Оливковое масло': 'Olive oil',
    'Сливочное масло': 'Butter',
    'Рафинированное подсолнечное масло': 'Refined sunflower oil',
    'Нерафинированное подсолнечное масло': 'Unrefined sunflower oil',
    'Рафинированное оливковое масло': 'Refined olive oil',
    'Растительное масло из смеси': 'Blended vegetable oil',
    'Топлёное масло (гхи)': 'Ghee / clarified butter',
    'Кукурузное масло': 'Corn oil',
    'Горчичное масло': 'Mustard oil',
    'Льняное масло': 'Flaxseed oil',
    'Кунжутное масло': 'Sesame oil',
    'Масло виноградных косточек': 'Grapeseed oil',
    'Тыквенное масло': 'Pumpkin seed oil',
    'Рыжиковое масло': 'Camelina oil',
    'Кокосовое масло (по массе)': 'Coconut oil (by weight)',
    'Кокосовое масло (по объёму)': 'Coconut oil (by volume)',
    'Картофель': 'Potatoes', 'Репчатый лук': 'Onions', 'Морковь': 'Carrots',
    'Белокочанная капуста': 'White cabbage', 'Свёкла': 'Beetroot',
    'Помидоры': 'Tomatoes', 'Чеснок': 'Garlic', 'Соль': 'Salt',
    'Чёрный перец': 'Black pepper', 'Смесь перцев': 'Mixed pepper',
    'Молоко': 'Milk', 'Куриные яйца С1': 'Grade C1 eggs', 'Нарезной батон': 'Sliced white bread',
    'Куриные яйца С0': 'Grade C0 eggs', 'Куриные яйца С2': 'Grade C2 eggs',
    'Молоко 1,5%': 'Milk 1.5% fat', 'Молоко 2,5%': 'Milk 2.5% fat',
    'Молоко 3,2%': 'Milk 3.2% fat', 'Молоко цельное': 'Whole milk',
    'Молоко безлактозное': 'Lactose-free milk', 'Молоко топлёное': 'Baked milk',
    'Овсяный напиток': 'Oat milk', 'Миндальный напиток': 'Almond milk',
    'Соевый напиток': 'Soy milk', 'Кокосовый напиток': 'Coconut milk drink',
    'Сметана': 'Sour cream', 'Пшеничная мука': 'Wheat flour',
    'Говядина': 'Beef', 'Говяжий фарш': 'Ground beef',
}

SCHEMA = {
    'type': 'object', 'required': ['title', 'items'],
    'properties': {
        'title': {'type': 'string'},
        'items': {'type': 'array', 'minItems': 1, 'maxItems': 15, 'items': {
            'type': 'object', 'required': ['label', 'unit', 'choices'],
            'properties': {
                'label': {'type': 'string'},
                'unit': {'type': 'string', 'enum': sorted(UNITS)},
                'choices': {'type': 'array', 'minItems': 1, 'maxItems': 5, 'items': {
                    'type': 'object', 'required': ['group', 'label'],
                    'properties': {'group': {'type': 'string'}, 'label': {'type': 'string'}},
                }},
            },
        }},
    },
}


def normalized(text):
    return str(text).casefold().replace('ё', 'е')


# Single grocery names are often ambiguous to a general language detector.
# Resolve familiar terms before classifying free-form meal requests locally.
ENGLISH_TERMS = set(FAMILY_TERMS) | {normalized(name) for name in ENGLISH_GROUPS.values()} | {
    'milk', 'oil', 'vegetable oil', 'cooking oil', 'egg', 'chicken eggs', 'water',
    'rice', 'pasta', 'fish', 'pork', 'soup', 'borscht', 'borsch', 'salad', 'banana',
    'potato', 'tomato', 'onion', 'flour', 'sugar', 'pepper', 'chicken soup', 'beef soup',
    'apple', 'apples', 'orange', 'oranges', 'avocado', 'garlic', 'carrot', 'sausage',
    'cucumber', 'pancakes', 'porridge', 'oatmeal', 'salt', 'salmon', 'yogurt', 'cream',
}
RUSSIAN_TERMS = set(FAMILY_TERMS.values()) | {normalized(name) for name in ENGLISH_GROUPS} | {
    'масло', 'сыр', 'сок', 'чай', 'плов', 'яйцо', 'суп', 'борщ', 'рыба', 'рис', 'сахар',
    'гречка', 'курица', 'мука', 'кефир', 'мед', 'овсянка', 'купить', 'хочу', 'нужно',
}
for staple in COMPARISON_ITEMS:
    RUSSIAN_TERMS.update(re.findall(r'[а-я]{3,}', normalized(staple.name)))

LANGUAGE_DETECTOR = LanguageDetectorBuilder.from_languages(
    Language.RUSSIAN, Language.ENGLISH, Language.UKRAINIAN, Language.BULGARIAN,
    Language.FRENCH, Language.GERMAN, Language.SPANISH, Language.ITALIAN,
    Language.PORTUGUESE, Language.DUTCH, Language.POLISH, Language.TURKISH,
).build()


def detect_query_language(query):
    phrase = normalized(query.strip())
    # Category codes and numeric quantities do not identify a language.
    words = re.findall(r'[^\W\d_]+', re.sub(r'\b[cс]\s*-?[012]\b', '', phrase))
    if phrase in ENGLISH_TERMS or (words and all(word in ENGLISH_TERMS for word in words)):
        return 'en'
    if phrase in RUSSIAN_TERMS or (words and all(word in RUSSIAN_TERMS for word in words)):
        return 'ru'
    if words and not re.search(r'[^a-zа-я]', ''.join(words)):
        language = LANGUAGE_DETECTOR.detect_language_of(phrase)
        if language == Language.ENGLISH:
            return 'en'
        if language == Language.RUSSIAN:
            return 'ru'
    raise ValueError('Поддерживаются только русский и английский языки. Please use Russian or English.')


def adjective_root(word):
    match = re.fullmatch(r'([а-я]{3,})(?:ый|ий|ая|яя|ое|ее|ые|ие|ого|его|ой|ей|ую|юю|ым|им|ых|их)', word)
    return match[1] if match else None


def product_phrase_head(phrase):
    words = phrase.split()
    if len(words) < 2 or not all(re.fullmatch(r'[а-я]{3,}', word) for word in words):
        return None
    if re.search(r'\b(?:для|на|с|со|без|из|и|или)\b', phrase):
        return None
    return next((word for word in words if not adjective_root(word)), words[0])


def matches_product_phrase(title, phrase):
    """Match all product descriptors, with the head noun at the start of the title."""
    words = phrase.split()
    tokens = re.findall(r'[^\W_]+', normalized(title))
    head = product_phrase_head(phrase)
    if not tokens or not head:
        return False
    roots = [adjective_root(word) for word in words]
    # Catalogs may put an adjective ahead of the actual product noun.
    title_head = next((token for token in tokens if not adjective_root(token)), tokens[0])
    if title_head != head:
        return False
    for word, root in zip(words, roots):
        if word in tokens:
            continue
        if not root:
            return False
        prefixes = (root, root[:-1]) if root.endswith('н') and len(root) >= 5 else (root,)
        if not any(token.startswith(prefix) for token in tokens for prefix in prefixes):
            return False
    return True


class CatalogPlanner:
    def __init__(self, data, model=MODEL):
        self.data = data
        self.model = model
        self.groups = {line['name']: dict(unit=line['unit'], offers=[], category=line['group'])
                       for line in data['lines']}
        for product in data['products']:
            self.groups[product['line']]['offers'].append(product)
        self.catalog = []
        for shop, entries in data['search_index'].items():
            for title, unit, size, listed, price, url, row, estimated, basis in entries:
                if size > 0 and math.isfinite(price) and price > 0:
                    self.catalog.append(dict(shop=shop, title=title, unit=unit, size=size,
                                             listed_size=listed, price=price, rate=price / size,
                                             url=url, row=row, estimated=estimated, basis=basis))
        for name, (unit, first, second, exclude) in EXTRA_GROUPS.items():
            offers = [p for p in self.catalog if p['unit'] == unit
                      and re.search(first, normalized(p['title']))
                      and re.search(second, normalized(p['title']))
                      and not re.search(exclude, normalized(p['title']))]
            self.groups[name] = dict(unit=unit, offers=offers)
        soup_cuts = ('Говядина для бульона (на кости)', 'Говядина для супа (мякоть)')
        self.groups[SOUP_BEEF] = dict(
            unit='kg', 
            offers=[offer for name in soup_cuts for offer in self.groups[name]['offers']])

    def call_model(self, query, language='ru'):
        taxonomy = '\n'.join(f'{name} [{group["unit"]}]' for name, group in self.groups.items())
        system = """Ты помощник по закупкам. Преобразуй запрос покупателя в список нужных продуктов.
Используй названия групп из каталога ниже дословно в choices[].group, даже если пользователь пишет по-английски. Если нужной группы нет, укажи короткое конкретное РУССКОЕ название продукта (2–4 слова), которое можно найти в названиях товаров.
На одну потребность создавай одну позицию; choices — взаимозаменяемые варианты, покупатель выберет один. Не складывай альтернативы как разные ингредиенты.
Для блюда подбери основные ингредиенты без повторов. Не добавляй в названия ингредиентов массу, объём, количество или число порций. Если это список отдельных товаров, не добавляй других ингредиентов. Название из нескольких слов — одна позиция с обязательными уточнениями: «томатный сок» означает только томатный сок, без яблочного и апельсинового; «оливковое масло» — только оливковое масло. Не расширяй уточнённую позицию до общего семейства.
Только для запроса одного блюда на русском языке используй заголовок title «Список продуктов для приготовления: <название блюда>». Для нескольких блюд, отдельных товаров или сочетания блюда с товарами сохрани обычный заголовок без этой вводной фразы.
Поле unit — единица каталога для сопоставления: kg (кг), L (л), egg/piece (штуки), bag (пакетики), roll (рулоны). Фасовку для сравнения выбирает приложение по каталогу.
Масло без уточнения — один продукт с вариантами подсолнечного, оливкового, сливочного и других растительных масел. Для жарки выбирай рафинированные масла.
Говядина для супа — одна позиция с вариантами «Говядина для супа (любые подходящие отрубы)» (первый для сравнения любых подходящих отрубов), «Говядина для бульона (на кости)» и «Говядина для супа (мякоть)». Если указано «без кости», выбирай только мякоть. Для супа никогда не предлагай стейки, тушёнку или фарш как замену сырому мясу, даже отдельным ингредиентом.
Не выдумывай цены, марки, магазины или наличие. Верни только JSON. Поля title, items[].label, choices[].label — понятные человеку названия на языке интерфейса. Язык интерфейса: """ + ('English' if language == 'en' else 'русский') + """.
Каталог групп (название [единица]):\n""" + taxonomy
        messages = [{'role': 'system', 'content': system}]
        messages.append({'role': 'user', 'content': query})
        request = Request(LOCAL_CHAT, data=json.dumps({
            'model': self.model, 'messages': messages, 'format': SCHEMA, 'stream': False,
            'think': False, 'options': {'temperature': 0, 'num_ctx': 8192, 'num_predict': 1600},
        }, ensure_ascii=False).encode(), headers={'Content-Type': 'application/json'})
        with urlopen(request, timeout=180) as response:
            result = json.load(response)
        return json.loads(result['message']['content'])

    def resolve(self, choice, requested_unit):
        canonical = next((name for name in self.groups if normalized(name) == normalized(choice)), None)
        if canonical:
            return canonical, self.groups[canonical]
        # An unknown group may use an ordinary, literal catalog lookup. No
        # model-generated regexes, prices, or links enter the comparison.
        words = re.findall(r'[^\W_]+', normalized(choice))
        offers = [p for p in self.catalog if p['unit'] == requested_unit
                  and words and all(word in re.findall(r'[^\W_]+', normalized(p['title'])) for word in words)]
        return choice, dict(unit=requested_unit, offers=offers)

    def product_variants(self, options, extra_offers=()):
        """Expand eligible offers into comparable named products, preserving unit and source."""
        products = defaultdict(dict)
        for option in options:
            for offer in option['offers']:
                key = catalog_name_key(offer_name(offer['title']))
                key = (REVIEWED_NAMES.get(key, key), offer['unit'])
                products[key].setdefault((offer['shop'], offer['row']), offer)
        for offer in extra_offers:
            key = catalog_name_key(offer_name(offer['title']))
            key = (REVIEWED_NAMES.get(key, key), offer['unit'])
            products[key].setdefault((offer['shop'], offer['row']), offer)
        variants = []
        for key, rows in products.items():
            offers = list(rows.values())
            title = offers[0]['title']
            variants.append(dict(name=title, label=title, unit=key[1], 
                                 offers=offers, specific=True))
        return sorted(variants, key=lambda option: (
            -len({offer['shop'] for offer in option['offers']}), normalized(option['label'])))

    def catalog_family(self, phrase):
        phrase = FAMILY_TERMS.get(phrase, phrase)
        phrase = next((normalized(name) for name, english in ENGLISH_GROUPS.items()
                       if normalized(english) == phrase), phrase)
        # A specific multiword group is safe to resolve as-is. Broader
        # single-word requests can match a group name, category, or title prefix.
        exact = [name for name in self.groups if normalized(name) == phrase]
        if ' ' in phrase:
            if exact:
                return exact, []
            return [], [p for p in self.catalog if matches_product_phrase(p['title'], phrase)]
        if not re.fullmatch(r'[а-яa-z]{3,}', phrase):
            return exact, []
        pattern = FAMILY_PATTERNS.get(phrase, r'\b' + re.escape(phrase) + r'\b')
        names = [name for name, group in self.groups.items()
                 if name in exact or normalized(group.get('category', '')) == phrase
                 or re.search(pattern, normalized(name))]
        # Use the product name's first word for uncategorized products, not
        # occurrences in ingredient lists or unrelated prepared dishes.
        prefix = FAMILY_PATTERNS.get(phrase, r'^' + re.escape(phrase) + r'\b')
        offers = [p for p in self.catalog if re.match(prefix, normalized(p['title']))]
        return names, offers

    def broad_item(self, query, language):
        phrase = ' '.join(re.sub(r'[^\w\s]', ' ', normalized(query)).split())
        phrase = re.sub(r'^(?:купить|хочу|нужно|buy|i want|i need)\s+', '', phrase)
        egg_grade = re.fullmatch(r'(?:(?:куриные\s+)?яйца?|куриное\s+яйцо|eggs?)\s*(?:категори[ия]\s*|grade\s*)?[сc]\s*([0оo12])|(?:grade\s+)?[сc]\s*([0оo12])\s*(?:eggs?|яйца)', phrase)
        if egg_grade:
            grade = (egg_grade[1] or egg_grade[2]).replace('о', '0').replace('o', '0')
            name = f'Куриные яйца С{grade}'
            names, ru_label, en_label = (name,), name, ENGLISH_GROUPS[name]
        elif phrase in {'яйца', 'яйцо', 'куриные яйца', 'куриное яйцо', 'eggs', 'chicken eggs'}:
            names, ru_label, en_label = EGG_FAMILY, 'Куриные яйца', 'Chicken eggs'
        elif phrase in {'масло', 'масла', 'виды масла'}:
            names, ru_label, en_label = OIL_FAMILY, 'Масло', 'Oil and butter'
        elif phrase in {'растительное масло', 'растительные масла', 'oil', 'cooking oil', 'vegetable oil'}:
            names = tuple(name for name in OIL_FAMILY if name not in ('Сливочное масло', 'Топлёное масло (гхи)'))
            ru_label, en_label = 'Растительное масло', 'Cooking oils'
        elif phrase in {'молоко', 'молока', 'milk', 'виды молока'}:
            names, ru_label, en_label = MILK_FAMILY, 'Молоко', 'Milk'
        else:
            names, extra_offers = self.catalog_family(phrase)
            ru_label, en_label = query.strip().capitalize(), query.strip().capitalize()
            options = []
            for name in names:
                group = self.groups[name]
                if group['offers']:
                    options.append(dict(name=name, label=ENGLISH_GROUPS.get(name, name) if language == 'en' else name,
                                        unit=group['unit'], offers=group['offers']))
            if not options and not extra_offers:
                # Preserve a specific catalog request even when its qualifier
                # has no matching offers. Do not substitute the broader family.
                translated = FAMILY_TERMS.get(phrase, phrase)
                head = product_phrase_head(translated)
                family_names, family_offers = self.catalog_family(head) if head else ([], [])
                if names and ' ' in phrase:
                    unit = self.groups[names[0]]['unit']
                elif head and any(adjective_root(word) for word in translated.split()) and (family_names or family_offers):
                    unit = family_offers[0]['unit'] if family_offers else self.groups[family_names[0]]['unit']
                else:
                    return None
                options.append(dict(name=query.strip(), label=ru_label, unit=unit, offers=[]))
            if not options and extra_offers:
                by_unit = defaultdict(list)
                for offer in extra_offers:
                    by_unit[offer['unit']].append(offer)
                for unit, offers in sorted(by_unit.items(), key=lambda pair: -len(pair[1])):
                    options.append(dict(name=query.strip(), label=query.strip().capitalize(), unit=unit,
                                        offers=offers))
                extra_offers = []
            variants = self.product_variants(options, extra_offers)
            return dict(label=en_label if language == 'en' else ru_label, options=options + variants) if options or variants else None
        options = []
        for name in names:
            group = self.groups.get(name)
            if group and group['offers']:
                options.append(dict(name=name, label=ENGLISH_GROUPS.get(name, name) if language == 'en' else name,
                                    unit=group['unit'], offers=group['offers']))
        if not options:
            return None
        return dict(label=en_label if language == 'en' else ru_label,
                    options=options + self.product_variants(options))

    def plan(self, query, language='ru'):
        # Expand broad needs individually in explicit shopping lists. Other
        # parts still go to the model to resolve their modifiers.
        query = re.sub(r'^(?:купить|хочу купить|список покупок|buy|shopping list)\s*:\s*', '', query.strip(), flags=re.I)
        parts = [part.strip() for part in re.split(r'(?<!\d),|,(?!\d)|[:;\n]+|\s+(?:и|and)\s+',
                                                  query, flags=re.I) if part.strip()]
        broad = [self.broad_item(part, language) for part in parts]
        if any(broad):
            remaining = [part for part, item in zip(parts, broad) if item is None]
            planned = self.model_plan(', '.join(remaining), language)['items'] if remaining else []
            items = []
            for item in broad:
                if item is not None:
                    items.append(item)
                elif planned:
                    items.extend(planned)
                    planned = []
            title = items[0]['label'] if len(items) == 1 else query[:160]
            return dict(title=title, items=items)
        return self.model_plan(query, language)

    def model_plan(self, query, language):
        raw = self.call_model(query, language)
        if not isinstance(raw, dict) or not isinstance(raw.get('items'), list) or not 1 <= len(raw['items']) <= 15:
            raise ValueError('Модель не вернула список продуктов.')
        items = []
        for item in raw['items']:
            label, unit, choices = (item.get(k) for k in ('label', 'unit', 'choices'))
            if (not isinstance(label, str) or not label.strip() or unit not in UNITS
                    or not isinstance(choices, list) or not 1 <= len(choices) <= 5):
                raise ValueError('Модель вернула некорректные варианты.')
            options = []
            for choice in choices:
                group_name = choice.get('group') if isinstance(choice, dict) else None
                display = choice.get('label') if isinstance(choice, dict) else None
                if not isinstance(group_name, str) or not group_name.strip() or len(group_name) > 160:
                    raise ValueError('Модель вернула некорректное название.')
                name, group = self.resolve(group_name, unit)
                if any(option['name'] == name for option in options):
                    continue
                display = ENGLISH_GROUPS.get(name, display) if language == 'en' else display
                options.append(dict(name=name, label=str(display or name)[:160], unit=group['unit'], offers=group['offers']))
            items.append(dict(label=label[:160], options=options))
        # A model occasionally duplicates a meat choice as another ingredient.
        # For soup with whole beef, preserve the selected cuts and discard
        # incompatible beef alternatives unless explicitly requested.
        intent = normalized(query)
        if (re.search(r'суп|борщ|бульон|soup|borsch|broth', intent)
                and re.search(r'говядин|говяж|beef', intent)
                and not re.search(r'фарш|mince|ground beef|meatball|фрикадел', intent)):
            for item in items:
                item['options'] = [o for o in item['options'] if not re.search(
                    r'говяжий фарш|стейки говяжьи|тушенка|говядина тушен', normalized(o['name']))]
            items = [item for item in items if item['options']]
        if not items:
            raise ValueError('Не найдено подходящих групп продуктов. Уточните запрос.')
        for item in items:
            # The model controls which types are suitable. The complete list
            # of exact products within those types is resolved from the catalog.
            item['options'].extend(self.product_variants(item['options']))
        title = str(raw.get('title', query))
        if language == 'ru':
            title = re.sub(r'^(Список продуктов для приготовления)\s*:?\s+(?=\S)', r'\1: ', title, flags=re.I)
        return dict(title=title[:160], items=items)


def serve(port, model):
    data = analyze(ROOT / 'product_lists', include_unknown_stock=True)
    planner = CatalogPlanner(data, model)
    page = render_page(data,
                       smart_panel=(ROOT / 'smart_search' / 'panel.html').read_text(encoding='utf-8'),
                       smart_script=(ROOT / 'smart_search' / 'ui.js').read_text(encoding='utf-8')).encode()

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, content, content_type='application/json; charset=utf-8'):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(content)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            if self.path in ('/', '/grocery_dashboard.html'):
                self.send(200, page, 'text/html; charset=utf-8')
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path != '/api/plan':
                self.send_error(404)
                return
            # Only same-origin browser requests may invoke the local model.
            if self.headers.get('Origin') not in (None, f'http://127.0.0.1:{port}'):
                self.send_error(403)
                return
            try:
                size = int(self.headers.get('Content-Length', 0))
                if not 0 < size <= 16000:
                    raise ValueError('Запрос слишком длинный.')
                body = json.loads(self.rfile.read(size))
                query = body.get('query', '')
                if not isinstance(query, str) or not 0 < len(query.strip()) <= 500:
                    raise ValueError('Введите запрос длиной до 500 символов.')
                language = detect_query_language(query)
                result = planner.plan(query.strip(), language)
                result['language'] = language
                self.send(200, json.dumps(result, ensure_ascii=False, allow_nan=False).encode())
            except (URLError, TimeoutError):
                self.send(503, json.dumps({'error': 'Локальная модель недоступна. Проверьте Ollama и модель ' + model}, ensure_ascii=False).encode())
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                self.send(422, json.dumps({'error': str(error)}, ensure_ascii=False).encode())

    print(f'Greedy Toad · {model} · http://127.0.0.1:{port}', flush=True)
    ThreadingHTTPServer(('127.0.0.1', port), Handler).serve_forever()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--model', default=MODEL)
    args = parser.parse_args()
    if args.model.endswith(':cloud'):
        parser.error('This dashboard only supports local models.')
    try:
        serve(args.port, args.model)
    except KeyboardInterrupt:
        pass
