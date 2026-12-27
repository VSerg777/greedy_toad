"""Deterministic product-title search. The catalog supplies every returned offer."""
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from difflib import get_close_matches


# Keep all constraints separate from approximate word matching. In particular
# "без сахара" must never match "с сахаром" through a shared word stem.
PACK = re.compile(r'(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(кг|мл|гр|г|л|kg|ml|g|l|шт|pcs?)\b', re.I)
PERCENT = re.compile(r'(?<![\d.,])(\d+(?:[.,]\d+)?)\s*%')
LIMIT = re.compile(r'(?:\bдо\b|\bup to\b|\bunder\b|<=?)\s*(\d+(?:[.,]\d+)?)\s*(?:₽|руб\w*|rub(?:les?)?|р\.?)?(?!\w)')
PROPERTIES = {
    'lactose': r'\b(?:без\s*лактоз\w*|lactose[ -]?free)\b',
    'sugar': r'\b(?:без\s+сахара|без\s+добавления\s+сахара|sugar[ -]?free|no sugar)\b',
    'gluten': r'\b(?:без\s*глютен\w*|без\s+глютена|gluten[ -]?free)\b',
    'scent': r'\b(?:без\s+(?:отдушки|запаха)|неароматизирован\w*|unscented|fragrance[ -]?free)\b',
    'frying': r'\b(?:для жарки|для фритюра|for frying|frying oil)\b',
}
UNITS = {'г': ('kg', .001), 'кг': ('kg', 1), 'мл': ('L', .001), 'л': ('L', 1), 'шт': ('piece', 1)}
UNITS.update({a: UNITS[b] for a, b in {'гр':'г', 'g':'г', 'kg':'кг', 'ml':'мл', 'l':'л',
                                        'pc':'шт', 'pcs':'шт'}.items()})


def fold(text):
    return text.casefold().replace('ё', 'е')


def quantity(match):
    unit, scale = UNITS[match[2].lower()]
    return unit, float(match[1].replace(',', '.')) * scale


def property_matches(title, key):
    if re.search(PROPERTIES[key], title):
        return True
    if key == 'frying':
        return bool(re.search(r'\bрафинирован\w*', title) and not re.search(
            r'нерафинир|холодн\w* отжим|extra virgin|первого отжима', title))
    return key == 'lactose' and bool(re.search(r'безлактоз|лактоз[аы]? 0%', title))


@dataclass(frozen=True)
class ProductRequest:
    name: str
    percent: float | None
    size: tuple | None
    budget: float | None
    properties: tuple

    @property
    def restricted(self):
        return self.percent is not None or self.size is not None or self.budget is not None or bool(self.properties)

    def accepts(self, offer):
        title = fold(offer['title'])
        if self.budget is not None and offer['price'] > self.budget:
            return False
        if self.percent is not None:
            labels = {float(m[1].replace(',', '.')) for m in PERCENT.finditer(title)}
            if labels != {self.percent} or re.search(r'\d\s*[-–]\s*\d+(?:[.,]\d+)?\s*%', title):
                return False
        if self.size:
            unit, expected = self.size
            if unit == 'piece' and offer['unit'] == 'egg':
                unit = 'egg'
            if offer.get('estimated'):
                # Require the declared quantity, never a density-derived approximation.
                if self.size not in {quantity(m) for m in PACK.finditer(fold(offer.get('listed_size') or ''))}:
                    return False
            elif offer['unit'] != unit or not math.isclose(offer['size'], expected):
                return False
        return all(property_matches(title, key) for key in self.properties)


def parse_request(query):
    phrase = fold(query.strip())
    budget = LIMIT.search(phrase)
    phrase = LIMIT.sub(' ', phrase)
    percent = PERCENT.search(phrase)
    phrase = PERCENT.sub(' ', phrase)
    size = PACK.search(phrase)
    phrase = PACK.sub(' ', phrase)
    properties = tuple(key for key, pattern in PROPERTIES.items() if re.search(pattern, phrase))
    for prop in properties:
        phrase = re.sub(PROPERTIES[prop], ' ', phrase)
    if 'frying' in properties and phrase.strip() in ('масло', 'oil'):
        phrase = 'растительное масло'
    phrase = ' '.join(phrase.strip(' ,.-').split())
    return ProductRequest(
        name=phrase, percent=float(percent[1].replace(',', '.')) if percent else None,
        size=quantity(size) if size else None,
        budget=float(budget[1].replace(',', '.')) if budget else None, properties=properties,
    )


# Reviewed brand spellings. Apply the same key to the title and query.
BRANDS = {
    'монарх': 'monarch', 'макфа': 'makfa', 'нескафе': 'nescafe',
    'липтон': 'lipton', 'пепси': 'pepsi', 'данон': 'danone',
}


def tokens(text):
    return [BRANDS.get(t, t) for t in re.findall(r'[а-яa-z0-9]+', fold(text))]


class NameIndex:
    """Intersect the postings of all words, reserving approximate matches for suggestions."""
    def __init__(self, catalog):
        self.catalog = catalog
        self.postings = defaultdict(list)
        for i, offer in enumerate(catalog):
            for token in set(tokens(offer['title'])):
                self.postings[token].append(i)

    def matches(self, phrase):
        words = [w for w in tokens(phrase) if w not in ('для', 'с', 'и', 'на', 'of', 'the', 'for', 'and')]
        if not words or (len(words) == 1 and len(words[0]) < 4):
            return []
        lists = sorted((self.postings.get(w, ()) for w in words), key=len)
        rows = set(lists[0])
        for postings in lists[1:]:
            rows.intersection_update(postings)
            if not rows:
                return []
        if len(words) == 1:
            # One-word brand searches should behave like the brand on its own shelf.
            # Do not match incidental ingredients in prepared foods.
            rows = {i for i in rows if words[0] in tokens(self.catalog[i]['title'])[:3]}
        return [self.catalog[i] for i in sorted(rows)]

    def correction(self, phrase):
        words = tokens(phrase)
        if not 1 <= len(words) <= 5:
            return None
        missing = [w for w in words if w not in self.postings and len(w) >= 5 and w.isalpha()]
        if len(missing) != 1:
            return None
        word = missing[0]
        # Only suggest a one-letter edit. Prefer the common spelling in a tie.
        vocabulary = (key for key in self.postings if abs(len(word) - len(key)) <= 1 and key[0] == word[0])
        choices = get_close_matches(word, vocabulary, n=10, cutoff=.78)
        choices = [key for key in choices if one_edit(word, key)]
        if not choices:
            return None
        return word, max(choices, key=lambda key: len(self.postings[key]))


def one_edit(a, b):
    if len(a) > len(b):
        a, b = b, a
    if len(b) - len(a) > 1:
        return False
    i = next((i for i in range(len(a)) if a[i] != b[i]), len(a))
    if len(a) != len(b):
        return a[i:] == b[i+1:]
    return a[i+1:] == b[i+1:] or (a[i:i+2] == b[i:i+2][::-1] and a[i+2:] == b[i+2:])
