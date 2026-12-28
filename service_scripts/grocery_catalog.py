"""Catalog imports, price comparisons and page template for the smart dashboard."""
import argparse
import ast
import base64
import csv
import json
import math
import re
import sys
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from itertools import combinations
from pathlib import Path
from statistics import mean, median

if __name__ == '__main__' and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from service_scripts.catalog_groups import (
    FRESH_GROUPS, NEW_ITEMS, VEGETABLE_SECTION, Staple, classify_extra,
    counted_variants, is_fresh, product_department,
)


def egg_staple(grade):
    code = '[0оo]' if grade == 0 else str(grade)
    return Staple(f'Куриные яйца С{grade}', 'Яйца', 'egg', 10,
                  rf'^(?=.*\b[сc]\s*-?\s*{code}\b)(?:яйц[оа]\b.*\bкурин|курин\w*\s+яйц[оа]\b)')


# Illustrative quantities are editable here. A product can enter only one line.
STAPLES = [
    Staple('Нарезной батон', 'Хлеб', 'kg', .4, r'^батон\b', r'отруб|горчич|изюм|сдоб'),
    Staple('Бородинский хлеб', 'Хлеб', 'kg', .5, r'^хлеб\b.*бородинск'),
    Staple('Пшеничный тостовый хлеб', 'Хлеб', 'kg', .5, r'^хлеб\b.*тостов', r'ржан|зерн|изюм|отруб'),
    Staple('Зерновой хлеб', 'Хлеб', 'kg', .5, r'^хлеб\b.*(?:зернов|мультизлак|\d+\s*злак)'),
    Staple('Молоко', 'Молочные продукты', 'L', 2, r'^молоко\b', r'сгущ|сухое|кокос|соев|миндаль|овсян|рисов|гречнев'),
    Staple('Сливочное масло', 'Молочные продукты', 'kg', .18, r'^масло\b.*сливоч', r'спред|растительн'),
    egg_staple(1),
    Staple('Подсолнечное масло', 'Бакалея', 'L', 1, r'^масло .*подсолнеч', r'нерафинир|добав|экстракт|аромат|оливков'),
    Staple('Гречка', 'Бакалея', 'kg', .5, r'^(гречка\b|крупа гречневая)', r'хлопья|зелен|продел|с гриб|с овощ'),
    Staple('Длиннозёрный рис', 'Бакалея', 'kg', .5, r'^рис .*длиннозер', r'басмати|жасмин|бурый|смесь'),
    Staple('Пшеничная мука', 'Бакалея', 'kg', 1, r'^мука .*(пшенич|щедрый год высшего сорта)', r'цельнозер|блин|олад'),
    Staple('Сахар-песок', 'Бакалея', 'kg', .5, r'^сахар[- ].*песок', r'тростник|коричнев'),
    Staple('Курица (филе)', 'Мясо', 'kg', 1,
           r'^(?:(?:филе (?:цыпленка|куриное)|филе грудки\b.*курин)|мясо цыплят\b.*филе грудки)',
           r'су[ -]вид|запеч|копчен|маринад|в собственном соку|в соусе|жарен|слайс|медальон|с грибами|с картофелем|под сыр|с гарниром'),
    *[Staple(label, 'Мясо', 'kg', 1, pattern, r'индей|утк|копчен|гриль|маринад|в соусе|запеч|жарен|томлен|к пиву|паниров')
      for label, pattern in [
          ('Курица целая', r'^тушка\b.*(?:цыпл|курин)'),
          ('Куриная грудка', r'^грудка\b.*(?:цыпл|курин|цб\b)'),
          ('Куриная голень', r'^голен[ьи]\b.*(?:цыпл|курин|цб\b)'),
          ('Куриное бедро', r'^бедр[оа]\b.*(?:цыпл|курин|цб\b)'),
          ('Куриные крылья', r'^крыл(?:о|ья|ышки)\b.*(?:цыпл|курин|первая свежесть)'),
      ]],
    Staple('Куриный фарш', 'Мясо', 'kg', 1,
           r'^фарш(?:\s+из\s+птицы\s+пестречинка\b|\b.*(?:курин|цыпл|из филе грудки))',
           r'индей|свин|говяж|котлетн|^(?!фарш\s+цыпляткино\s+из\s+птицы\b).*заморож'),
    Staple('Свиной фарш', 'Мясо', 'kg', 1, r'^фарш\b.*свин', r'говя|индей|курин|со специ|заморож'),
    Staple('Говяжий фарш', 'Мясо', 'kg', 1, r'^фарш\b.*\b(?:говяж|говядин)',
           r'свин|курин|индей|баран|заморож|растительн'),
    Staple('Свинина (охлаждённые отрубы)', 'Мясо', 'kg', 1,
           r'^(?:лопатка|окорок|карбонад|шейка|шея|вырезка)\b.*\bсвин',
           r'маринад|в соусе|копчен|запеч|на кости'),
    Staple('Картофель', VEGETABLE_SECTION, 'kg', 2, r'^картофель\b', r'\bбатат|\bкартофель\s+сладкий\b'),
    Staple('Репчатый лук', VEGETABLE_SECTION, 'kg', .5, r'^лук(?: репчатый|-репка| фермерский)\b'),
    Staple('Морковь', VEGETABLE_SECTION, 'kg', .5, r'^морковь\b'),
    Staple('Белокочанная капуста', VEGETABLE_SECTION, 'kg', 1, r'^капуста белокочанная\b'),
    Staple('Свёкла', VEGETABLE_SECTION, 'kg', .5, r'^свекла\b'),
    Staple('Огурцы', VEGETABLE_SECTION, 'kg', 1, r'^огур(?:ец|цы)\b'),
    Staple('Помидоры черри', VEGETABLE_SECTION, 'kg', .5, r'^(?:томаты?|помидоры?)\b.*\b(?:черри|cherry)\b'),
    Staple('Помидоры', VEGETABLE_SECTION, 'kg', .5, r'^(?:томаты?|помидоры?)\b', r'\b(?:черри|cherry)\b'),
]
BORSCH = ['Картофель', 'Белокочанная капуста', 'Репчатый лук', 'Морковь', 'Чеснок']
OKROSHKA = ['Варёная колбаса', 'Картофель', 'Куриные яйца С1', 'Огурцы', 'Редис', 'Зелёный лук', 'Укроп']
BASKETS = {
    'Default': [staple.name for staple in STAPLES if staple.name not in ('Куриная грудка', 'Свинина (охлаждённые отрубы)', 'Свиной фарш', 'Куриные крылья')],
    'Борщ по Минсельхозовски': BORSCH,
    'Полу-Борщ (с курицей)': BORSCH + ['Соль', 'Сметана', 'Помидоры', 'Курица (филе)'],
    'Борщ (с говядиной)': BORSCH + ['Помидоры', 'Соль', 'Сметана', 'Говядина'],
    'Котлетка с пюрешкой': ['Картофель', 'Сливочное масло', 'Говяжий фарш', 'Репчатый лук',
                            'Нарезной батон', 'Молоко', 'Куриные яйца С1', 'Соль', 'Чёрный перец', 'Подсолнечное масло'],
    'Гречка по купечески': ['Гречка', 'Свинина (охлаждённые отрубы)', 'Репчатый лук', 'Морковь',
                            'Чеснок', 'Подсолнечное масло', 'Смесь перцев', 'Сливочное масло'],
    'Макарошки (стоят везде одинаково (С)) с фаршиком': ['Макароны', 'Говяжий фарш', 'Репчатый лук', 'Соль', 'Чёрный перец'],
    'Окрошка (на квасе 👍)': OKROSHKA + ['Квас'],
    'Окрошка (на кефире 👎)': OKROSHKA + ['Кефир', 'Газированная вода'],
    'Шакшука': ['Репчатый лук', 'Сладкий перец', 'Перец чили', 'Чеснок', 'Помидоры', 'Куриные яйца С1'],
    'Жульен с курицей и грибами': ['Курица (филе)', 'Сливки', 'Шампиньоны', 'Сыр', 'Репчатый лук', 'Соль', 'Чёрный перец'],
}
# Each recipe ingredient has a common comparison quantity across shops.
RECIPE_ITEMS = [
    Staple('Чеснок', VEGETABLE_SECTION, 'kg', 1, r'^чеснок\b', r'сушен|терты|измельчен|копчен|молот'),
    Staple('Стейки говяжьи', 'Стейки', 'kg', 1, r'^стейк\b.*(?:говяж|говядин|стриплойн|рибай|дэнвер|фленк)', r'индей|свин|курин|утк|рыб|форел|зубат|копчен|тушен|запеч|на пару'),
    Staple('Говядина', 'Мясо', 'kg', 1, r'^(?:(?:мякоть|гуляш|азу|вырезка|лопатка)\b.*(?:говяж|говядин)|говядина\b.*охлажден)', r'индей|свин|курин|копчен|томлен|тушен|маринад|запеч|перечн|соус|соев'),
    Staple('Соль', 'Соль и специи', 'kg', 1, r'^соль\b', r'посуд|ванн|скраб|дезод|никотин|приправа|со специя|epsom|с пряност|с чесноком'),
    Staple('Сметана', 'Молочные продукты', 'kg', .2, r'^сметана\b'),
    Staple('Тунец консервированный', 'Консервы', 'kg', .2, r'^тунец\b', r'заморож|стейк|сушен|копчен|охлажден|в желе|с дымком|с овощами|с кускусом|с рисом|в .*соусе|^тунец филе$'),
    Staple('Каперсы', 'Консервы', 'kg', .1, r'^(?:каперсы|плоды каперсов)\b'),
    Staple('Анчоусы', 'Рыба и морепродукты', 'kg', .1, r'^анчоус', r'сушен|из филе кильки'),
    Staple('Оливковое масло', 'Бакалея', 'L', .5, r'^масло\b.*оливков', r'смесь|подсолнеч|космет'),
    Staple('Лимон', 'Фрукты', 'kg', .2, r'^лимоны?\b', r'сахар|протерт|имбир|сушен'),
    Staple('Чёрный перец', 'Соль и специи', 'kg', .1, r'^(?:перец|приправа)\b.*черн.*(?:молот|горош)|^перец\b.*(?:молот|горош).*черн'),
    Staple('Смесь перцев', 'Соль и специи', 'kg', .1, r'^(?:смесь перцев|приправа\b.*смесь перцев)'),
    Staple('Макароны', 'Бакалея', 'kg', .5, r'^(?:макароны|изделия макаронные|спагетти)\b', r'готов|соус|быстрого|с сыром'),
    Staple('Варёная колбаса', 'Колбасные изделия', 'kg', .5, r'^колбаса\b.*варен', r'копчен|жарен'),
    Staple('Редис', VEGETABLE_SECTION, 'kg', .5, r'^редис(?:ка)?\b', r'дайкон|семена'),
    Staple('Зелёный лук', VEGETABLE_SECTION, 'kg', .1, r'^(?:лук\b.*зелен|зеленый лук)', r'заморож|сушен'),
    Staple('Укроп', VEGETABLE_SECTION, 'kg', .1, r'^укроп\b', r'заморож|сушен|семена'),
    Staple('Квас', 'Напитки', 'L', 1, r'^квас\b', r'сусло|сухой|концентрат'),
    Staple('Кефир', 'Молочные продукты', 'L', 1, r'^кефир\b'),
    Staple('Газированная вода', 'Напитки', 'L', 1, r'^вода\b.*газ', r'негаз|со вкусом|аромат|лимон|сок'),
    Staple('Сладкий перец', VEGETABLE_SECTION, 'kg', .5, r'^перец\b(?:(?:.*(?:сладк|болгарск|ласточка|рамиро))| (?:красный|желтый|оранжевый|микс)\b(?!.*(?:остр|чили|горьк)))', r'молот|сушен|маринов|горошк|заморож'),
    Staple('Перец чили', VEGETABLE_SECTION, 'kg', .1, r'^перец\b.*(?:чили|острый)', r'молот|сушен|маринов|консерв|солен|заморож'),
    Staple('Сливки', 'Молочные продукты', 'L', .2, r'^сливки\b', r'сухие|взбит|растительн|кокос|сгущ'),
    Staple('Шампиньоны', VEGETABLE_SECTION, 'kg', .5, r'^(?:грибы (?:\w+ ){0,3})?шампиньоны\b', r'консерв|маринов|заморож|стерилиз|в рассоле|в банке'),
    Staple('Сыр', 'Молочные продукты', 'kg', .2, r'^сыр\b.*(?:российск|голландск|гауда|тильзитер|пошехонск|эдам)', r'плавлен|соус|копчен'),
]
SPECIAL_TYPES = [
    ('Кокосовые сливки', r'^сливки\b.*кокос'),
    ('Сгущённые сливки', r'^сливки\b.*сгущ'),
    ('Маринованные огурцы', r'^огурцы\b.*(?:маринов|корнишоны медовые)'),
    ('Солёные огурцы', r'^огурцы\b.*солен'),
    ('Протёртые томаты', r'^(?:томаты|мякоть томатов)\b.*(?:протерт|пассата)'),
    ('Консервированные шампиньоны', r'^(?:грибы\b.*)?шампиньоны\b.*(?:консерв|маринов|стерилиз|тещины грибочки|lorado)'),
]
SPECIAL_ITEMS = [
    Staple(name + suffix, 'Консервы', unit, .5, pattern)
    for name, pattern in SPECIAL_TYPES
    for unit, suffix in [('kg', ' (по весу)'), ('L', ' (по объёму)')]
]
# Additional categories remain available to custom baskets and themed selections.
EXTRA_ITEMS = [
    Staple('Чёрный чай', 'Чай и кофе', 'kg', .1, r'^чай\b.*черн', r'холодн|напиток|готовый'),
    Staple('Зелёный чай', 'Чай и кофе', 'kg', .1, r'^чай\b.*зелен', r'холодн|напиток|готовый'),
    Staple('Травяной и фруктовый чай', 'Чай и кофе', 'kg', .1, r'^(?:чай\b.*(?:травян|фруктов|каркаде|иван)|иван-чай\b)', r'холодн|напиток|готовый|черн|зелен'),
    Staple('Кофе растворимый', 'Чай и кофе', 'kg', .1, r'^кофе\b.*(?:растворим|сублимир)', r'3\s*в\s*1|капучино|латте|напиток|2\s*в\s*1'),
    Staple('Кофе молотый', 'Чай и кофе', 'kg', .1, r'^кофе\b.*молот', r'растворим|капсул|дрип'),
    Staple('Кофе в зёрнах', 'Чай и кофе', 'kg', .1, r'^кофе\b.*зерн', r'растворим'),
    Staple('Какао-порошок', 'Чай и кофе', 'kg', .1, r'^какао[- ]порошок\b'),
    Staple('Какао-напиток сухой', 'Чай и кофе', 'kg', .1, r'^какао\b.*(?:напиток|быстрорастворим)', r'порошок'),
    Staple('Шоколад молочный', 'Сладости', 'kg', .1, r'^шоколад\b.*молоч', r'горьк|темн|белый'),
    Staple('Шоколад тёмный и горький', 'Сладости', 'kg', .1, r'^шоколад\b.*(?:темн|горьк)'),
    Staple('Шоколад белый', 'Сладости', 'kg', .1, r'^шоколад\b.*белый', r'молоч|горьк|темн'),
    Staple('Шоколадные конфеты', 'Сладости', 'kg', .1, r'^конфеты\b.*(?:шоколад|глазир|трюфел|пралине)', r'карамель'),
    Staple('Карамель и леденцы', 'Сладости', 'kg', .1, r'^(?:карамель|леденцы)\b'),
    Staple('Печенье', 'Сладости', 'kg', .1, r'^печенье\b'),
    Staple('Вафли', 'Сладости', 'kg', .1, r'^вафли\b', r'заморож'),
    Staple('Пряники', 'Сладости', 'kg', .1, r'^пряники\b'),
    Staple('Зефир', 'Сладости', 'kg', .1, r'^зефир\b'),
    Staple('Мармелад', 'Сладости', 'kg', .1, r'^мармелад\b'),
    Staple('Халва', 'Сладости', 'kg', .1, r'^халва\b'),
    Staple('Мёд', 'Сладости', 'kg', .1, r'^мед\b', r'с орех|с грецк|сбитень|прополис|крем|с добав'),
    Staple('Джем и варенье', 'Сладости', 'kg', .1, r'^(?:джем|варенье|конфитюр)\b'),
    Staple('Творог', 'Молочные продукты', 'kg', .2, r'^творог\b', r'зерно|с наполн|с изюм|с кураг|с груш|с клубн|с вишн|с шокол'),
    Staple('Йогурт густой', 'Молочные продукты', 'kg', .2, r'^йогурт\b', r'питьев'),
    Staple('Сок яблочный', 'Напитки', 'L', 1, r'^сок\b.*яблок', r'мульти|морков|вишн|груш|персик|виноград|тыкв|сельдер'),
    Staple('Сок апельсиновый', 'Напитки', 'L', 1, r'^сок\b.*апельсин', r'мульти|яблок|манго|грейпфрут'),
    Staple('Овсяные хлопья', 'Бакалея', 'kg', .5, r'^(?:хлопья\b.*овсян|овсяные хлопья|геркулес\b)', r'смесь|с фрукт|с ягод'),
    Staple('Манная крупа', 'Бакалея', 'kg', .5, r'^(?:крупа манная|манная крупа|манка)\b'),
    Staple('Пшённая крупа', 'Бакалея', 'kg', .5, r'^(?:пшено|крупа пшенная)\b'),
    Staple('Яблоки', 'Фрукты', 'kg', 1, r'^яблок[ои]\b', r'сушен|чипсы|пюре'),
    Staple('Бананы', 'Фрукты', 'kg', 1, r'^бананы?\b', r'сушен|чипсы'),
    Staple('Апельсины', 'Фрукты', 'kg', 1, r'^апельсины?\b', r'сушен|чипсы'),
    Staple('Мандарины', 'Фрукты', 'kg', 1, r'^мандарины?\b', r'сушен|чипсы'),
    Staple('Груши', 'Фрукты', 'kg', 1, r'^груш[аи]\b', r'сушен|чипсы'),
]
CANNED_ITEMS = [
    Staple('Кукуруза консервированная', 'Консервы', 'kg', .5, r'^кукуруза\b', r'почат|заморож|палоч|мука|крупа|попкорн'),
    Staple('Горошек консервированный', 'Консервы', 'kg', .5, r'^(?:горошек|горошек зеленый)\b', r'заморож|сушен'),
    Staple('Фасоль консервированная', 'Консервы', 'kg', .5, r'^фасоль\b.*(?:консерв|в .*соусе|в собственном соку|в томат|в рассоле)', r'стручков|заморож'),
    Staple('Тушёнка', 'Консервы', 'kg', .5, r'^(?:(?:говядина|свинина)\b.*тушен|тушенка\b.*(?:говядин|свинин))'),
    Staple('Сардины консервированные', 'Консервы', 'kg', .2, r'^сардин[аы]\b', r'заморож|сушен|копчен|пресерв'),
    Staple('Сайра консервированная', 'Консервы', 'kg', .2, r'^сайра\b', r'заморож|сушен|копчен|пресерв'),
    Staple('Шпроты', 'Консервы', 'kg', .2, r'^шпроты\b', r'паштет'),
    Staple('Печень трески', 'Консервы', 'kg', .1, r'^печень трески\b', r'паштет'),
]
READY_TEA = Staple('Готовый чайный напиток', 'Напитки', 'L', 1, r'^(?:чай\b|напиток\b.*ча)')
TEA_BAGS = [
    Staple('Чёрный чай в пакетиках', 'Чай и кофе', 'bag', 25, r'^чай\b.*черн'),
    Staple('Зелёный чай в пакетиках', 'Чай и кофе', 'bag', 25, r'^чай\b.*зелен'),
    Staple('Травяной и фруктовый чай в пакетиках', 'Чай и кофе', 'bag', 25, r'^(?:чай\b|иван-чай\b)'),
]

NON_FOOD_BASKETS = {
    'Для дома и уборки': [
        ('Средство для ручного мытья посуды', 'L', .5, r'^(?:гель|средство)\b.*мытья посуды', r'посудомоеч'),
        ('Гель для стирки цветного белья', 'L', 1, r'^гель\b(?=.*стирк).*(?:цветн|color\b|колор)', 'универсальн|universal|детск|посуд'),
        ('Губки для посуды', 'piece', 5, r'^губк[аи]\b.*посуд', r'металл|сталь'),
        ('Мешки для мусора 60 л', 'piece', 20, r'^(?:мешки|пакеты)\b.*мусор.*(?<!\d)60\s*л\b', ''),
        ('Трёхслойная туалетная бумага', 'roll', 4, r'^(?:туалетная бумага|бумага\b.*туалетная).*\b3[- ]?сло', r'влажн'),
        ('Двухслойные бумажные полотенца', 'roll', 2, r'^(?:бумажные полотенца|полотенца\b.*бумажные).*\b2[- ]?сло', ''),
    ],
    'Красота и гигиена': [
        ('Шампунь', 'L', .4, r'^шампунь\b', r'сухой|детск|солнышко|бальзам|\d\s*в\s*1|для тела|кошек|котят|собак|щенк|антипаразитар'),
        ('Гель для душа', 'L', .5, r'^гель\b.*для душа', r'шампунь|детск|\d\s*в\s*1'),
        ('Зубная паста (по объёму)', 'L', .1, r'^зубная паста\b', r'детск|\bkids\b|\bjunior\b|доктор заяц'),
        ('Крем для рук', 'L', .1, r'^крем\b.*для рук', ''),
        ('Молочко для тела', 'L', .2, r'^молочко\b.*для тела', ''),
    ],
    'Для питомцев': [
        ('Сухой корм для взрослых кошек', 'kg', .5, r'^(?=.*\bсухой\b)(?=.*\b(?:кошек|котов)\b)(?:сухой )?(?:полнорационный )?корм\b', r'котят|стерилиз|чувствител|лечебн'),
        ('Влажный корм для взрослых кошек', 'kg', .075, r'^(?=.*\b(?:кошек|котов)\b)(?=.*(?:влажный|в желе|в соусе|паштет|рагу))(?:влажный )?корм\b', r'сухой|котят|стерилиз|чувствител|лечебн'),
        ('Влажный корм для взрослых собак', 'kg', .085, r'^(?=.*\bсобак\b)(?=.*(?:влажный|в желе|в соусе|паштет|рагу))(?:влажный )?корм\b', r'сухой|щенк|лечебн'),
        ('Комкующийся наполнитель для кошачьего туалета', 'kg', 4, r'^наполнитель\b.*комкующ', ''),
    ],
}
NON_FOOD_ITEMS = [Staple(name, basket, unit, quantity, pattern, exclude)
                  for basket, items in NON_FOOD_BASKETS.items()
                  for name, unit, quantity, pattern, exclude in items]
COMPARISON_ITEMS = (*STAPLES, egg_staple(0), egg_staple(2), *RECIPE_ITEMS, *EXTRA_ITEMS, *CANNED_ITEMS, *NON_FOOD_ITEMS)
PIECES = counted_variants((*COMPARISON_ITEMS, *NEW_ITEMS))
CATALOG_ITEMS = (*COMPARISON_ITEMS, *SPECIAL_ITEMS, READY_TEA, *TEA_BAGS, *NEW_ITEMS, *PIECES.values())
NON_FOOD_CATEGORIES = {
    'Для дома и уборки': (r'household goods|personal care|laundry and cleaning|бытовая химия|'
                         r'кухня, дом, дача|бумага и салфетки|стирка и уборка|полезные мелочи|личная гигиена|пятерочка» выручает'),
    'Красота и гигиена': r'personal care|гигиена|уход для волос|для лица и тела|пятерочка» выручает',
    'Для питомцев': r'pet supplies|для животных|пятерочка» выручает',
}

def tea_bag_count(name, field):
    if not re.match(r'^(?:чай\b|иван-чай\b)', name):
        return None
    if any(amount(m)[0] == 'L' for m in re.finditer(MEASURE, field.lower() + ' ' + name)):
        return None
    count = re.search(r'(\d+)\s*(?:пак(?:ет(?:ик)?(?:ов|а|и)?)?|пир(?:амид\w*)?|саш[еэ]?|шт)\b', name + ' ' + field.lower())
    if not count:
        count = re.search(r'(\d+)\s*[*хx×]\s*\d+(?:[.,]\d+)?\s*г\b', name)
    return int(count[1]) if count and int(count[1]) > 0 else None

SHOPS = {
    'Chizhik': ('plu', 'price', 'weight', 'parent_category', 'in_stock', 'True'),
    'Magnit': ('product_url', 'price_rub', 'weight_or_volume', 'category', 'stock_status', 'in_stock'),
    '5_Ka': ('plu', 'price', 'weight', 'parent_category', 'in_stock', 'True'),
}
SHARED_PLU_SHOPS = frozenset(('Chizhik', '5_Ka'))
SHOP_NAMES = {
    "Lenta": "Лента",
    "Perekrestok": "Перекрёсток",
    "Chizhik": "Чижик",
    "Magnit": "Магнит",
    "5_Ka": "Пятёрочка",
    "Bristol": "Бристоль",
    "Hochu": "Хочу ещё!",
    "KB": "Красное&Белое",
    "Portmarket": "Порт Маркет",
    "Rusalka": "Русалка"
}
FILES = {
    'Chizhik': 'CHIZHIK_ALL_PRODUCTS.csv',
    'Magnit': 'Magnit_ALL_PRODUCTS.csv',
    '5_Ka': '5_KA_ALL_PRODUCTS.csv',
}
STOCKED_PLU_CATALOGS = frozenset(('Lenta', 'Perekrestok', 'Bristol', 'Hochu', 'Portmarket', 'Rusalka'))
LEGACY_HOCHU = 'hochu_products.csv'
# Temporarily exclude these sources from all dashboard tabs and exports.
PAUSED_SHOPS = frozenset({"Perekrestok"})
ADDITIONAL_CATALOGS = {
    'Lenta': ('LENTA_ALL_PRODUCTS.csv', 'parent_category'),
    'Perekrestok': ('PEREKRESTOK_ALL_PRODUCTS.csv', 'parent_category'),
    'Bristol': ('BRISTOL_ALL_PRODUCTS.csv', 'parent_category'),
    'Hochu': ('HOCHU_ALL_PRODUCTS.csv', 'parent_category'),
    'Rusalka': ('RUSALKA_ALL_PRODUCTS.csv', 'parent_category'),
    'KB': ('KB_ALL_PRODUCTS.csv', 'category'),
    'Portmarket': ('PORTMARKET_ALL_PRODUCTS.csv', 'parent_category'),
}
LENTA_DEPARTMENTS = {
    'Овощи, фрукты > Овощи': 'Овощи, грибы, зелень',
    'Овощи, фрукты > Фрукты': 'Фрукты и ягоды',
    'Дом, интерьер > Инвентарь для уборки': 'Стирка и уборка',
    'Уход, гигиена > Бумажная, ватная продукция': 'Бумага и салфетки',
}
CATALOG_CATEGORIES = {
    'Товары для животных': 'Для животных',
    'Еда для животных': 'Для животных',
    'korm-dlya-zhivotnyh-45': 'Для животных',
    'Промтовары': 'Полезные мелочи | Гигиена и уход',
    'neprodovolstvennyy-tovar-43': 'Полезные мелочи | Гигиена и уход',
    'Мелкоштучные товары': 'Полезные мелочи | Гигиена и уход',
}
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


def offer_name(title):
    name = title.lower().replace('ё', 'е')
    units = {'гр': 'г', 'g': 'г', 'kg': 'кг', 'ml': 'мл', 'l': 'л'}
    return re.sub(r'(\d)\s*(гр|kg|ml|g|l)\b', lambda match: match[1] + units[match[2]], name)


def dairy_density(name):
    """Estimate density at 15.5 C with an assumed nonfat serum composition."""
    if not re.match(r'^(?:молоко|кефир|сметана|сливки)\b', name):
        return None
    if re.search(r'кокос|растительн|сгущ|сухие|взбит|сахар|с добав', name):
        return None
    fat = re.search(r'(?<![\d.,-])(\d+(?:[.,]\d+)?)\s*%', name)
    if fat:
        if re.search(r'\d\s*[-–]\s*\d', name[:fat.end()]):
            return None
        fraction = float(fat[1].replace(',', '.'))
    elif 'обезжиренн' in name:
        fraction = 0.0
    else:
        return None
    if not 0 <= fraction <= 40:
        return None
    solids = .09 * (100 - fraction)
    density = 100 / (fraction / .93 + solids / 1.608 + 100 - fraction - solids)
    return density, fraction


def pack_size(name, field, unit, quoted=False):
    if unit == 'bag':
        count = tea_bag_count(name, field)
        return (count, 'количество чайных пакетиков') if count else (0, 'Неизвестная или несовместимая фасовка')
    if unit in ('piece', 'roll'):
        label = r'рулон\w*' if unit == 'roll' else r'шт'
        title_count = re.search(r'(\d+)\s*' + label + r'\b', name)
        listed_count = re.fullmatch(r'\s*(\d+)\s*шт\.?\s*', field, re.I)
        if title_count and listed_count and int(title_count[1]) != int(listed_count[1]):
            return 0, 'Расхождение в фасовке'
        if title_count and not quoted:
            return int(title_count[1]), 'количество из названия'
        if listed_count:
            return int(listed_count[1]), 'количество из поля фасовки'
        return 0, 'Неизвестная или несовместимая фасовка'
    size, basis = exact_pack_size(name, field, unit, quoted)
    if size or unit not in ('kg', 'L'):
        return size, basis
    model = dairy_density(name)
    if model is None:
        return size, basis
    density, fat = model
    source = re.search(MEASURE, field.lower())
    title = re.search(r'(\d+)\s*(?:(?:пак\w*|шт)\.?\s*)?[*хx×]\s*' + MEASURE, name)
    multiplier = int(title[1]) if title else 1
    title = title or re.search(MEASURE, name)
    if quoted:
        title = None
    measures = []
    for match, count in [(source, 1), (title, multiplier)]:
        if match and amount(match)[0] in ('kg', 'L'):
            kind, value = amount(match)
            converted = value * count
            if kind != unit:
                converted = converted * density if unit == 'kg' else converted / density
            measures.append(converted)
    if not measures or (len(measures) == 2 and not math.isclose(*measures, rel_tol=.10)):
        return size, basis
    value = measures[0]
    note = (f'* Оценка по формуле плотности при 15,5 °C: жирность {fat:g}%, '
            f'ρ ≈ {density:.5f} кг/л; СОМО = 0,09 × (100 − Ж); '
            'ρ = 100 / (Ж / 0,93 + СОМО / 1,608 + 100 − Ж − СОМО). '
            'Масса = объём × ρ; объём = масса / ρ. '
            f'Приведённая фасовка ≈ {value:.6f} {unit}. '
            'Доля сухих веществ обезжиренной части принята равной 9%; '
            'для кисломолочных продуктов это приближение. Если название и поле фасовки расходятся после пересчёта более чем на 10%, товар исключается.')
    return value, note


def exact_pack_size(name, field, unit, quoted=False):
    """Treat explicit multipacks and egg counts separately from shipping weight."""
    if quoted:
        kind, size = amount(re.fullmatch(MEASURE, field.lower()))
        return (size, 'по указанной мере цены') if kind == unit else (0, 'Несовместимые единицы')
    multi = re.search(r'(\d+)\s*(?:(?:пак\w*|шт)\.?\s*)?[*хx×]\s*' + MEASURE, name)
    if multi:
        kind, size = amount(multi)
        return (size * int(multi[1]), 'суммарная фасовка из названия') if kind == unit else (0, 'Несовместимые единицы')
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
        weight = re.fullmatch(MEASURE, field.lower().strip())
        if weight and amount(weight)[0] == 'kg' and any(re.search(egg_staple(grade).pattern, name) for grade in (0, 1, 2)):
            grams = amount(weight)[1] * 1000
            # The weight-only listings have conventional small or standard packs.
            # Keep the original weight and mark the assumed count as estimated.
            count = 5 if 300 <= grams <= 400 else 10 if 450 <= grams <= 800 else None
            if count:
                return count, f'* Оценка: при указанной массе {grams:g} г предполагается упаковка {count} шт. Количество требует проверки по карточке товара.'
        return 0, 'не указано количество яиц'
    listed = re.search(MEASURE, field.lower())
    if title and listed and amount(title) != amount(listed):
        u, a = amount(title)
        v, b = amount(listed)
        if u != v or not math.isclose(a, b):
            return 0, 'Расхождение в фасовке'
    for match, source in [(listed, 'из поля фасовки'), (title, 'из названия')]:
        if match and amount(match)[0] == unit:
            return amount(match)[1], source
    return 0, 'Неизвестная или несовместимая фасовка'


def classify(name, category, field=''):
    tea_volume = None
    if re.search(READY_TEA.pattern, name):
        measures = list(re.finditer(MEASURE, field.lower())) + list(re.finditer(MEASURE, name))
        tea_volume = next((amount(m)[1] for m in measures if amount(m)[0] == 'L'), None)
        if tea_volume:

            return READY_TEA
    if tea_bag_count(name, field):
        return next(item for item in TEA_BAGS if re.search(item.pattern, name))
    for index, (_, pattern) in enumerate(SPECIAL_TYPES):
        if re.search(pattern, name):
            candidates = SPECIAL_ITEMS[index * 2:index * 2 + 2]
            return next((item for item in candidates if pack_size(name, field, item.unit)[0]), candidates[0])
    for staple in COMPARISON_ITEMS:
        if not re.search(staple.pattern, name) or (staple.exclude and re.search(staple.exclude, name)):
            continue
        category_pattern = NON_FOOD_CATEGORIES.get(staple.group)
        if category_pattern and not re.search(category_pattern, category.lower().replace('ё', 'е')):
            continue
        if staple.group == 'Мясо' and 'Ready frozen food' in category:
            continue
        if staple.name == 'Свинина (охлаждённые отрубы)' and 'охлажден' not in name and 'Мясо и птица > Свинина > Свинина без кости' not in category:
            continue
        if staple.group in FRESH_GROUPS:
            if not is_fresh(name, category) or re.search(PREPARED, name):
                continue
        return staple
    return classify_extra(name, category, field, pack_size)


def catalog_name_key(name):
    name = name.lower().replace('ё', 'е')
    name = re.sub(r'(\d+)\s*(?:(?:пак\w*|шт)\.?\s*)?[*хx×]\s*(?=\d)', '', name)
    name = re.sub(MEASURE, ' ', name)
    name = re.sub(r'\b\d+\s*(?:пак(?:ет\w*)?|пир(?:амид\w*)?|саш[еэ]?)\b\.?', ' ', name)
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
    name = offer_name(title)
    bags = tea_bag_count(name, field)
    capsules = re.fullmatch(r'(\d+)\s*кап\.?', field, re.I) if name.startswith('кофе ') else None
    if bags:
        size, unit, step, basis = bags, 'bag', 1, 'количество чайных пакетиков'
    elif capsules and int(capsules[1]):
        size, unit, step, basis = int(capsules[1]), 'piece', 1, 'количество капсул'
    else:
        count = re.search(r'(\d+)\s*шт\b', name)
        measures = list(re.finditer(MEASURE, field.lower() if quoted else name + ' ' + field.lower()))
        if not measures:
            return None
        measured = next((m for m in measures if amount(m)[0] != 'egg'), measures[0])
        unit, size = amount(measured)
        if unit == 'egg':
            unit, step = 'piece', 1
            if count and not quoted:
                size = int(count[1])
        else:
            if dairy_density(name):
                unit = 'kg' if name.startswith('сметана') else 'L'
            size, basis = pack_size(name, field, unit, quoted)
            step = size_step(size)
        if not size:
            return None
    key = catalog_name_key(name)
    key = REVIEWED_NAMES.get(key, key)
    if not key:
        return None
    return (key, unit, step), dict(title=title, listed=field, price=price, size=size, row=row, url=url,
                                  quoted=quoted, basis=basis if unit != 'piece' else '', estimated=unit != 'piece' and basis.startswith('*'), cost=price / size * step)



def catalog_overlap(left, right, left_plu=None, right_plu=None):
    """Reserve shared PLUs first, then compare the remaining offers by title."""
    points = []
    used = [set(), set()]

    def add_point(name, unit, groups, plu=None):
        if unit == 'pack':
            step = 1
            offers = [[dict(p, cost=p['price']) for p in group] for group in groups]
        else:
            step = 1 if unit in ('piece', 'bag') else size_step(max(min(p['size'] for p in group) for group in groups))
            offers = [[dict(p, cost=p['price'] / p['size'] * step) for p in group] for group in groups]
        point = dict(name=name, unit=unit, step=step, offers=offers)
        if plu:
            point['plu'] = plu
        points.append(point)

    if left_plu and right_plu:
        for plu in sorted(left_plu.keys() & right_plu.keys()):
            first, second = left_plu[plu], right_plu[plu]
            used[0].add(first['row'])
            used[1].add(second['row'])
            unit = first.get('unit')
            if not unit or unit != second.get('unit'):
                unit = 'pack'
            add_point(first['title'], unit, [[first], [second]], plu)

    def by_name(catalog, reserved):
        groups = defaultdict(list)
        for (name, unit, _), offers in catalog.items():
            for offer in offers:
                if offer['row'] not in reserved:
                    groups[name, unit].append(offer)
        return groups

    left, right = by_name(left, used[0]), by_name(right, used[1])
    for name, unit in sorted(left.keys() & right.keys()):
        add_point(name, unit, [left[name, unit], right[name, unit]])
    return points


def lenta_pack(value):
    """The scraper serializes a weight dictionary. Gross includes packaging."""
    if not value.startswith('{'):
        return value
    try:
        info = ast.literal_eval(value)
    except (SyntaxError, ValueError):
        return ''
    if not isinstance(info, dict):
        return ''
    package = str(info.get('package') or '').strip()
    if package:
        return package
    net = info.get('net')
    return f'{net:g} г' if isinstance(net, (int, float)) and net > 0 else ''


@dataclass
class CatalogRow:
    number: int
    source: dict
    identifier: str
    category: str
    raw_size: str
    raw_price: str
    price: float
    listed_size: str
    quoted: bool
    unknown_stock: bool
    excluded: str
    staple: Staple | None
    section: str
    size: float
    basis: str

    @property
    def status(self):
        if self.excluded:
            return self.excluded
        if not self.staple:
            return 'Только раздел каталога' if self.section else 'Категория не определена'
        if not self.size:
            return self.basis
        if not math.isfinite(self.price) or self.price <= 0:
            return 'некорректная цена'
        return 'Категория определена'


def iter_shop_rows(path, shop, *, include_unknown_stock=False):
    """Classify every source record, keeping the reason for excluded offers."""
    if shop == 'Hochu' and path.name == LEGACY_HOCHU:
        identity, price, weight, category, stock, available = 'product_id', 'price', None, 'category_name', None, None
    elif shop == 'KB':
        _, category = ADDITIONAL_CATALOGS[shop]
        identity, price, weight, stock, available = 'product_id', 'price', 'volume', None, None
    elif shop in STOCKED_PLU_CATALOGS:
        _, category = ADDITIONAL_CATALOGS[shop]
        identity, price, weight, stock, available = 'plu', 'price', 'weight', 'in_stock', 'True'
    elif shop in ADDITIONAL_CATALOGS:
        _, category = ADDITIONAL_CATALOGS[shop]
        identity, price, weight, stock, available = 'product_id', 'price', None, None, None
    else:
        identity, price, weight, category, stock, available = SHOPS[shop]
    seen = set()
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        # Older KB exports use product_id/category/volume. The current scraper
        # publishes the same column names as the other regional catalogs.
        if shop == 'KB' and 'plu' in (reader.fieldnames or []):
            identity, category, weight = 'plu', 'parent_category', 'weight'
        required = {identity, price, weight, category, stock, 'name'} - {None}
        if missing := required - set(reader.fieldnames or []):
            raise ValueError(f'{path.name} lacks columns {sorted(missing)}')
        rows = list(reader)
        categories = defaultdict(set)
        def product_key(row):
            return row[identity] or (row['name'], row.get(weight, ''), row[price])
        for number, row in enumerate(rows, 2):
            if None in row or None in row.values():
                raise ValueError(f'{path.name}: malformed CSV record {number}')
            group = categories[product_key(row)]
            group.add(CATALOG_CATEGORIES.get(row[category], row[category]))
            if shop == 'Lenta':
                for branch in row[category].split('|'):
                    department = ' > '.join(branch.strip().split(' > ', 2)[:2])
                    if department in LENTA_DEPARTMENTS:
                        group.add(LENTA_DEPARTMENTS[department])
        for row_number, row in enumerate(rows, 2):
            key = product_key(row)
            name = offer_name(row['name'])
            category_text = ' | '.join(sorted(categories[key]))
            raw_size = row.get(weight, '')
            if shop == 'Lenta':
                raw_size = offer_name(lenta_pack(raw_size))
            elif shop == 'Perekrestok' and raw_size.strip().lower() == 'кг':
                raw_size = 'цена за 1 кг'
            unknown = stock and row[stock].strip().lower() in ('', 'unknown')
            accept_unknown = unknown and (include_unknown_stock or shop in STOCKED_PLU_CATALOGS)
            excluded = ''
            if shop == 'KB' and (row.get('availability', '').strip().casefold() == 'нет в наличии'
                                 or row.get('in_stock', '').strip().lower() in ('false', 'out_of_stock')):
                excluded = 'Нет в наличии'
            elif stock and row[stock] != available and not accept_unknown:
                excluded = 'Нет в наличии'
            elif key in seen:
                excluded = 'Повторные записи товара'
            else:
                seen.add(key)
                if not row[price].strip():
                    excluded = 'Цена не указана'

            rub, listed_size, quoted = price_and_basis(row[price], raw_size)
            staple = classify(name, category_text, listed_size)
            if staple and staple.name in PIECES and not quoted:
                count = PIECES[staple.name]
                if not re.search(r'\d\s*(?:кг|г)\b', name) and pack_size(name, listed_size, 'piece')[0]:
                    staple = count
            section = product_department(name, category_text, staple)
            size, basis = pack_size(name, listed_size, staple.unit, quoted) if staple else (0, '')
            yield CatalogRow(
                number=row_number, source=row, identifier=row[identity], category=row[category],
                raw_size=raw_size, raw_price=row[price], price=rub, listed_size=listed_size,
                quoted=quoted, unknown_stock=bool(accept_unknown), excluded=excluded,
                staple=staple, section=section, size=size, basis=basis,
            )


def read_shop(folder, shop, *, include_unknown_stock=False, plu_index=None):
    filename = catalog_files(folder)[shop]
    products, audit = [], Counter()
    catalog = defaultdict(list)
    evidence = defaultdict(list)
    for item in iter_shop_rows(folder / filename, shop, include_unknown_stock=include_unknown_stock):
        row, row_number = item.source, item.number
        staple, status = item.staple, item.status
        raw = dict(title=row['name'], listed_size=item.raw_size, raw_price=item.raw_price,
                   url=row.get('product_url') or row.get('url') or '', row=row_number)
        audit['Строк в каталоге'] += 1
        if item.unknown_stock:
            audit['Наличие не указано'] += 1
        audit[status] += 1
        if item.excluded:
            if status == 'Нет в наличии':
                raw['line'] = staple.name if staple else None
            evidence[status].append(raw)
            continue
        rub, listed_size, raw_size = item.price, item.listed_size, item.raw_size
        url = raw['url'].strip()
        offer = None
        if math.isfinite(rub) and rub > 0:
            offer = catalog_offer(row['name'], listed_size, rub, row_number, url, item.quoted)
            if offer:
                match_key, listing = offer
                catalog[match_key].append(listing)
            else:
                raw['pack_price'] = rub
            if plu_index is not None and item.identifier.strip():
                # Shared PLU takes priority even when package data is missing.
                if offer:
                    entry = dict(listing, unit=match_key[1])
                else:
                    entry = dict(title=row['name'], listed=raw_size, price=rub,
                                 row=row_number, url=url)
                plu_index[item.identifier.strip()] = entry
        raw['section'] = item.section
        if status != 'Категория определена':
            if staple:
                raw['line'] = staple.name
            evidence[status].append(raw)
            continue
        size, basis = item.size, item.basis
        if not offer and staple.unit in ('egg', 'piece', 'roll'):
            title_key = catalog_name_key(offer_name(row["name"]))
            if title_key:
                catalog[REVIEWED_NAMES.get(title_key, title_key), staple.unit, 1].append(
                    dict(title=row['name'], listed=listed_size, price=rub, size=size, row=row_number,
                         url=url, basis=basis, estimated=basis.startswith('*'), cost=rub / size))
        products.append(dict(shop=shop, line=staple.name, section=raw['section'], title=row['name'], row=row_number,
                             url=url, listed_size=listed_size, raw_price=item.raw_price, raw_size=raw_size, price=rub, size=size, rate=rub / size, basis=basis, estimated=basis.startswith('*'), unit=staple.unit))
    return products, audit, catalog, evidence


def size_step(size):
    """Round kg or litres up to 50 g/ml through one unit, then 100 g/ml."""
    divisor = 20 if size <= 1 else 10
    # Ignore tiny conversion errors at exact boundaries, as in comparisonSize.
    return max(1, math.ceil((size - 1e-9) * divisor)) / divisor


def comparable_packs(staple, offers):
    """Normalize every eligible pack to one comparison quantity."""
    if staple.unit == 'egg':
        return None, offers
    if staple.unit == 'piece' or staple in NEW_ITEMS or staple.group in NON_FOOD_BASKETS or staple in (*RECIPE_ITEMS, *SPECIAL_ITEMS, *EXTRA_ITEMS, *CANNED_ITEMS, READY_TEA, *TEA_BAGS):
        return staple.target_quantity, offers
    if staple.group in (VEGETABLE_SECTION, 'Фрукты', 'Мясо'):
        return 1.0, offers
    return size_step(staple.target_quantity), offers


def catalog_files(folder):
    files = {shop: filename for shop, filename in FILES.items() if shop not in PAUSED_SHOPS}
    for shop, (filename, _) in ADDITIONAL_CATALOGS.items():
        if shop in PAUSED_SHOPS:
            continue
        if (folder / filename).is_file():
            files[shop] = filename
        elif shop == 'Hochu' and (folder / LEGACY_HOCHU).is_file():
            files[shop] = LEGACY_HOCHU
    return files


MOSCOW = timezone(timedelta(hours=3))


def catalog_timestamp(path):
    """Match the successful parser run to this CSV, including pre-metadata catalogs."""
    stat = path.stat()
    saved = datetime.fromtimestamp(stat.st_mtime, MOSCOW)
    parsed = None
    try:
        meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
        if meta["size"] == stat.st_size and meta["mtime_ns"] == stat.st_mtime_ns:
            timestamp = datetime.fromisoformat(meta["parsed_at"])
            if timestamp.tzinfo is not None:
                parsed = timestamp.astimezone(MOSCOW)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if parsed is None:
        # Legacy local logs use the Mac's local time. Require the exact CSV and
        # a successful finish in the same seconds as the atomic publication.
        for candidate in path.parent.glob("results_*/" + path.name):
            try:
                with (candidate.parent / "_run.log").open("rb") as stream:
                    stream.seek(max(0, stream.seek(0, 2) - 4096))
                    tail = stream.read().decode("utf-8", errors="replace").splitlines()
                if len(tail) < 2 or "FINISHED |" not in tail[-1] or not tail[-2].endswith(path.name):
                    continue
                finished = datetime.strptime(tail[-1][:19], "%Y-%m-%d %H:%M:%S").astimezone(MOSCOW)
                if abs((finished - saved).total_seconds()) <= 3:
                    parsed = finished
                    break
            except (OSError, ValueError):
                continue
    stamp = parsed or saved
    return dict(iso=stamp.isoformat(timespec="seconds"), label=stamp.strftime("%d.%m.%Y · %H:%M"),
                source="parser" if parsed else "csv")


def analyze(folder, *, include_unknown_stock=False):
    files = catalog_files(folder)
    products, audits, catalogs, audit_details = [], {}, {}, {}
    plu_indexes = {shop: {} for shop in SHARED_PLU_SHOPS}
    for shop in files:
        rows, audits[shop], catalogs[shop], audit_details[shop] = read_shop(
            folder, shop, include_unknown_stock=include_unknown_stock, plu_index=plu_indexes.get(shop))
        products.extend(rows)
    active = [shop for shop in files if audits[shop]['Строк в каталоге']]
    lines, matched = [], []
    grouped_offers = defaultdict(list)
    for product in products:
        grouped_offers[product['line']].append(product)
    for staple in CATALOG_ITEMS:
        offers = grouped_offers[staple.name]
        step, eligible = comparable_packs(staple, offers)
        matched.extend(eligible)
        stats = {}
        for shop in active:
            rates = [p['rate'] for p in eligible if p['shop'] == shop]
            if rates:
                stats[shop] = dict(n=len(rates), median=median(rates), low=min(rates), average=mean(rates), high=max(rates))
        unavailable = [shop for shop in active if shop not in stats and any(
            row.get('line') == staple.name for row in audit_details[shop].get('Нет в наличии', []))]
        lines.append(dict(unavailable=unavailable, name=staple.name, group=staple.group, unit=staple.unit, qty=staple.target_quantity if staple.unit == 'egg' else step, step=step, stats=stats))
    pairs = [dict(shops=[a, b], points=catalog_overlap(
        catalogs[a], catalogs[b], plu_indexes.get(a), plu_indexes.get(b)))
             for a, b in combinations(active, 2)]
    search_index = {shop: [[p['title'], unit, p['size'], p['listed'], p['price'], p['url'], p['row'], p.get('estimated', False), p.get('basis', '')]
                           for (_, unit, _), group in catalog.items() for p in group]
                    for shop, catalog in catalogs.items()}
    for shop, details in audit_details.items():
        for records in details.values():
            for record in records:
                if 'pack_price' in record:
                    search_index[shop].append([record['title'], 'pack', 1, record['listed_size'],
                                               record['pack_price'], record['url'], record['row'], False,
                                               'цена за упаковку из каталога, фасовка требует проверки'])
    return dict(search_index=search_index, audit_details=audit_details, baskets=BASKETS, lines=lines,
                products=matched, audits=audits, active=active, files=files, pairs=pairs,
                catalog_times={shop: catalog_timestamp(folder / files[shop]) for shop in active},
                additional_shops=[shop for shop in files if shop in ADDITIONAL_CATALOGS],
                unknown_stock=[shop for shop in active if files[shop] == LEGACY_HOCHU or
                               (shop in ADDITIONAL_CATALOGS and shop not in STOCKED_PLU_CATALOGS) or
                               audits[shop]['Наличие не указано']])


HTML = '''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Greedy Toad — сравнение цен на продукты</title><style>
:root{--ink:#172e29;--green:#146453;--rose:#a33e49;--muted:#53665f;--line:#cfd9d0}*{box-sizing:border-box}body{margin:0;background:#f6f7f1;color:var(--ink);font:16px/1.5 system-ui,sans-serif}main{max-width:1180px;margin:auto;padding:35px clamp(15px,4vw,54px) 65px}header{display:flex;justify-content:space-between;border-bottom:1px solid var(--ink);padding-bottom:12px;gap:15px}a{color:inherit}nav a{margin-left:15px}.hero{background:#183e35;color:white;border-radius:16px;padding:clamp(14px,2vw,24px) clamp(20px,4vw,46px);margin-top:24px}th{font-size:.77rem;letter-spacing:.07em;text-transform:uppercase}h1,h2{font-family:Georgia,serif;font-weight:500;line-height:1.12}h1{font-size:clamp(2rem,5vw,4rem);margin:.22em 0}h2{font-size:2rem;margin:0 0 8px}p{margin:6px 0 16px}.totals{display:flex;gap:clamp(20px,5vw,85px);border-top:1px solid #76968a;margin-top:24px;padding-top:18px;flex-wrap:wrap}.totals b{font-size:1.55rem;display:block}.toolbar{margin:18px 0;display:flex;gap:12px;align-items:center;flex-wrap:wrap}select{font:inherit;padding:7px 12px;border:1px solid #96aba1;border-radius:6px;background:white;color:var(--ink)}section,details.method{margin-top:36px}.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{text-align:right;border-bottom:1px solid var(--line);padding:10px 8px}th{color:var(--muted)}td:first-child,th:first-child{text-align:left}td:first-child{font-weight:550}td{white-space:nowrap}small{display:block;color:var(--muted);font-size:.8rem}summary{cursor:pointer;font-weight:650}summary:focus-visible,select:focus-visible{outline:3px solid #f49b41}.c{color:var(--green)}.m{color:var(--rose)}.method{background:#e8eee6;padding:18px;border-radius:8px}.method p{max-width:82ch}.ledger td:first-child{white-space:normal;min-width:210px}.ledger td{font-size:.89rem}footer{margin-top:34px;color:var(--muted);font-size:.85rem}@media(max-width:600px){header{display:block}nav a{margin:0 14px 0 0}th,td{padding:9px 5px}}
.audit-pages{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;font-size:.82rem;margin-top:8px}
.audit-pages button{padding:5px 8px;border:1px solid var(--line);border-radius:5px;background:white;color:var(--green);font:inherit;cursor:pointer}
#audit .source-list small,#listing-popup small{display:block;white-space:normal;overflow-wrap:anywhere}
.price-source summary{display:inline-block;color:var(--green);text-decoration:underline dotted;text-underline-offset:4px;padding:3px}
.price-source[open] .source-list{width:clamp(170px,22vw,260px);margin:6px 0 6px auto;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:white;text-align:left;white-space:normal;overflow-wrap:anywhere}
.source-list article{margin-top:12px}.source-list article+article{border-top:1px solid var(--line);margin-top:16px;padding-top:16px}.source-list .price-role{color:var(--green);font-weight:650}
.panel{background:#fffefa;border:1px solid var(--line);border-radius:16px;padding:clamp(16px,3vw,32px)}
.scenario-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));gap:26px;margin-top:24px}
.scenario h3,.scenario h4{margin:0 0 12px;font-size:1.04rem;font-weight:700}.scenario h4{border-top:2px solid var(--ink);padding-top:12px}
.bar-label{display:flex;justify-content:space-between;font-size:.9rem}.rail{background:#e8ebe4;border-radius:4px;margin:4px 0 12px;height:13px;overflow:hidden}
.fill{display:block;height:100%;background:var(--green)}[data-shop="Chizhik"]{--shop-color:var(--green)}[data-shop="Magnit"]{--shop-color:var(--rose)}[data-shop="5_Ka"]{--shop-color:#4764a3}
[data-shop="Lenta"]{--shop-color:#214b9b}.hero [data-shop="Lenta"]{--shop-color:#ffdf72}
[data-shop="Perekrestok"]{--shop-color:#00746b}.hero [data-shop="Perekrestok"]{--shop-color:#a6f1ac}
#line{max-width:100%;min-width:0}
#method{min-width:0}
#method h3{margin:26px 0 8px;font-size:1.18rem}
#method .scroll{max-height:65vh;overflow:auto}
#method table{width:100%;font-variant-numeric:tabular-nums}
#method th,#method td{padding:10px 12px}
#method th{position:sticky;top:0;background:#e8eee6;z-index:1}
#method tr>:first-child{position:sticky;left:0;background:#e8eee6;white-space:normal;min-width:145px;max-width:260px;z-index:1}
#method th:first-child{z-index:2}
#method .source-list small{display:block;white-space:normal;overflow-wrap:anywhere}
#catalog-times{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:12px 0}
#catalog-times>div{border:1px solid var(--line);border-radius:10px;padding:12px 14px;background:#fffefa;min-width:0}
#catalog-times dt{font-weight:650;overflow-wrap:anywhere}
#catalog-times dd{margin:4px 0 0;color:var(--green);font-size:.94rem;font-variant-numeric:tabular-nums}
#catalog-times small{font-size:.82rem;color:#875515;margin-left:6px}
#catalog-time-note{color:var(--muted);font-size:.89rem}
@media(max-width:980px){#catalog-times{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:440px){#catalog-times{grid-template-columns:1fr}}
#catalog-total{font-weight:650;color:var(--green)}
#audit-notes{display:grid;grid-template-columns:fit-content(28%) 1fr;gap:10px 24px;margin:12px 0 20px;font-size:.94rem}
#audit-notes dt{font-weight:650}
#audit-notes dd{margin:0}
@media(max-width:680px){#audit-notes{grid-template-columns:1fr;gap:4px}#audit-notes dd{margin-bottom:10px}}
#unpriced-shops details{margin-top:12px;padding:12px 16px;background:#fffefa;border:1px solid var(--line);border-radius:8px}
#unpriced-shops .source-list{max-height:42vh;overflow:auto;overscroll-behavior:contain}
#unpriced-shops input{font:inherit;width:min(460px,100%);padding:8px;border:1px solid #96aba1;border-radius:6px;margin:6px 0}
#unpriced-shops small{display:block}
.hero [data-shop="Chizhik"]{--shop-color:#98e9ca}.hero [data-shop="Magnit"]{--shop-color:#ffb6bc}.hero [data-shop="5_Ka"]{--shop-color:#b9ceff}
[data-shop="KB"]{--shop-color:#9f2b40}.hero [data-shop="KB"]{--shop-color:#ffb4bc}
[data-shop="Bristol"]{--shop-color:#72521b}[data-shop="Hochu"]{--shop-color:#7c3d79}[data-shop="Portmarket"]{--shop-color:#276678}[data-shop="Rusalka"]{--shop-color:#79513e}
.hero [data-shop="Bristol"]{--shop-color:#ffda8b}.hero [data-shop="Hochu"]{--shop-color:#f1b5e9}.hero [data-shop="Portmarket"]{--shop-color:#94dcea}.hero [data-shop="Rusalka"]{--shop-color:#f1c3aa}
[data-shop]{color:var(--shop-color)}.fill[data-shop]{background:var(--shop-color)}#availability:not(:empty){margin-top:12px}.gap-track{height:9px;background:#edf0e9;border-radius:4px;overflow:hidden}
.delta-row,.delta-head{display:grid;grid-template-columns:minmax(105px,1.3fr) minmax(100px,3fr) minmax(95px,1fr);align-items:center;gap:12px}
.delta-row{padding:7px 0;border-top:1px solid #e8ebe4;font-size:.88rem}.delta-row strong{text-align:right;font-variant-numeric:tabular-nums}
.delta-head{margin:20px 0 6px;font-size:.76rem;color:var(--muted)}.direction{display:flex;justify-content:space-between;gap:5px}
.diverge{height:20px;position:relative;background:linear-gradient(to right,transparent calc(50% - 1px),#85958b 50%,transparent calc(50% + 1px))}
.diverge i{position:absolute;height:10px;top:5px;border-radius:3px}.leftbar{right:50%;background:var(--green)}.rightbar{left:50%;background:var(--rose)}
.math{padding:14px 18px;border-left:3px solid var(--green);background:#e9efe7;margin:15px 0}.line-cost{font-weight:700;font-variant-numeric:tabular-nums}
@media(max-width:620px){.scenario-grid{grid-template-columns:1fr}.delta-row,.delta-head{gap:5px;grid-template-columns:minmax(80px,1fr) minmax(82px,1.2fr) 83px}.delta-row{font-size:.79rem}.delta-head{font-size:.69rem}}
thead button{background:transparent;border:0;color:inherit;font:inherit;letter-spacing:inherit;text-transform:inherit;text-align:inherit;cursor:pointer;padding:5px 0}
thead .sort-tail::after{content:" ↕";color:#607569}th[aria-sort="ascending"] .sort-tail::after{content:" ↑";color:var(--green)}th[aria-sort="descending"] .sort-tail::after{content:" ↓";color:var(--green)}
thead button:hover{text-decoration:underline}thead button:focus-visible{outline:2px solid var(--green);outline-offset:3px}
/* The plot starts at (72, 48) in a 510-wide SVG. Keep the buttons flush above it. */
.cloud-plot{position:relative;container-type:inline-size;min-width:0;--zoom-height:28px;--plot-top:calc(100cqw * 48 / 510)}
.cloud-plot #cloud{display:block;padding-top:max(0px,var(--zoom-height) - var(--plot-top))}
.cloud-zoom{position:absolute;top:max(0px,var(--plot-top) - var(--zoom-height));left:calc(100% * 72 / 510);z-index:1;display:flex;align-items:center;gap:4px;font-size:.8rem}
.cloud-zoom[hidden]{display:none}
.cloud-zoom button{font:inherit;line-height:1;height:var(--zoom-height);min-width:28px;padding:0 7px;border:1px solid #96aba1;border-radius:5px;background:white;color:var(--green);cursor:pointer}
.cloud-zoom button:not(:disabled):hover{background:#e8eee6}
.cloud-zoom button:disabled{opacity:.45;cursor:default}
.cloud-zoom #cloud-fit{display:grid;place-items:center;padding:0}
.cloud-zoom #cloud-fit svg{width:16px;height:16px}
.cloud-zoom button:first-child,.cloud-zoom #cloud-plus{font-size:1.05rem}
#cloud.zoomed{touch-action:none;cursor:grab;user-select:none}
#cloud.zoomed:active{cursor:grabbing}
.cloud-grid{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(205px,.8fr);gap:24px;align-items:start}.cloud-grid svg{width:100%;height:auto}.cloud-detail{padding:16px;background:#f1f4ed;border-radius:10px}.cloud-detail select{display:block;width:100%;margin:8px 0 16px}.cloud-detail article{margin:12px 0}.cloud-detail small{margin-top:5px}.cloud-grid circle{cursor:pointer;stroke:white;stroke-width:1.6}.cloud-grid circle:focus,.cloud-grid circle.selected{stroke:#172e29;stroke-width:3}.cloud-grid+details{margin-top:16px}@media(max-width:700px){.cloud-grid{grid-template-columns:1fr}}
.cloud-controls{display:grid;grid-template-columns:1.4fr 1fr 1.15fr 1.25fr;gap:12px;margin:18px 0}
.cloud-controls label,.cloud-detail label{font-size:.86rem;font-weight:650;min-width:0}
.cloud-controls select,.cloud-detail select{display:block;width:100%;min-width:0;margin:6px 0 0;padding:9px 10px;background:white;border:1px solid #96aba1;border-radius:7px;color:var(--ink);font:400 .94rem/1.35 system-ui,sans-serif}
.cloud-controls select:disabled{opacity:.55}
#cloud-summary{display:flex;align-items:center;gap:6px 16px;flex-wrap:wrap;font-size:.92rem;margin:14px 0}
#cloud-summary span{font-variant-numeric:tabular-nums}
.cloud-detail{min-width:0;overflow-wrap:anywhere}
.cloud-detail label{display:block}
#cloud-evidence{margin-top:16px}
#cloud-evidence .cloud-saving{color:var(--green);font-size:1.08rem;line-height:1.35;margin:5px 0 13px;font-weight:700}
.cloud-stores{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.cloud-stores article{margin:0;padding:12px;background:white;border-radius:8px;min-width:0;border:1px solid var(--line);font-size:.92rem}
.cloud-stores .cloud-amount{display:block;font-size:1.18rem;line-height:1.35;margin-top:8px;font-variant-numeric:tabular-nums}
.cloud-stores .best-mark{font-size:1.3rem;margin:0 0 0 3px}
.cloud-stores small{display:block;line-height:1.45}
.cloud-stores small+small{border-top:1px solid var(--line);padding-top:8px;margin-top:8px}
.cloud-stores .cloud-deal{border-color:var(--green)}
.cloud-flag{color:#884813;background:#fff2d6;padding:8px 10px;border-radius:6px;font-size:.88rem}
#cloud circle.selected,#cloud circle:focus{stroke:#162e28;stroke-width:3;opacity:1}
#cloud[hidden]{display:none}
#overlap .cloud-grid{grid-template-columns:minmax(0,1fr) minmax(0,1.08fr);gap:18px}
@media(max-width:980px){.cloud-controls{grid-template-columns:repeat(2,minmax(0,1fr))}.cloud-stores{grid-template-columns:1fr}}
@media(max-width:760px){#overlap .cloud-grid{grid-template-columns:minmax(0,1fr)}.cloud-stores{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:520px){.cloud-controls{grid-template-columns:minmax(0,1fr);gap:8px}.cloud-stores{grid-template-columns:1fr}}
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
.shop-filters{margin:18px 0 0;padding:8px 12px 12px;border:1px solid var(--line);border-radius:8px;min-width:0}
.shop-filters legend{padding:0 6px;font-weight:700}.shop-options{display:grid;gap:6px}
.shop-row,.shop-group{display:flex;flex-wrap:wrap;gap:6px 16px}
.shop-row{--shop-divider-space:clamp(20px,4vw,36px);column-gap:var(--shop-divider-space)}
.shop-group+.shop-group{border-inline-start:1px solid #96aba1;padding-inline-start:var(--shop-divider-space)}
@media(max-width:720px){
 .shop-group+.shop-group{border-inline-start:0;padding-inline-start:0;border-top:1px solid #96aba1;padding-top:6px;width:100%}
}
.shop-options label{display:flex;align-items:center;gap:5px;min-height:32px;cursor:pointer}.shop-options input{accent-color:var(--green)}
#back-to-top{position:fixed;right:max(12px,env(safe-area-inset-right));bottom:max(16px,env(safe-area-inset-bottom));z-index:10;width:46px;height:46px;border:1.5px solid var(--green);border-radius:50%;background:rgba(255,254,250,.72);backdrop-filter:blur(4px);color:var(--green);font:1.6rem/1 system-ui;cursor:pointer}
#back-to-top:focus-visible{outline:3px solid var(--green);outline-offset:3px}
.basket-controls{display:grid;grid-template-columns:minmax(0,1.5fr) auto auto;align-items:end}
.basket-controls[hidden]{display:none}
.metric-control{display:flex;flex-direction:column;align-items:flex-start;gap:4px}
.basket-controls :is(select,button),dialog :is(input,button){min-width:0;height:44px;font:inherit;border:1px solid #96aba1;border-radius:6px;padding:6px 12px;background:white;color:var(--ink)}
.basket-controls button:disabled{opacity:.5}.basket-controls button:not(:disabled),dialog button{cursor:pointer}
dialog{width:min(520px,94vw);max-height:90vh;overflow:auto;background:#fffefa;color:var(--ink);border:1px solid var(--line);border-radius:16px;padding:24px}dialog::backdrop{background:#17372b66}
#basket-editor label{display:block;font-weight:650;margin-top:12px}#basket-name{width:100%}.ingredient-entry{display:flex;gap:8px}.ingredient-entry input{flex:1}
#chosen-items{min-height:44px;padding:6px;border:1px solid var(--line);border-radius:8px;display:flex;flex-wrap:wrap;gap:6px}.ingredient-chip{display:inline-flex;align-items:center;background:#e4efe5;border-radius:99px;padding-left:12px;overflow-wrap:anywhere}.ingredient-chip button{background:transparent;border:0;height:32px}
.best-mark{float:right;color:#00c853;font-size:2em;line-height:1;font-weight:900;margin-left:10px}.price-source[open] .source-list{max-height:45vh;overflow:auto}
.sort-tail{white-space:nowrap}
@media(max-width:850px){.basket-controls{grid-template-columns:repeat(2,minmax(0,1fr))}.basket-controls>div:first-child{grid-column:1/-1}.basket-controls>div:last-child{grid-column:1/-1}}
@media(max-width:420px){.basket-controls button{font-size:.85rem;padding:4px}}
#headline{--headline-max:clamp(1.5rem,3.2vw,2.5rem);font-size:var(--headline-max);max-height:clamp(6rem,12vw,8rem);margin:0;overflow-wrap:anywhere;display:flex;align-items:center}
#headline-text{display:block;width:100%}
.ingredient-toggle{display:flex;align-items:flex-start;gap:8px;cursor:pointer}
.ingredient-toggle input{flex-shrink:0;width:18px;height:18px;margin:3px 0;accent-color:var(--green)}
.ingredient-excluded td{opacity:.55}.ingredient-excluded td:first-child{opacity:1}.ingredient-excluded .ingredient-toggle span{color:var(--muted)}
.selection-controls{display:flex;flex-wrap:wrap;gap:4px 10px;margin-top:4px}
.selection-controls button{font-size:.75rem;letter-spacing:normal;text-transform:none;color:var(--green);padding:3px 0}
#verdict{white-space:pre-line}
.density-note{font-size:.8rem;line-height:1.45;color:var(--muted)}
.estimate-mark{color:#c62828;font-weight:800;font-size:1.15em;line-height:1;margin-left:2px}
</style><main id="page-top" tabindex="-1"><header><div class="brand"><img src="__LOGO__" alt="" width="144" height="144"><h1>Greedy Toad</h1></div><nav><a href="#prices">Цены</a><a href="#products">Товары</a><a href="#overlap">Совпадения</a><a href="#method">Методика</a></nav></header>
<div class="hero"><h2 id="headline"><span id="headline-text"></span></h2><p id="verdict"></p><div class="totals" id="totals"></div><div id="availability"></div></div>
<fieldset class="shop-filters"><legend>Магазины</legend><div class="shop-options" id="shop-filters"></div></fieldset>
<div id="unpriced-shops"></div>
__SMART_PANEL__
<div class="toolbar basket-controls" id="predefined-controls"><div><label for="basket">Готовые корзины</label><select id="basket"></select></div><button id="create-basket">Создать свою корзину</button><button id="delete-basket" disabled>Удалить корзину</button></div>
<div class="toolbar metric-control"><label for="metric">Какую цену сравнивать</label><select id="metric"></select></div>
<div id="basket-status" role="status"></div>
<dialog id="basket-editor" aria-labelledby="editor-heading"><form id="basket-form"><h2 id="editor-heading">Своя корзина</h2>
<label for="basket-name">Название корзины</label><input id="basket-name" required>
<label for="ingredient-input">Ингредиенты</label><small>Вводите продукты по одному или через запятую, затем нажмите «Добавить».</small>
<div class="ingredient-entry"><input id="ingredient-input" list="ingredient-options"><datalist id="ingredient-options"></datalist><button type="button" id="add-item">Добавить</button></div>
<h3>Выбранные ингредиенты</h3><div id="chosen-items"></div><p role="status" id="editor-status"></p>
<button type="submit">Сохранить</button> <button type="button" id="cancel-basket">Отмена</button></form></dialog>
<section class="panel"><h2>Сколько стоит выбранная корзина</h2><p>Во всех магазинах сравниваем одинаковое количество продуктов. Для каждого продукта берём цену за единицу. Минимум и максимум — самая низкая и самая высокая цена в магазине. Среднее учитывает все отобранные предложения после пересчёта цены на общую меру, а медиана показывает середину ряда цен.</p><div id="scenarios" class="scenario-grid"></div><small class="basket-note">Длина полос показывает стоимость в рублях на общей шкале от нуля. Итог рассчитан для указанного количества продуктов. На кассе при покупке целых упаковок сумма может отличаться.</small></section>
<section class="panel"><h2>На каких продуктах можно сэкономить</h2>
<p id="chart-caption"></p>
<p>Для сравнения с ближайшей ценой берём два самых дешёвых магазина. Если их цены совпадают, экономия равна нулю.</p>
<div class="savings-grid"><div><h3>По сравнению с самым дорогим магазином</h3>
<div id="drivers"></div></div>
<div><h3>По сравнению с ближайшим по цене магазином</h3>
<div id="nearest-drivers"></div></div></div></section>
<section id="prices"><h2>Из чего складывается стоимость корзины</h2><p>Для каждого продукта указано количество, которое входит в корзину. Снимите галочку слева, чтобы исключить продукт из расчётов. Верхняя цена в ячейке относится к этому количеству. При выборе минимума или максимума под ней видны исходная цена и фасовка соответствующего предложения. Наведите курсор или нажмите на подчёркнутую строку, чтобы посмотреть все предложения магазина.</p><div id="example" class="math"></div><div class="rank-legend"><span>Цена среди магазинов</span><span class="rank-chip rank-lowest">Низкая</span><span class="rank-chip rank-middle">Средняя</span><span class="rank-chip rank-highest">Высокая</span><span class="rank-chip rank-equal">Цены равны</span></div><div class="scroll"><table><thead><tr><th>Продукт</th><th>Количество</th><th>Где дешевле / экономия</th></tr></thead><tbody id="lines"></tbody><tfoot id="foot"></tfoot></table></div><p class="density-note" hidden><strong class="estimate-mark">*</strong> Отмеченные значения оценочные. Для яиц без указанного количества предполагаем 5 шт. для упаковки 300–400 г и 10 шт. для 450–800 г. Количество нужно проверить в карточке товара. Для молока, кефира, сметаны и сливок используем ρ = 100 / (Ж / 0,93 + С / 1,608 + 100 − Ж − С), где Ж — жирность в процентах (обезжиренный принимаем за 0%), С = 0,09 × (100 − Ж). Масса в кг = объём в л × ρ; объём = масса / ρ. Допущение — 9% сухих веществ в обезжиренной части при 15,5 °C. Для кисломолочных продуктов это приближение, плотность зависит также от состава, температуры и воздуха. Звёздочка у цены означает участие оценочных данных. Исходная цена и фасовка сохраняются в подсказках. <a href="https://dairyprocessinghandbook.tetrapak.com/chapter/chemistry-milk" target="_blank" rel="noopener noreferrer">Формула Tetra Pak</a>.</p></section>
<section id="products"><h2>Предложения магазинов</h2><div class="toolbar"><label for="line">Выбрать продукт</label><select id="line"></select></div><div class="rank-legend" id="evidence-scale"></div><div class="scroll"><table class="ledger"><thead><tr><th>Название в каталоге</th><th>Магазин</th><th>Цена упаковки, ₽</th><th>Фасовка</th><th id="measured-price">₽ / меру сравнения</th><th>Карточка товара</th></tr></thead><tbody id="evidence"></tbody></table></div><p class="density-note" hidden><strong class="estimate-mark">*</strong> Отмеченные значения оценочные. Для яиц без указанного количества предполагаем 5 шт. для упаковки 300–400 г и 10 шт. для 450–800 г. Количество нужно проверить в карточке товара. Для молока, кефира, сметаны и сливок используем ρ = 100 / (Ж / 0,93 + С / 1,608 + 100 − Ж − С), где Ж — жирность в процентах (обезжиренный принимаем за 0%), С = 0,09 × (100 − Ж). Масса в кг = объём в л × ρ; объём = масса / ρ. Допущение — 9% сухих веществ в обезжиренной части при 15,5 °C. Для кисломолочных продуктов это приближение, плотность зависит также от состава, температуры и воздуха. Звёздочка у цены означает участие оценочных данных. Исходная цена и фасовка сохраняются в подсказках. <a href="https://dairyprocessinghandbook.tetrapak.com/chapter/chemistry-milk" target="_blank" rel="noopener noreferrer">Формула Tetra Pak</a>.</p></section>
<section class="panel" id="overlap"><h2>Где одинаковые товары дешевле?</h2>
<div class="cloud-controls">
 <label>Магазины<select id="cloud-pair"></select></label>
 <label>Фасовка<select id="cloud-size">
  <option value="same">Одинаковая</option><option value="different">Разная</option><option value="all">Все фасовки</option>
 </select></label>
 <label>Сравнить цены<select id="cloud-price">
  <option value="pack">За упаковку</option><option value="unit">За кг, л или штуку</option>
 </select></label>
 <label>Совпадения<select id="cloud-status">
  <option value="verified">Проверенные</option><option value="review">Проверить фасовку</option>
 </select></label>
</div>
<p id="cloud-summary" role="status"></p>
<div class="cloud-grid"><div class="cloud-plot">
<div class="cloud-zoom" id="cloud-zoom" role="group" aria-label="Масштаб графика" hidden>
 <button type="button" id="cloud-minus" aria-label="Уменьшить" aria-controls="cloud" disabled>−</button>
 <button type="button" id="cloud-plus" aria-label="Увеличить" aria-controls="cloud">+</button>
 <button type="button" id="cloud-fit" aria-controls="cloud" aria-label="Показать весь график" title="Показать весь график" disabled>
   <svg width="16" height="16" viewBox="0 0 20 20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 7V2H7 M13 2H18V7 M18 13V18H13 M7 18H2V13"/></svg>
 </button>
</div>
<svg id="cloud" tabindex="0" aria-describedby="cloud-guide" viewBox="0 0 510 480" role="group" aria-labelledby="cloud-title"></svg>
<small id="cloud-guide"></small></div>
<div class="cloud-detail">
 <label for="cloud-select" id="cloud-count">Выбрать товар</label>
 <select id="cloud-select"></select>
 <div id="cloud-evidence"></div>
</div></div>
<details><summary>Как мы находим одинаковые товары</summary>
<p>Для Чижика и Пятёрочки сначала проверяем общий PLU. Затем сопоставляем остальные товары по названиям из обоих каталогов, учитывая проверенные варианты написания. Порядок слов и обозначения упаковки могут отличаться. Совпадение по названию не гарантирует идентичный состав.</p>
<p>По умолчанию сравниваем одинаковые фасовки. Для разных размеров можно сравнить сумму за одну упаковку или цену за килограмм, литр, штуку или пакетик. Для весового товара цена из каталога может относиться к указанной мере. Переключатель «Какую цену сравнивать» задаёт минимум, среднее, медиану или максимум среди предложений одной фасовки в каждом магазине.</p>
<p>Каждая точка показывает пару фасовок. Один товар может дать несколько точек. Счётчики показывают результат для каждой пары с округлением до копейки. Фасовки, которые нельзя подтвердить или пришлось оценивать, вынесены в «Проверить фасовку». Они не дают преимущества ни одному магазину.</p>
</details></section>

<details id="method" class="method"><summary>Товары и методика</summary>
<h3>Последний сбор данных по магазинам · МСК</h3>
<dl id="catalog-times"></dl>
<p id="catalog-time-note" hidden>Метка «CSV» означает, что время сбора подтвердить не удалось. Показано время изменения файла.</p>
<p id="catalog-total"></p>
<p>Здесь собраны все подключённые магазины. Выбор магазинов на других вкладках на эту статистику не влияет. Цены и наличие взяты из последних загруженных CSV. В магазине они могут измениться после выгрузки.</p>
<h3>Состав каталогов</h3>
<p>Каждый столбец показывает один магазин. Нажмите на ненулевое число, чтобы увидеть исходные записи, цены и доступные ссылки на товары. Нажмите на заголовок столбца, чтобы отсортировать строки.</p>
<dl id="audit-notes"></dl>
<div class="scroll"><table aria-label="Состав каталогов"><thead><tr><th>Строки каталогов</th></tr></thead><tbody id="audit"></tbody></table></div>
<h3>Товары по разделам</h3>
<p>Здесь учтены все строки, для которых удалось определить раздел. Например, в «Сыры» входят и моцарелла, и пармезан. Эти товары можно искать по названию, а в корзине сравнивать по виду сыра.</p>
<div class="scroll"><table aria-label="Товары по разделам"><thead><tr><th>Раздел каталога</th></tr></thead><tbody id="section-counts"></tbody></table></div>
<h3>Как сравниваем цены</h3>
<p><strong>Умный поиск.</strong> Введите название товара, список через запятую или точку с запятой либо название блюда и число порций. Поиск по названиям учитывает уточнения, например «томатный сок». В локальной версии модель помогает составить список ингредиентов и подобрать другие названия. В Telegram поиск работает по названиям, категориям и синонимам. Цены и предложения берём из каталогов выбранных магазинов.</p>
<p><strong>Готовые корзины.</strong> Можно выбрать набор, изменить количество и отключить лишние позиции. Для каждой позиции сравниваем товары одной группы, в том числе разных марок. Например, филе курицы и крылья относятся к разным группам. В итоговое сравнение входят магазины, где есть цены на все выбранные позиции. Для остальных показываем, чего не хватает.</p>
<p><strong>Фасовка и цена.</strong> Делим цену упаковки на её вес, объём или число единиц и умножаем на количество в корзине. В умном поиске за основу берём самую большую фасовку среди предложений, участвующих в расчёте выбранной цены. До 1 кг или 1 л округляем вверх с шагом 50 г или 50 мл, выше — с шагом 100 г или 100 мл. Например, для 800 и 900 мл сравниваем стоимость 900 мл, а для 930 мл — 950 мл. В готовых корзинах количество задано для каждой позиции. Стоимость целых упаковок на кассе может отличаться.</p>
<p><strong>Какую цену сравнивать.</strong> Для каждого магазина можно выбрать минимум, среднее, медиану или максимум. Среднее учитывает все подходящие предложения. Медиана — цена в середине упорядоченного списка, а при чётном числе предложений — среднее двух центральных цен. Оценочные фасовки отмечены звёздочкой.</p>
<p><strong>Сравнение товаров.</strong> На графике одна точка соответствует паре фасовок в двух магазинах. Для Чижика и Пятёрочки сначала проверяем общий код товара PLU. Затем сопоставляем названия. Можно сравнить цены за упаковку или за общую единицу. Сомнительные фасовки вынесены в «Проверить фасовку» и исключены из подсчёта победителей.</p>
<p><strong>Алкоголь и коктейли.</strong> В каталоге указаны цены за упаковку и за литр, если известен объём. Для списка напитков сравниваем по одной упаковке на позицию и учитываем полноту набора. Во вкладке «Коктейли» можно посмотреть состав напитка и узнать, какие ингредиенты есть в каталоге.</p>
</details>
<footer>Сравнение цен на продукты · ₽</footer></main>
<button id="back-to-top" type="button" aria-label="Наверх" title="Наверх" hidden>↑</button>
<div id="listing-popup" class="source-list" hidden></div>
<script type="application/json" id="data">__DATA__</script><script>
const data=JSON.parse(document.querySelector('#data').textContent);
const availableShops=data.active;
let shops=[...availableShops];
const el=id=>document.getElementById(id), fmt=n=>n.toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2});
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const shopName=s=>(__SHOP_LABELS__[s]||s);
const unitName=u=>({kg:'кг',L:'л',egg:'шт.',piece:'шт.',bag:'пак.',roll:'рул.'}[u]||u);
const estimateMark='<sup class="estimate-mark" aria-label="Оценочное значение">*</sup>';
const roundedPrice=n=>Number(n.toLocaleString('en-US',{useGrouping:false,maximumFractionDigits:2}));
function comparisonSize(size){
 const divisor=size<=1?20:10;
 // Match size_step in Python and tolerate conversion noise at exact boundaries.
 return Math.max(1,Math.ceil((size-1e-9)*divisor))/divisor;
}
function amountLabel(quantity,unit){
 if(quantity===null) return '—';
 if(unit==='egg') return quantity+' шт.';
 if((unit==='kg'||unit==='L')&&!Number.isInteger(quantity)) return Math.round(quantity*1000)+(unit==='L'?' мл':' г');
 return quantity+' '+unitName(unit);
}
function offerPackLabel(offer){
 return ['piece','roll'].includes(offer.unit) ? packLabel(offer.size,offer.unit) : offer.listed_size;
}
function lineDisplayName(line){return line.label || line.name;}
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
function setSortLabel(button,text){
 const split=text.lastIndexOf(' ');
 const tail=document.createElement('span');
 tail.className='sort-tail';tail.textContent=text.slice(split+1);
 button.replaceChildren(text.slice(0,split+1),tail);
}
function enableSorting(id,refresh){
 const headers=el(id).closest('table').tHead.rows[0].cells;
 Array.from(headers).forEach((header,column)=>{
   const button=document.createElement('button');
   button.type='button';
   setSortLabel(button,header.textContent);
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
 return `<details class="price-source" data-line="${esc(lineName)}" data-store="${esc(shop)}" data-metric="${metric}" data-row="${selectedRow??''}"><summary aria-label="${esc(shopName(shop)+' '+caption+', предложения магазина')}">${esc(caption)}${selectedRow && data.products.some(p=>p.line===lineName && p.shop===shop && p.row===selectedRow && p.estimated)?estimateMark:''}</summary><div class="source-list"></div></details>`;
}
function fillListing(detail){
 if(!detail?.matches('details.price-source')) return;
 const list=detail.querySelector('.source-list');
 if(list.childElementCount) return;
 if(detail.dataset.audit){
   showAuditRows(list,detail.dataset.store,detail.dataset.audit);
   return;
 }
 const {line:lineName,store:shop,metric,row}=detail.dataset, selectedRow=Number(row);
 const sorted=data.products.filter(p=>p.line===lineName && p.shop===shop)
   .sort((a,b)=>(metric==='high'?b.rate-a.rate:a.rate-b.rate) || a.row-b.row);
 const n=sorted.length;
 const label=strategies[metric].label+' за единицу';
 function role(index){
   if(metric==='low' && sorted[index].rate===sorted[0].rate) return 'Минимальная цена';
   if(metric==='high' && sorted[index].rate===sorted[0].rate) return strategies.high.label;
   if(metric==='median' && index>=Math.floor((n-1)/2) && index<=Math.floor(n/2)){
     return n%2 ? 'Центральное предложение' : 'Одно из двух центральных предложений';
   }
   return '';
 }
 function annotation(index){
   return [sorted[index].row===selectedRow?'Выбранное предложение':'',role(index)].filter(Boolean).join(' · ');
 }
 const entries=sorted.map((p,i)=>`<article>${annotation(i)?'<small class="price-role">'+annotation(i)+'</small>':''}<strong lang="ru">${esc(p.title)}${p.estimated?estimateMark:''}</strong>
   <small>Фасовка · ${esc(offerPackLabel(p) || 'не указана')}</small>
   ${p.estimated?'<small>'+esc(p.basis)+'</small>':''}
   <small>Цена в каталоге · ₽${fmt(p.price)}</small>
   ${productLink(p)}</article>`).join('');
 list.innerHTML=`<small>${label}</small>${entries}`;
}
function priceRanks(line,metric){
 const ranks={};
 const stores=shops.filter(shop=>line.stats[shop]);
 if(stores.length<2) return ranks;
 // Rank the displayed amounts so two prices shown to the same kopeck share a color.
 const costs=stores.map(shop=>roundedPrice(line.qty*line.stats[shop][metric]));
 const low=Math.min(...costs), high=Math.max(...costs);
 stores.forEach((shop,i)=>{
   if(low===high) ranks[shop]='equal';
   else if(costs[i]===low) ranks[shop]='lowest';
   else if(costs[i]===high) ranks[shop]='highest';
   else ranks[shop]='middle';
 });
 return ranks;
}
function priceCell(line,shop,metric,rank){
 const stats=line.stats[shop];
 if(!stats) return '<td>'+((line.unavailable||[]).includes(shop)?'Нет в наличии':'—')+'</td>';
 let caption='₽'+fmt(stats[metric])+'/'+unitName(line.unit);
 if(metric==='low' || metric==='high'){
   const selected=data.products.filter(p=>p.line===line.name && p.shop===shop && p.rate===stats[metric]);
   const packs=selected.map(p=>'₽'+fmt(p.price)+' · '+(offerPackLabel(p) || amountLabel(p.size,p.unit)));
   caption='В каталоге: '+[...new Set(packs)].join(' / ');
 }
 const approximate=data.products.some(p=>p.line===line.name && p.shop===shop && p.estimated && ((metric!=='low' && metric!=='high') || p.rate===stats[metric]));
 const rankLabel=rank==='equal'?'Цены совпадают':({lowest:'Самая низкая цена',middle:'Средняя по рангу цена',highest:'Самая высокая цена'}[rank]||'');
 const badge=rank?' rank-chip rank-'+rank:'';
 const note=rank?`<span class="sr-only">, ${rankLabel}</span>`:'';
 const cost=`<div class="line-cost${badge}"${rank?' title="'+rankLabel+'"':''}>₽${fmt(line.qty*stats[metric])}${approximate?estimateMark:''}${note}</div><small>за ${amountLabel(line.qty,line.unit)}</small>`;
 return '<td>'+cost+listingHint(line.name,shop,metric,caption)+'<small>Предложений: '+stats.n+'</small></td>';
}
function basketTotals(lines, metric){
 return shops.map(shop=>lines.length && lines.every(line=>line.stats[shop]) ? lines.reduce((total,line)=>total+line.qty*line.stats[shop][metric],0) : null);
}
function ranking(values){
 const priced=values.filter(v=>v!==null);
 if(priced.length<2) return null;
 const low=Math.min(...priced), high=Math.max(...priced);
 const winners=shops.filter((shop,i)=>values[i]!==null && Math.abs(values[i]-low)<.005);
 return {winners,gap:high-low,percent:100*(high-low)/high};
}
function shopOrder(totals){
 return shops.map((shop,i)=>({shop,cost:totals[i]})).sort((a,b)=>(a.cost??Infinity)-(b.cost??Infinity));
}
function basketSavings(totals){
 const ranked=shopOrder(totals).filter(entry=>entry.cost!==null);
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
 if(!shops.length){el('scenarios').replaceChildren();return;}
 const scenarios=Object.entries(strategies).map(([key,profile])=>({...profile,totals:basketTotals(lines,key)}));
 const max=Math.max(1,...scenarios.flatMap(s=>s.totals));
 el('scenarios').innerHTML=scenarios.map(({title,label,totals})=>{
   const bars=shopOrder(totals).map(({shop,cost})=>`<div class="bar-label">${shopLabel(shop)}<b>${cost===null?'Неполная корзина':'₽'+fmt(cost)}</b></div>
     <div class="rail" aria-hidden="true"><i class="fill" data-shop="${esc(shop)}" style="width:${100*cost/max}%"></i></div>`).join('');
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
     `<div class="delta-row"><span>${esc(lineDisplayName(line))}<small>${amountLabel(line.qty,line.unit)}</small></span><div class="gap-track" aria-hidden="true"><i class="fill" data-shop="${esc(first)}" style="width:${100*gap/max}%"></i></div><strong>₽${fmt(gap)}<small>${labels}</small></strong></div>`).join('');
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
 if(unit==='bag') return size+' пак.';
 if(unit==='piece') return size+' шт.';
 if(size>=1) return size.toLocaleString('ru-RU')+' '+unitName(unit);
 return Number((size*1000).toFixed(6)).toLocaleString('ru-RU')+(unit==='L'?' мл':' г');
}
__CATALOG_CHART__
function workedExample(lines,key){
 const line=lines[0];
 if(!line){el('example').textContent='Нет общих продуктов для сравнения.';return;}
 const shop=shops.find(shop=>line.stats[shop]);
 const offers=data.products.filter(p=>p.line===line.name && p.shop===shop).sort((a,b)=>a.rate-b.rate);
 const offer=key==='high'?offers[offers.length-1]:offers[0], stat=line.stats[shop];
 const selection=`${strategies[key].label} по предложениям магазина — ${fmt(stat[key])} ₽/${unitName(line.unit)}.`;
 el('example').innerHTML=`<strong>${esc(lineDisplayName(line))} · ${shopLabel(shop)}</strong><br>
   Цена одной упаковки — ${fmt(offer.price)} ₽ за ${packLabel(offer.size,line.unit)}, или ${fmt(offer.rate)} ₽/${unitName(line.unit)}.
   ${selection} В корзине ${amountLabel(line.qty,line.unit)} этого продукта стоят <b>${fmt(line.qty*stat[key])} ₽</b>.`;
}
function fitHeadline(){
 const heading=el('headline'), text=el('headline-text');
 heading.style.removeProperty('font-size');
 const maximum=parseFloat(getComputedStyle(heading).fontSize);
 let low=1, high=maximum;
 for(let step=0;step<12;step++){
   const size=(low+high)/2;
   heading.style.fontSize=size+'px';
   if(text.scrollHeight<=heading.clientHeight && text.scrollWidth<=heading.clientWidth) low=size;
   else high=size;
 }
 heading.style.fontSize=low+'px';
}
const excludedIngredients=new Map();
function excludedForBasket(){
 const basket=smartBasket.active?smartBasket.name:el('basket').value;
 if(!excludedIngredients.has(basket)) excludedIngredients.set(basket,new Set());
 return excludedIngredients.get(basket);
}
function render(){
 const key=el('metric').value, allLines=basketLines(), excluded=excludedForBasket(), lines=allLines.filter(line=>!excluded.has(line.name)), common=lines.filter(l=>shops.filter(s=>l.stats[s]).length>=2);
 const hasEstimated=data.products.some(product=>product.estimated && shops.includes(product.shop) && lines.some(line=>line.name===product.line));
 for(const note of document.querySelectorAll('.density-note')) note.hidden=!hasEstimated;
 const sums=basketTotals(lines,key);
 const rank=ranking(sums);
 const order=shopOrder(sums), counted=order.filter(x=>x.cost!==null);
 const missing=shops.map(shop=>({shop,items:lines.filter(line=>!line.stats[shop]).map(lineDisplayName)})).filter(entry=>entry.items.length);
 const cheapest=counted.length?counted.filter(entry=>Math.abs(entry.cost-counted[0].cost)<.005):[];
 const winner=!shops.length?'Отметьте магазины для сравнения.':cheapest.length
   ? (counted.length===1?'Полная корзина есть у магазина ':'Самая дешёвая корзина у магазина ')+cheapest.map(({shop})=>shopLabel(shop)).join(' и ')
   : lines.length?'Ни в одном выбранном магазине нет цен на всю корзину.':'Выберите продукты для расчёта корзины.';
 el('headline-text').innerHTML=winner;
 fitHeadline();
 const difference=(label,other)=>{const gap=other.cost-counted[0].cost;return `Разница между самой дешёвой и ${label} корзиной — ${fmt(gap)} ₽ (${fmt(100*gap/other.cost)}%).`;};
 const unknown=shops.filter(shop=>data.unknown_stock.includes(shop));
 el('verdict').textContent=shops.length?`В выбранной корзине позиций: ${lines.length}. ${unknown.length?'Цены на полную корзину найдены':'Полная корзина доступна'} в ${counted.length} из ${shops.length} магазинов. `+(rank?difference('ближайшей по цене',counted[1])+' '+difference('самой дорогой',counted.at(-1)):counted.length?'Для сравнения стоимости нужны хотя бы две полные корзины.':''):'';
 el('totals').innerHTML=order.map(({shop,cost})=>'<div>'+shopLabel(shop)+'<b>'+(cost===null?(lines.length?'Неполная корзина':'—'):'₽'+fmt(cost))+'</b></div>').join('');
 el('availability').innerHTML=missing.map(({shop,items})=>shopLabel(shop)+' · нет сравнимых цен: '+items.map(esc).join(', ')+'.').map(text=>`<div>${text}</div>`).join('');
 const changes=common.map(l=>({...l,...ranking(shops.map(s=>l.stats[s]?l.qty*l.stats[s][key]:null))})).sort((a,b)=>b.gap-a.gap);
 catalogChart(key);
 scenarioChart(lines);
 differenceChart(changes,key);
 workedExample(common,key);
 el('foot').innerHTML=`<tr><th colspan="2">Полная корзина · позиций: ${lines.length}</th>${sums.map(n=>'<td><b>'+(n===null?'—':'₽'+fmt(n))+'</b></td>').join('')}<td>${rank?'₽'+fmt(rank.gap):'—'}</td></tr>`;
 const cost=shop=>line=>line.stats[shop] ? line.qty*line.stats[shop][key] : null;
 const savings=line=>changes.find(x=>x.name===line.name)?.gap;
 const ordered=sortedRows('lines',allLines,[lineDisplayName,l=>l.qty,...shops.map(cost),savings]);
 el('lines').innerHTML=ordered.map(l=>{
 const result=changes.find(x=>x.name===l.name);
 const ranks=priceRanks(l,key);
 return '<tr class="'+(excluded.has(l.name)?'ingredient-excluded':'')+'"><td><label class="ingredient-toggle"><input type="checkbox" data-ingredient="'+esc(l.name)+'" '+(excluded.has(l.name)?'':'checked')+' aria-label="'+esc('Учитывать '+lineDisplayName(l))+'"><span>'+esc(lineDisplayName(l))+'<small>'+l.group+' · ₽/'+unitName(l.unit)+'</small></span></label></td><td>'+amountLabel(l.qty,l.unit)+'</td>'+shops.map(s=>priceCell(l,s,key,ranks[s])).join('')+'<td>'+(result?result.winners.map(shopLabel).join(' / ')+'<small>₽'+fmt(result.gap)+'</small>':(excluded.has(l.name)?'Отключено':'Вне корзины'))+'</td></tr>'}).join('');
 labelTableCells('prices');
 if(typeof renderSmartMixed==='function')renderSmartMixed();
}
el('lines').addEventListener('change',event=>{
 const checkbox=event.target.closest('input[data-ingredient]');
 if(!checkbox)return;
 const excluded=excludedForBasket();
 if(checkbox.checked)excluded.delete(checkbox.dataset.ingredient);
 else excluded.add(checkbox.dataset.ingredient);
 render();
 const restored=Array.from(el('lines').querySelectorAll('input[data-ingredient]')).find(input=>input.dataset.ingredient===checkbox.dataset.ingredient);
 restored?.focus({preventScroll:true});
});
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
 const name=el('line').value;
 const line=lineByName.get(name)||searchedLines.get(name);
 const header=el('measured-price').querySelector('button');
 setSortLabel(header,line?.qty!=null?'₽ / '+amountLabel(line.qty,line.unit).replaceAll(' ',' '):'₽ / меру сравнения');
 header.title='Сортировка: '+header.textContent;
 const measuredCost=p=>p.rate*line.qty;
 const rows=data.products.filter(p=>p.line===name && shops.includes(p.shop)).sort((a,b)=>a.shop.localeCompare(b.shop)||a.rate-b.rate);
 const displayedCost=p=>roundedPrice(measuredCost(p));
 const prices=rows.map(displayedCost);
 const low=Math.min(...prices), high=Math.max(...prices);
 el('evidence-scale').innerHTML=!prices.length?'':low===high
   ? `<span class="rank-chip rank-equal">Все предложения · ₽${fmt(low)}</span>`
   : `<span>Минимум · ₽${fmt(low)}</span><i class="price-gradient-key" aria-hidden="true"></i><span>Максимум · ₽${fmt(high)}</span>`;
 const ordered=sortedRows('evidence',rows,[p=>p.title,p=>p.shop,p=>p.price,p=>p.size,measuredCost,p=>p.url||null]);
 el('evidence').innerHTML=ordered.map(p=>'<tr><td>'+listingHint(p.line,p.shop,el('metric').value,p.title,p.row)+'</td><td>'+shopLabel(p.shop)+'</td><td>'+fmt(p.price)+'</td><td>'+packLabel(p.size,p.unit)+(p.estimated?estimateMark:'<small>'+esc(p.basis)+'</small>')+'</td><td>'+measuredPriceBadge(displayedCost(p),low,high)+(p.estimated?estimateMark:'')+'</td><td>'+productLink(p)+'</td></tr>').join('');
 labelTableCells('products');
}
const lineByName=new Map(data.lines.map(line=>[line.name,line]));
const searchedLines=new Map();
const catalogProducts=data.products.slice();
const smartBasket={name:'Умная корзина (текущая)',items:null,active:false};
__BASKET_EDITOR__
function basketLines(){
 const name=el('basket').value;
 if(smartBasket.active) return smartBasket.items?smartBasketLines():[];
 return customBaskets.has(name)?customBaskets.get(name).map(searchIngredient):data.baskets[name].map(item=>lineByName.get(item));
}
function selectBasket(){
 el('delete-basket').disabled=smartBasket.active||!customBaskets.has(el('basket').value);
 el('basket-status').textContent='';
 const select=el('line'), previous=select.value, lines=basketLines();
 select.replaceChildren(...lines.map(line=>new Option(lineDisplayName(line),line.name)));
 if(lines.some(line=>line.name===previous)) select.value=previous;
 render();
 evidence();
}
el('basket').onchange=selectBasket;
const auditNotes={
 'Товары раздела':'Все строки раздела в каталоге магазина. В карточке товара можно проверить цену и фасовку.',
 'не указано количество яиц':'Не удалось определить число яиц в упаковке и рассчитать цену за штуку.',
 'Строк в каталоге':'Все строки исходного CSV, включая повторы и товары, которых нет в наличии.',
 'Категория определена':'Дашборд нашёл группу сравнения и рассчитал цену за общую единицу. Например, свежий виноград сравнивается по цене за килограмм, а изюм входит в отдельную группу.',
 'Только раздел каталога':'Товар можно найти в разделе и выбрать по названию. Для автоматического сравнения в корзине нужна более точная группа. Например, в разделе «Сыры» есть и моцарелла, и пармезан.',
 'Категория не определена':'По названию и разделам CSV дашборд не смог определить вид товара. Товар может находиться в умном поиске по названию. Это число включает товары с незнакомыми названиями и товары, для которых пока нет подходящей категории.',
 'Нет в наличии':'Магазин отметил товар как отсутствующий в продаже. Дашборд исключает его из поиска и расчёта цен.',
 'Повторные записи товара':'Дополнительные строки одного товара в каталоге магазина. В расчёт входит одна запись.',
 'Цена не указана':'В CSV пустое поле цены. Рассчитать стоимость товара в корзине невозможно.',
 'некорректная цена':'Цена равна нулю, отрицательна или записана в формате, который дашборд не смог прочитать.',
 'Расхождение в фасовке':'В названии и в поле фасовки указаны разные количества товара. Например, в названии указано 500 г, а в поле фасовки — 400 г.',
 'Неизвестная или несовместимая фасовка':'Для группы сравнения не удалось определить нужный вес, объём или количество. Например, для расчёта цены за рулон указан только вес упаковки.',
 'Несовместимые единицы':'Единицу цены из каталога нельзя перевести в единицу группы по имеющимся данным. Например, для пересчёта цены за штуку в цену за килограмм нужен вес.',
 'расхождение в количестве яиц':'Количество яиц в названии отличается от количества в поле фасовки. Дашборд исключает такую упаковку из расчёта корзины.'
};
// Keep full department listings separate from comparable basket rows.
const sectionRows=new Map();
for(const store of availableShops){
 const sections=new Map();
 const details=Object.values(data.audit_details[store]).flat();
 const entries=catalogProducts.filter(p=>p.shop===store).concat(details);
 for(const p of entries){
   if(!p.section)continue;
   if(!sections.has(p.section))sections.set(p.section,[]);
   sections.get(p.section).push(p);
 }
 for(const rows of sections.values())rows.sort((a,b)=>a.title.localeCompare(b.title,'ru'));
 sectionRows.set(store,sections);
}
function auditCell(reason,shop,section=""){
 const count=section?sectionRows.get(shop).get(section)?.length||0:data.audits[shop][reason]||0;
 if(!count)return '0';
 return `<details class="price-source" data-section="${esc(section)}" data-audit="${esc(reason)}" data-store="${esc(shop)}"><summary aria-label="${esc(shopName(shop)+', '+(section||reason)+', '+count)}">${count}</summary><div class="source-list"></div></details>`;
}
function showAuditRows(list,shop,reason,start=0){
 const details=data.audit_details[shop];
 const section=list.closest('[data-section]')?.dataset.section;
 let rows=section?sectionRows.get(shop).get(section)||[]:details[reason]||[];
 const search=list.closest('[data-unpriced]')?.querySelector('input');
 if(search){
   const terms=normalized(search.value).split(/\s+/).filter(Boolean);
   if(terms.length)rows=rows.filter(p=>terms.every(t=>normalized(p.title).includes(t)));
 }
 const count=search||section?rows.length:data.audits[shop][reason];
 if(reason==='Категория определена')rows=catalogProducts.filter(p=>p.shop===shop);
 if(reason==='Строк в каталоге'){
   rows=catalogProducts.filter(p=>p.shop===shop).concat(...Object.values(details)).sort((a,b)=>a.row-b.row);
 }
 const limit=30, end=Math.min(start+limit,rows.length);
 const entry=p=>{
   const price=p.raw_price||p.price;
   const pack=p.raw_size||p.listed_size;
   const label=(p.section?'<small>Раздел · '+esc(p.section)+'</small>':'')+(p.line?'<small>Группа · '+esc(p.line)+'</small>':'');
   return `<article><strong>${esc(p.title)}${p.estimated?estimateMark:''}</strong>${label}<small>Фасовка · ${esc(pack||'не указана')}</small><small>Цена в каталоге · ${price?esc(price)+' ₽':'не указана'}</small><small>Строка CSV · ${p.row} · ${productLink(p,shop)}</small></article>`;
 };
 const pageButton=(offset,title)=>`<button type="button" data-offset="${offset}" data-audit="${esc(reason)}" data-store="${esc(shop)}">${title}</button>`;
 const pager=rows.length>limit?`<div class="audit-pages">${start?pageButton(start-limit,'Назад'):''}<span>${start+1}–${end} из ${rows.length}</span>${end<rows.length?pageButton(end,'Далее'):''}</div>`:'';
 const note=rows.length<count?'<small>В этом снимке доступны сведения по '+rows.length+' из '+count+' строк.</small>':'';
 list.innerHTML=`<strong>${esc(shopName(shop))} · ${esc(section||reason)} (${count})</strong><small>${esc(auditNotes[reason]||'')}</small>${note}${pager}`+rows.slice(start,end).map(entry).join('');
 list.scrollTop=0;
}
document.addEventListener('click',event=>{
 const button=event.target.closest('.audit-pages button');
 if(!button)return;
 const {store,audit,offset}=button.dataset;
 showAuditRows(button.closest('.source-list'),store,audit,Number(offset));
});
function renderUnpricedShops(){
 const reason='Цена не указана';
 const target=el('unpriced-shops');
 const existing=new Map([...target.children].map(node=>[node.dataset.unpriced,node]));
 for(const [shop,node] of existing)if(!shops.includes(shop))node.remove();
 for(const shop of shops){
   const count=data.audits[shop][reason];
   if(!count || existing.has(shop))continue;
   const panel=document.createElement('details');
   panel.dataset.unpriced=shop;
   panel.innerHTML=`<summary>${esc(shopName(shop))} · ${count.toLocaleString('ru-RU')} товаров без цены · Поиск по каталогу</summary>
     <input type="search" aria-label="Поиск по каталогу ${esc(shopName(shop))}" placeholder="Название товара или бренд">
     <div class="source-list"></div>`;
   const list=panel.querySelector('.source-list');
   panel.ontoggle=()=>{if(panel.open && !list.childElementCount)showAuditRows(list,shop,reason)};
   panel.querySelector('input').oninput=()=>showAuditRows(list,shop,reason);
   target.append(panel);
 }
}
function renderCatalogTable(id,labels,section=false){
 const target=el(id), header=target.closest('table').tHead.rows[0];
 header.insertAdjacentHTML('beforeend',availableShops.map(shop=>'<th scope="col" data-shop="'+esc(shop)+'">'+esc(shopName(shop))+'</th>').join(''));
 const columns=[key=>key,...availableShops.map(shop=>key=>section?
   sectionRows.get(shop).get(key)?.length||0:data.audits[shop][key]||0)];
 function refresh(){
   const ordered=sortedRows(id,labels,columns);
   target.innerHTML=ordered.map(key=>'<tr><td>'+esc(key)+'</td>'+availableShops.map(shop=>
     '<td>'+(section?auditCell('Товары раздела',shop,key):auditCell(key,shop))+'</td>').join('')+'</tr>').join('');
 }
 enableSorting(id,refresh);
 refresh();
}
function renderCatalogStats(){
 const times=data.catalog_times||{};
 el('catalog-times').innerHTML=availableShops.map(shop=>{
   const stamp=times[shop];
   const date=stamp?'<time datetime="'+esc(stamp.iso)+'">'+esc(stamp.label)+'</time>':'Дата неизвестна';
   const source=stamp?.source==='csv'?'<small>CSV</small>':'';
   return '<div data-shop="'+esc(shop)+'"><dt>'+esc(shopName(shop))+'</dt><dd>'+date+source+'</dd></div>';
 }).join('');
 el('catalog-time-note').hidden=!availableShops.some(shop=>times[shop]?.source==='csv');

 const total=key=>availableShops.reduce((sum,shop)=>sum+(data.audits[shop][key]||0),0).toLocaleString('ru-RU');
 el('catalog-total').textContent='Магазинов: '+availableShops.length+' · Строк в каталогах: '+total('Строк в каталоге')+' · Сопоставимых предложений: '+total('Категория определена');
 const reasons=new Set(availableShops.flatMap(shop=>Object.keys(data.audits[shop])));
 reasons.delete('Наличие не указано');
 const labels=[...Object.keys(auditNotes).filter(key=>reasons.has(key)),...Array.from(reasons).filter(key=>!auditNotes[key])];
 el('audit-notes').innerHTML=labels.map(key=>'<dt>'+esc(key)+'</dt><dd>'+esc(auditNotes[key]||'Строки, отмеченные при проверке каталога.')+'</dd>').join('');
 renderCatalogTable('audit',labels);
 const sections=new Set(availableShops.flatMap(shop=>[...sectionRows.get(shop).keys()]));
 renderCatalogTable('section-counts',[...sections].sort(collator.compare),true);
}
// A native title tooltip cannot contain a clickable link. Keep click-to-expand
// details for touch and keyboard, and show the same entries on mouse hover.
function enableListingHover(){
 const popup=el('listing-popup');
 let owner=null, timer;
 function close(){clearTimeout(timer);popup.hidden=true;owner=null;}
 document.addEventListener('toggle',event=>{if(event.target.open)fillListing(event.target);},true);
 function scheduleClose(){clearTimeout(timer);timer=setTimeout(close,180);}
 document.addEventListener('pointerover',event=>{
   if(event.pointerType!=='mouse') return;
   if(popup.contains(event.target)){clearTimeout(timer);return;}
   const summary=event.target.closest('.price-source > summary');
   if(!summary || summary.parentElement.open) return;
   clearTimeout(timer);
   if(owner===summary) return;
   owner=summary;
   fillListing(summary.parentElement);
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
 document.addEventListener('click',event=>{if(!event.composedPath().includes(popup)){
   close();
   for(const detail of document.querySelectorAll('details.price-source[open]')){
     if(!detail.contains(event.target)) detail.open=false;
   }
 }});
 document.addEventListener('keydown',event=>{if(event.key==='Escape') close();});
 window.addEventListener('resize',close);
 document.addEventListener('scroll',event=>{if(!popup.contains(event.target)) close();},true);
}
enableListingHover();
const selectionControls=document.createElement('div');
selectionControls.className='selection-controls';
for(const [label,include] of [['Вкл. все',true],['Выкл. все',false]]){
 const button=document.createElement('button');
 button.type='button';button.textContent=label;
 button.onclick=()=>{
   const excluded=excludedForBasket();
   excluded.clear();
   if(!include)for(const line of basketLines())excluded.add(line.name);
   render();
 };
 selectionControls.append(button);
}
function updateShopSelection(){
 shops=availableShops.filter(shop=>el('shop-'+shop).checked);
 renderUnpricedShops();
 searchedLines.clear();
 data.products=catalogProducts.slice();
 el('listing-popup').hidden=true;
 el('ingredient-options').replaceChildren(...data.lines.filter(line=>shops.some(shop=>line.stats[shop])).map(line=>new Option(line.name)));

 const pairSelect=el('cloud-pair');
 const previousPair=pairSelect.value;
 const pairOptions=data.pairs.flatMap((pair,index)=>pair.shops.every(shop=>shops.includes(shop))?
   [new Option(pair.shops.map(shopName).join(' / '),String(index))]:[]);
 pairSelect.replaceChildren(...pairOptions);
 if(pairOptions.some(option=>option.value===previousPair)) pairSelect.value=previousPair;
 else el('cloud-select').selectedIndex=0;
 pairSelect.disabled=!pairOptions.length;

 const shopHeaders=shops.map(shop=>`<th scope="col" data-shop="${esc(shop)}">${esc(shopName(shop))}</th>`).join('');
 el('lines').closest('table').tHead.rows[0].innerHTML='<th>Продукт</th><th>Количество</th>'+shopHeaders+'<th>Где дешевле / экономия</th>';
 sortState.delete('lines');
 enableSorting('lines',render);
 el('lines').closest('table').tHead.rows[0].cells[0].append(selectionControls);
 selectBasket();
 if(el('smart-plan') && !el('smart-plan').hidden && typeof renderSmartPreview==='function')renderSmartPreview();
}
const originalShops=availableShops.filter(shop=>!data.additional_shops.includes(shop));
const additionalShops=availableShops.filter(shop=>data.additional_shops.includes(shop));
const groceryShops=__GROCERY_SHOPS__;
const extraGroceries=additionalShops.filter(shop=>groceryShops.includes(shop));
const liquorShops=additionalShops.filter(shop=>!groceryShops.includes(shop));
function shopFilterGroup(group,checked){
 if(!group.length) return '';
 const options=group.map(shop=>`<label data-shop="${esc(shop)}"><input type="checkbox" id="shop-${esc(shop)}"${checked?' checked':''}>${esc(shopName(shop))}</label>`).join('');
 return `<div class="shop-group">${options}</div>`;
}
const groceryFilters=shopFilterGroup(originalShops,true)+shopFilterGroup(extraGroceries,false);
const liquorFilters=shopFilterGroup(liquorShops,false);
el('shop-filters').innerHTML=[groceryFilters,liquorFilters].filter(Boolean)
 .map(filters=>`<div class="shop-row">${filters}</div>`).join('');
el('shop-filters').onchange=updateShopSelection;
enableSorting('evidence',evidence);
el('line').onchange=evidence;el('metric').onchange=()=>{
 if(smartBasket.active && smartBasket.items){
   searchedLines.clear();
   data.products=catalogProducts.slice();
   renderSmartPreview();
 }
 render();
 evidence();
};
document.querySelector('a[href="#method"]').onclick=()=>el('method').open=true;
if('scrollRestoration' in history) history.scrollRestoration='manual';
window.addEventListener('pageshow',()=>window.scrollTo(0,0));
const backToTop=el('back-to-top');
function updateBackToTop(){backToTop.hidden=window.scrollY<160;}
window.addEventListener('scroll',updateBackToTop,{passive:true});
window.addEventListener('pageshow',updateBackToTop);
backToTop.onclick=()=>{
 el('page-top').focus({preventScroll:true});
 window.scrollTo({top:0,behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
};
const headlineObserver=new ResizeObserver(fitHeadline);
headlineObserver.observe(el('headline'));
document.fonts.ready.then(fitHeadline);
renderCatalogStats();
updateShopSelection();
updateBackToTop();
__SMART_SCRIPT__
</script></html>'''


def render_page(data, *, smart_panel='', smart_script=''):
    project_dir = Path(__file__).resolve().parents[1]
    payload = json.dumps(data, separators=(',', ':'), ensure_ascii=False, allow_nan=False).replace('<', r'\u003c')
    logo = base64.b64encode((project_dir / 'assets' / 'greedy_toad_logo.png').read_bytes()).decode('ascii')
    editor = (project_dir / 'assets' / 'basket-editor.js').read_text(encoding='utf-8')
    chart = (project_dir / 'assets' / 'catalog-chart.js').read_text(encoding='utf-8')
    labels = {key: SHOP_NAMES[key] for key in data.get("active", []) if key in SHOP_NAMES}
    groceries = [shop for shop in ('Lenta', 'Perekrestok') if shop in labels]
    template = "".join(line for line in HTML.splitlines(keepends=True)
                       if not any(line.startswith(f'[data-shop="{shop}"]') for shop in PAUSED_SHOPS))
    return (template.replace('__SHOP_LABELS__', json.dumps(labels, ensure_ascii=False))
            .replace('__GROCERY_SHOPS__', json.dumps(groceries))
            .replace('__CATALOG_CHART__', chart).replace('__BASKET_EDITOR__', editor).replace('__LOGO__', 'data:image/png;base64,' + logo)
            .replace('__SMART_PANEL__', smart_panel).replace('__SMART_SCRIPT__', smart_script)
            .replace('__DATA__', payload))


def export_categories(folder, output):
    """Export all records from available store CSVs, including excluded offers."""
    files = {shop: folder / filename for shop, filename in catalog_files(folder).items()
             if (folder / filename).is_file()}
    if not files:
        raise ValueError(f'No store catalogs found in {folder}')
    if output.resolve() in {path.resolve() for path in files.values()}:
        raise ValueError('Choose an output path different from the source catalogs.')

    output.parent.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        temporary = Path(directory) / output.name
        with temporary.open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(['Магазин', 'Файл', 'Строка CSV', 'Код или ID', 'Товар', 'Раздел',
                             'Группа', 'Подгруппа сравнения', 'Единица', 'Результат проверки',
                             'Фасовка', 'Цена, ₽', 'Исходная категория', 'Ссылка'])
            for shop, path in files.items():
                for item in iter_shop_rows(path, shop, include_unknown_stock=True):
                    row, staple = item.source, item.staple
                    writer.writerow([
                        shop, path.name, item.number, item.identifier, row['name'], item.section,
                        staple.group if staple else '', staple.name if staple else '',
                        staple.unit if staple else '', item.status, item.listed_size, item.raw_price,
                        item.category, row.get('product_url') or row.get('url') or '',
                    ])
                    counts[item.status] += 1
        if not counts:
            raise ValueError('No product rows found')
        temporary.replace(output)
    return counts


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description='Export dashboard product groups for the current CSV catalogs.')
    parser.add_argument('--folder', type=Path, default=root / 'product_lists', help='Store CSV directory')
    parser.add_argument('--output', type=Path, default=root / 'outputs' / 'catalog_categories.csv',
                        help='Destination CSV')
    args = parser.parse_args()
    try:
        counts = export_categories(args.folder, args.output)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f'Catalog export failed: {error}\n')
    print(f'{args.output} — {sum(counts.values())} rows')
    for status, count in counts.most_common():
        print(f'{status}: {count}')


if __name__ == '__main__':
    main()
