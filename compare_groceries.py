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


def egg_staple(grade):
    code = '[0оo]' if grade == 0 else str(grade)
    return Staple(f'Куриные яйца С{grade}', 'Молочные продукты и яйца', 'egg', 10,
                  rf'^(?=.*\b[сc]\s*-?\s*{code}\b)(?:яйц[оа]\b.*\bкурин|курин\w*\s+яйц[оа]\b)')


# Illustrative quantities are editable here. A product can enter only one line.
STAPLES = [
    Staple('Нарезной батон', 'Хлеб', 'kg', .4, r'^батон\b', r'отруб|горчич|изюм|сдоб'),
    Staple('Бородинский хлеб', 'Хлеб', 'kg', .5, r'^хлеб\b.*бородинск'),
    Staple('Пшеничный тостовый хлеб', 'Хлеб', 'kg', .5, r'^хлеб\b.*тостов', r'ржан|зерн|изюм|отруб'),
    Staple('Зерновой хлеб', 'Хлеб', 'kg', .5, r'^хлеб\b.*(?:зернов|мультизлак|\d+\s*злак)'),
    Staple('Молоко', 'Молочные продукты и яйца', 'L', 2, r'^молоко\b', r'сгущ|сухое|кокос|соев|миндаль|овсян|рисов|гречнев'),
    Staple('Сливочное масло', 'Молочные продукты и яйца', 'kg', .18, r'^масло\b.*сливоч', r'спред|растительн'),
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
    Staple('Чеснок', 'Овощи', 'kg', 1, r'^чеснок\b', r'сушен|терты|измельчен|копчен|молот'),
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
    Staple('Редис', 'Овощи, грибы и зелень', 'kg', .5, r'^редис(?:ка)?\b', r'дайкон|семена'),
    Staple('Зелёный лук', 'Овощи, грибы и зелень', 'kg', .1, r'^(?:лук\b.*зелен|зеленый лук)', r'заморож|сушен'),
    Staple('Укроп', 'Овощи, грибы и зелень', 'kg', .1, r'^укроп\b', r'заморож|сушен|семена'),
    Staple('Квас', 'Напитки', 'L', 1, r'^квас\b', r'сусло|сухой|концентрат'),
    Staple('Кефир', 'Молочные продукты', 'L', 1, r'^кефир\b'),
    Staple('Газированная вода', 'Напитки', 'L', 1, r'^вода\b.*газ', r'негаз|со вкусом|аромат|лимон|сок'),
    Staple('Сладкий перец', 'Овощи, грибы и зелень', 'kg', .5, r'^перец\b.*(?:сладк|болгарск|ласточка|рамиро)', r'молот|сушен|маринов'),
    Staple('Перец чили', 'Овощи, грибы и зелень', 'kg', .1, r'^перец\b.*(?:чили|острый)', r'молот|сушен|маринов|консерв|солен|заморож'),
    Staple('Сливки', 'Молочные продукты', 'L', .2, r'^сливки\b', r'сухие|взбит|растительн|кокос|сгущ'),
    Staple('Шампиньоны', 'Овощи, грибы и зелень', 'kg', .5, r'^(?:грибы )?шампиньоны\b', r'консерв|маринов|заморож|стерилиз|в рассоле|в банке'),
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
    Staple('Яблоки', 'Фрукты', 'kg', 1, r'^яблоки\b', r'сушен|чипсы|пюре'),
    Staple('Бананы', 'Фрукты', 'kg', 1, r'^бананы\b', r'сушен|чипсы'),
    Staple('Апельсины', 'Фрукты', 'kg', 1, r'^апельсины\b', r'сушен|чипсы'),
    Staple('Мандарины', 'Фрукты', 'kg', 1, r'^мандарины\b', r'сушен|чипсы'),
    Staple('Груши', 'Фрукты', 'kg', 1, r'^груши\b', r'сушен|чипсы'),
]
BASKETS.update({
    'Чай и кофе': [item.name for item in EXTRA_ITEMS[:8]],
    'Сладости': [item.name for item in EXTRA_ITEMS[8:21]],
    'Фрукты и соки': ['Яблоки', 'Бананы', 'Апельсины', 'Мандарины', 'Груши', 'Сок яблочный', 'Сок апельсиновый'],
})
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
BASKETS['Чай и кофе'] += [item.name for item in TEA_BAGS]

NON_FOOD_BASKETS = {
    'Для дома и уборки': [
        ('Средство для ручного мытья посуды', 'L', .5, r'^(?:гель|средство)\b.*мытья посуды', r'посудомоеч'),
        ('Гель для стирки цветного белья', 'L', 1, r'^гель\b(?=.*стирк).*(?:цветн|color\b|колор)', ''),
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
BASKETS.update({basket: [item[0] for item in items] for basket, items in NON_FOOD_BASKETS.items()})
COMPARISON_ITEMS = (*STAPLES, egg_staple(0), egg_staple(2), *RECIPE_ITEMS, *EXTRA_ITEMS, *CANNED_ITEMS, *NON_FOOD_ITEMS)
NON_FOOD_CATEGORIES = {
    'Для дома и уборки': (r'household goods|personal care|laundry and cleaning|бытовая химия|'
                         r'кухня, дом, дача|бумага и салфетки|стирка и уборка|полезные мелочи|пятерочка» выручает'),
    'Красота и гигиена': r'personal care|гигиена|пятерочка» выручает',
    'Для питомцев': r'pet supplies|для животных|пятерочка» выручает',
}

def tea_bag_count(name, field):
    if not re.match(r'^(?:чай\b|иван-чай\b)', name):
        return None
    if any(amount(m)[0] == 'L' for m in re.finditer(MEASURE, field.lower() + ' ' + name)):
        return None
    count = re.search(r'(\d+)\s*(?:пак(?:ет(?:ик)?(?:ов|а|и)?)?\.?|пирамид\w*|шт\.?)\b', name + ' ' + field.lower())
    if not count:
        count = re.search(r'(\d+)\s*[*хx×]\s*\d+(?:[.,]\d+)?\s*г\b', name)
    return int(count[1]) if count and int(count[1]) > 0 else None

SHOPS = {
    'Chizhik': ('plu', 'price', 'weight', 'parent_category', 'in_stock', 'True'),
    'Magnit': ('product_url', 'price_rub', 'weight_or_volume', 'category', 'stock_status', 'in_stock'),
    '5_Ka': ('plu', 'price', 'weight', 'parent_category', 'in_stock', 'True'),
}
FILES = {shop: f'{shop}_ALL_PRODUCTS.csv' for shop in SHOPS} | {'5_Ka': '5_KA_ALL_PRODUCTS.csv'}
ADDITIONAL_CATALOGS = {
    'Bristol': ('bristol_products.csv', 'category_name'),
    'Hochu': ('hochu_products.csv', 'category_name'),
    'Portmarket': ('portmarket_products.csv', 'category'),
    'Rusalka': ('rusalka_products.csv', 'category'),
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
        if staple.name == 'Шампиньоны' and re.search(r'консерв|canned', category, re.I):
            continue
        if staple.group == 'Фрукты' and staple in EXTRA_ITEMS:
            if not re.search(r'Vegetables and fruits|Фрукты и ягоды|Овощи, фрукты, орехи', category):
                continue
            if re.search(r'консерв|canned', category, re.I) or re.search(PREPARED + r'|сироп|сахар', name):
                continue
        if staple.group == 'Овощи':
            if name.strip() != 'чеснок' and not ('Vegetables and fruits' in category or 'Овощи, грибы, зелень' in category or 'Овощи, фрукты, орехи' in category):
                continue
            if re.search(PREPARED, name):
                continue
        return staple


def catalog_name_key(name):
    name = name.lower().replace('ё', 'е')
    name = re.sub(r'(\d+)\s*(?:(?:пак\w*|шт)\.?\s*)?[*хx×]\s*(?=\d)', '', name)
    name = re.sub(MEASURE, ' ', name)
    name = re.sub(r'\b\d+\s*(?:пак(?:ет\w*)?|пирамид\w*)\.?', ' ', name)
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
    if bags:
        size, unit, step, basis = bags, 'bag', 1, 'количество чайных пакетиков'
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
                                  basis=basis if unit != 'piece' else '', estimated=unit != 'piece' and basis.startswith('*'), cost=price / size * step)


def catalog_overlap(left, right):
    def by_name(catalog):
        groups = defaultdict(list)
        for (name, unit, _), offers in catalog.items():
            groups[name, unit].extend(offers)
        return groups

    left, right = by_name(left), by_name(right)
    points = []
    for name, unit in sorted(left.keys() & right.keys()):
        groups = [left[name, unit], right[name, unit]]
        step = 1 if unit in ('piece', 'bag') else size_step(max(min(p['size'] for p in group) for group in groups))
        offers = [[dict(p, cost=p['price'] / p['size'] * step) for p in group] for group in groups]
        points.append(dict(name=name, unit=unit, step=step, offers=offers))
    return points


def read_shop(folder, shop, *, include_unknown_stock=False):
    if shop in ADDITIONAL_CATALOGS:
        filename, category = ADDITIONAL_CATALOGS[shop]
        identity, price, weight, stock, available = 'product_id', 'price', None, None, None
    else:
        filename = FILES[shop]
        identity, price, weight, category, stock, available = SHOPS[shop]
    path = folder / filename
    seen, products, audit = set(), [], Counter()
    catalog = defaultdict(list)
    evidence = defaultdict(list)
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        required = {identity, price, weight, category, stock, 'name'} - {None}
        if missing := required - set(reader.fieldnames or []):
            raise ValueError(f'{path.name} lacks columns {sorted(missing)}')
        rows = list(reader)
        categories = defaultdict(set)
        def product_key(row):
            return row[identity] or (row['name'], row.get(weight, ''), row[price])
        for row in rows:
            categories[product_key(row)].add(CATALOG_CATEGORIES.get(row[category], row[category]))
        for row_number, row in enumerate(rows, 2):
            key = product_key(row)
            name = offer_name(row['name'])
            category_text = ' | '.join(sorted(categories[key]))
            raw_size = row.get(weight, '')
            raw = dict(title=row['name'], listed_size=raw_size, raw_price=row[price],
                       url=row.get('product_url') or row.get('url') or '', row=row_number)
            audit['Строк в каталоге'] += 1
            if stock and include_unknown_stock and row[stock] == 'unknown':
                audit['Наличие не указано'] += 1
            if stock and row[stock] != available and not (include_unknown_stock and row[stock] == 'unknown'):
                staple = classify(name, category_text, raw_size)
                raw['line'] = staple.name if staple else None
                evidence['Нет в наличии'].append(raw)
                audit['Нет в наличии'] += 1
                continue
            if key in seen:
                evidence['Повторные записи товара'].append(raw)
                audit['Повторные записи товара'] += 1
                continue
            seen.add(key)
            rub, listed_size, quoted = price_and_basis(row[price], raw_size)
            url = (row.get('product_url') or row.get('url') or '').strip()
            if math.isfinite(rub) and rub > 0:
                offer = catalog_offer(row['name'], listed_size, rub, row_number, url, quoted)
                if offer:
                    match_key, listing = offer
                    catalog[match_key].append(listing)
            staple = classify(name, category_text, listed_size)
            if not staple:
                audit['Вне состава корзины'] += 1
                continue
            size, basis = pack_size(name, listed_size, staple.unit, quoted)
            if not size or not math.isfinite(rub) or rub <= 0:
                if basis in ('Неизвестная или несовместимая фасовка', 'Несовместимые единицы', 'Расхождение в фасовке'):
                    evidence[basis].append(raw)
                audit[basis if not size else 'некорректная цена'] += 1
                continue
            products.append(dict(shop=shop, line=staple.name, title=row['name'], row=row_number,
                                 url=url, listed_size=listed_size, raw_price=row[price], raw_size=raw_size, price=rub, size=size, rate=rub / size, basis=basis, estimated=basis.startswith('*'), unit=staple.unit))
            audit['Включено товаров'] += 1
    return products, audit, catalog, evidence


SIZE_STEPS = (.1, .2, .5, .75, 1.0)  # kg or L


def size_step(size):
    return next((step for step in SIZE_STEPS if size <= step or math.isclose(size, step)), SIZE_STEPS[-1])


def comparable_packs(staple, offers):
    """Normalize every eligible pack to one comparison quantity."""
    if staple.unit == 'egg':
        return None, offers
    if staple.group in NON_FOOD_BASKETS or staple in (*RECIPE_ITEMS, *SPECIAL_ITEMS, *EXTRA_ITEMS, *CANNED_ITEMS, READY_TEA, *TEA_BAGS):
        return staple.target_quantity, offers
    if staple.group in ('Овощи', 'Фрукты', 'Мясо'):
        return 1.0, offers
    return size_step(staple.target_quantity), offers


def analyze(folder, *, include_unknown_stock=False):
    files = FILES | {shop: filename for shop, (filename, _) in ADDITIONAL_CATALOGS.items()
                     if (folder / filename).is_file()}
    products, audits, catalogs, audit_details = [], {}, {}, {}
    for shop in files:
        rows, audits[shop], catalogs[shop], audit_details[shop] = read_shop(folder, shop, include_unknown_stock=include_unknown_stock)
        products.extend(rows)
    active = [shop for shop in files if audits[shop]['Строк в каталоге']]
    lines, matched = [], []
    for staple in (*COMPARISON_ITEMS, *SPECIAL_ITEMS, READY_TEA, *TEA_BAGS):
        offers = [p for p in products if p['line'] == staple.name]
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
    pairs = [dict(shops=[a, b], points=catalog_overlap(catalogs[a], catalogs[b]))
             for a, b in combinations(active, 2)]
    search_index = {shop: [[p['title'], unit, p['size'], p['listed'], p['price'], p['url'], p['row'], p.get('estimated', False), p.get('basis', '')]
                           for (_, unit, _), group in catalog.items() for p in group]
                    for shop, catalog in catalogs.items()}
    return dict(search_index=search_index, audit_details=audit_details, baskets=BASKETS, lines=lines,
                products=matched, audits=audits, active=active, files=files, pairs=pairs,
                additional_shops=list(ADDITIONAL_CATALOGS),
                unknown_stock=[shop for shop in active if shop in ADDITIONAL_CATALOGS or
                               audits[shop]['Наличие не указано']])


HTML = '''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Greedy Toad — сравнение цен на продукты</title><style>
:root{--ink:#172e29;--green:#146453;--rose:#a33e49;--muted:#53665f;--line:#cfd9d0}*{box-sizing:border-box}body{margin:0;background:#f6f7f1;color:var(--ink);font:16px/1.5 system-ui,sans-serif}main{max-width:1180px;margin:auto;padding:35px clamp(15px,4vw,54px) 65px}header{display:flex;justify-content:space-between;border-bottom:1px solid var(--ink);padding-bottom:12px;gap:15px}a{color:inherit}nav a{margin-left:15px}.hero{background:#183e35;color:white;border-radius:16px;padding:clamp(14px,2vw,24px) clamp(20px,4vw,46px);margin-top:24px}th{font-size:.77rem;letter-spacing:.07em;text-transform:uppercase}h1,h2{font-family:Georgia,serif;font-weight:500;line-height:1.12}h1{font-size:clamp(2rem,5vw,4rem);margin:.22em 0}h2{font-size:2rem;margin:0 0 8px}p{margin:6px 0 16px}.totals{display:flex;gap:clamp(20px,5vw,85px);border-top:1px solid #76968a;margin-top:24px;padding-top:18px;flex-wrap:wrap}.totals b{font-size:1.55rem;display:block}.toolbar{margin:18px 0;display:flex;gap:12px;align-items:center;flex-wrap:wrap}select{font:inherit;padding:7px 12px;border:1px solid #96aba1;border-radius:6px;background:white;color:var(--ink)}section,details.method{margin-top:36px}.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{text-align:right;border-bottom:1px solid var(--line);padding:10px 8px}th{color:var(--muted)}td:first-child,th:first-child{text-align:left}td:first-child{font-weight:550}td{white-space:nowrap}small{display:block;color:var(--muted);font-size:.8rem}summary{cursor:pointer;font-weight:650}summary:focus-visible,select:focus-visible{outline:3px solid #f49b41}.c{color:var(--green)}.m{color:var(--rose)}.method{background:#e8eee6;padding:18px;border-radius:8px}.method p{max-width:82ch}.ledger td:first-child{white-space:normal;min-width:210px}.ledger td{font-size:.89rem}footer{margin-top:34px;color:var(--muted);font-size:.85rem}@media(max-width:600px){header{display:block}nav a{margin:0 14px 0 0}th,td{padding:9px 5px}}
.price-source summary{display:inline-block;color:var(--green);text-decoration:underline dotted;text-underline-offset:4px;padding:3px}
.price-source[open] .source-list{width:clamp(170px,22vw,260px);margin:6px 0 6px auto;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:white;text-align:left;white-space:normal;overflow-wrap:anywhere}
.source-list article{margin-top:12px}.source-list article+article{border-top:1px solid var(--line);margin-top:16px;padding-top:16px}.source-list .price-role{color:var(--green);font-weight:650}
.panel{background:#fffefa;border:1px solid var(--line);border-radius:16px;padding:clamp(16px,3vw,32px)}
.scenario-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));gap:26px;margin-top:24px}
.scenario h3,.scenario h4{margin:0 0 12px;font-size:1.04rem;font-weight:700}.scenario h4{border-top:2px solid var(--ink);padding-top:12px}
.bar-label{display:flex;justify-content:space-between;font-size:.9rem}.rail{background:#e8ebe4;border-radius:4px;margin:4px 0 12px;height:13px;overflow:hidden}
.fill{display:block;height:100%;background:var(--green)}[data-shop="Chizhik"]{--shop-color:var(--green)}[data-shop="Magnit"]{--shop-color:var(--rose)}[data-shop="5_Ka"]{--shop-color:#4764a3}
.hero [data-shop="Chizhik"]{--shop-color:#98e9ca}.hero [data-shop="Magnit"]{--shop-color:#ffb6bc}.hero [data-shop="5_Ka"]{--shop-color:#b9ceff}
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
.shop-filters{margin:18px 0 0;padding:8px 12px 12px;border:1px solid var(--line);border-radius:8px;min-width:0}
.shop-filters legend{padding:0 6px;font-weight:700}.shop-options,.shop-group{display:flex;flex-wrap:wrap;gap:6px 16px}.shop-options{--shop-divider-space:clamp(20px,4vw,36px);column-gap:var(--shop-divider-space)}.shop-group+.shop-group{border-inline-start:1px solid #96aba1;padding-inline-start:var(--shop-divider-space)}.shop-options label{display:flex;align-items:center;gap:5px;min-height:32px;cursor:pointer}.shop-options input{accent-color:var(--green)}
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
</style><main id="page-top" tabindex="-1"><header><div class="brand"><img src="__LOGO__" alt="" width="144" height="144"><h1>Greedy Toad</h1></div><nav><a href="#prices">Цены</a><a href="#products">Товары</a><a href="#overlap">Совпадения</a><a href="#method">Методика</a><a href="#alcohol">Про бухло</a></nav></header>
<div class="hero"><h2 id="headline"><span id="headline-text"></span></h2><p id="verdict"></p><div class="totals" id="totals"></div><div id="availability"></div></div>
<fieldset class="shop-filters"><legend>Магазины</legend><div class="shop-options" id="shop-filters"></div></fieldset>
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
<div class="toolbar"><label for="cloud-pair">Сравнить магазины</label><select id="cloud-pair"></select></div><p id="cloud-summary"></p><div class="cloud-grid"><div><svg id="cloud" viewBox="0 0 510 480" role="group" aria-labelledby="cloud-title"></svg>
<small id="cloud-guide"></small></div>
<div class="cloud-detail"><label for="cloud-select">Выбрать товар</label><select id="cloud-select"></select><div id="cloud-evidence"></div></div></div>
<details><summary>Как мы находим одинаковые товары</summary><p>Сопоставляем товары с ценами из двух выбранных каталогов. Учитываем наличие, когда оно указано в каталоге. Учитываем продукты и хозяйственные товары. Каждая карточка учитывается один раз. Для поиска совпадений убираем из названий фасовку и обозначения упаковки, приводим слова к одному регистру и сравниваем их без учёта порядка. Также используем вручную проверенные пары названий. Оригинальные названия видны при выборе точки.</p><p>Объединяем совпавшие названия с разными фасовками и пересчитываем цены на одну меру веса, объёма или количества. Сравниваем цены за 100, 200, 500, 750 или 1 000 г либо мл. Штучные товары сравниваем поштучно. Более крупные упаковки пересчитываем на 1 кг или 1 л, если других в верхнем диапазоне нет. Предложения с неизвестной или противоречивой фасовкой пропускаем. Когда предложений несколько, применяем выбранный способ расчёта. Равенство определяем с точностью до копейки.</p></details></section>

<details id="method"  class="method"><summary>Методика и состав каталогов</summary>
<p>Количество и наименования продуктов в Default корзине выбраны для примера. Данных о сравнении качества товаров, частоте покупок и объёмах продаж в каталогах нет. Внутри магазина каждый доступный товар учитывается один раз по его идентификатору. Для каждой позиции берём минимальную, среднюю, медианную или максимальную цену за единицу.</p>
<p>Для каждой позиции умножаем цену за единицу на количество и складываем результаты. Итог рассчитываем для полного выбранного набора. Магазины с недостающими ингредиентами отмечаем как неполные корзины и перечисляем пропуски в сводке. Покупка целых упаковок может обойтись в другую сумму. В карточках экономии делим разницу на стоимость той корзины, с которой сравниваем: ближайшей по цене или самой дорогой. Округляем только при выводе.</p>
<p>По названиям и категориям отбираем сопоставимые продукты, например молоко и сливочное масло любой жирности, а также яйца С1. Для подсолнечного масла исключаем смеси, ароматизированные варианты и явно указанное нерафинированное масло. Целую курицу, филе, грудку, голень, бедро и крылья сравниваем отдельно. Фарш разделяем по виду мяса. Цены на мясо пересчитываем на 1 кг. Свежие овощи сравниваем по всем подходящим фасовкам в пересчёте на килограмм. Готовые и консервированные овощи исключаем. Помидоры черри сравниваем отдельно. Коктейльные томаты без пометки «черри» входят в категорию «Помидоры».</p>
<p>Для фасованных продуктов задаём общую меру из ряда 100, 200, 500, 750 и 1 000 г или мл. Все подходящие упаковки участвуют в сравнении: цену упаковки делим на её вес или объём и умножаем на указанное количество. Минимальную, среднюю, медианную и максимальную цену считаем по этим нормированным ценам. Яйца считаем поштучно. Чай с обозначением «пак» сравниваем по количеству пакетиков, отдельно от сухого чая по весу и готового чая по объёму.</p>
<p>В корзинах для дома, ухода и питомцев сравниваем товары разных марок одного вида. Для каждой позиции приводим цену к общему объёму, весу, числу штук или рулонов.</p>
<p>Граммы пересчитываем в килограммы, миллилитры — в литры. Для наборов учитываем суммарный размер упаковки из названия. Количество яиц берём из названия или поля фасовки. Для яиц С0, С1 и С2 с указанной только массой допускаем оценку количества по типичной фасовке, отмеченную звёздочкой. Для весовых товаров используем меру, за которую указана цена. Противоречивые данные исключаем. Для обычных молока, кефира, сметаны и сливок с указанной жирностью до 40% допускаем оценочный пересчёт массы и объёма по формуле плотности.</p>
<div class="scroll"><table><thead><tr><th>Строки каталогов</th></tr></thead><tbody id="audit"></tbody></table></div></details>
<details id="alcohol" class="method"><summary>Про бухло</summary>
<p>Алкогольные напитки из каталогов участвуют в поиске и сравнении одинаковых товаров. Отметьте нужные магазины и выберите пару в разделе «Где одинаковые товары дешевле?».</p></details>
<dialog id="age-dialog" aria-labelledby="age-title"><h3 id="age-title">Вам уже исполнилось 18 лет?</h3><p>Скан паспорта соседа или подтверждение через мессенджер Макс не требуется.<br>Верим на слово.</p>
<button id="age-yes">Да</button> <button id="age-no" autofocus>Нет</button></dialog><footer>Сравнение цен на продукты · ₽</footer></main>
<button id="back-to-top" type="button" aria-label="Наверх" title="Наверх" hidden>↑</button>
<div id="listing-popup" class="source-list" hidden></div>
<script type="application/json" id="data">__DATA__</script><script>
const data=JSON.parse(document.querySelector('#data').textContent);
const availableShops=data.active;
let shops=[...availableShops];
const el=id=>document.getElementById(id), fmt=n=>n.toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2});
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const shopName=s=>({Chizhik:'Чижик',Magnit:'Магнит','5_Ka':'Пятёрочка',Bristol:'Бристоль',Hochu:'Хочу и Буду',Portmarket:'Порт Маркет',Rusalka:'Русалка'}[s]||s);
const unitName=u=>({kg:'кг',L:'л',egg:'шт.',piece:'шт.',bag:'пак.',roll:'рул.'}[u]||u);
const estimateMark='<sup class="estimate-mark" aria-label="Оценочное значение">*</sup>';
const roundedPrice=n=>Number(n.toLocaleString('en-US',{useGrouping:false,maximumFractionDigits:2}));
function amountLabel(quantity,unit){
 if(quantity===null) return '—';
 if(unit==='egg') return quantity+' шт.';
 if(quantity<1) return Math.round(quantity*1000)+(unit==='L'?' мл':' г');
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
 if(!detail?.matches('details[data-line]')) return;
 const list=detail.querySelector('.source-list');
 if(list.childElementCount) return;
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
function cloudMeasure(point){
 return packLabel(point.step,point.unit);
}
function catalogChart(metric){
 const select=el('cloud-select'), svg=el('cloud');
 const pairIndex=el('cloud-pair').value;
 if(pairIndex===''){
   el('cloud-summary').textContent='Отметьте хотя бы два магазина для сравнения.';
   el('cloud-guide').textContent='';
   select.replaceChildren();svg.replaceChildren();el('cloud-evidence').replaceChildren();
   select.disabled=true;return;
 }
 const pair=data.pairs[Number(pairIndex)];
 const names=pair.shops;
 const colors=names.map(shop=>getComputedStyle(el('shop-'+shop).parentElement).getPropertyValue('--shop-color').trim());
 el('cloud-guide').textContent=`Выше диагонали дешевле в магазине «${shopName(names[0])}», ниже — в магазине «${shopName(names[1])}». Одна точка — один товар с ценами за одинаковый вес, объём или число штук. На обеих осях одинаковая логарифмическая шкала цен в рублях.`;
 const points=pair.points.map(p=>({...p,prices:p.offers.map(g=>cloudCost(g,metric))}));
 const prior=Number(select.value)||0;
 if(!points.length){
   el('cloud-summary').textContent='В выбранных каталогах нет совпадений по названию и совместимой единице измерения.';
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
 el('cloud-summary').innerHTML=`Совпадений по названию товара (после пересчёта цены): <b>${points.length}</b>. Дешевле в магазине ${shopLabel(names[0])} — <b>${counts[0]}</b>, в магазине ${shopLabel(names[1])} — <b>${counts[1]}</b>. Одинаковая цена — <b>${counts[2]}</b>.`;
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
   el('cloud-evidence').innerHTML=p.offers.map((group,i)=>`<article>${p.side===i||p.side===2?'<strong class="best-mark" aria-label="Лучшая цена">✓</strong>':''}${shopLabel(names[i])} <b>₽${fmt(p.prices[i])}${group.some(o=>o.estimated)?estimateMark:''} / ${cloudMeasure(p)}</b>${group.map(o=>`<small><span lang="ru">${esc(o.title)}${o.estimated?estimateMark:''}</span><br>₽${fmt(o.price)} ÷ ${packLabel(o.size,p.unit)} × ${cloudMeasure(p)} = <b>₽${fmt(o.cost)}</b> · ${productLink(o,names[i])}</small>`).join('')}</article>`).join('');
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
function auditCell(reason,shop){
 const count=data.audits[shop][reason]||0, rows=data.audit_details[shop][reason];
 if(!count || !rows?.length) return count;
 const items=rows.map(p=>`<article><strong>${esc(p.title)}${p.estimated?estimateMark:''}</strong><small>Фасовка · ${esc(p.listed_size||'не указана')}</small><small>Цена в каталоге · ${esc(p.raw_price||'не указана')} ₽</small>${productLink(p,shop)}</article>`).join('');
 return `<details class="price-source"><summary>${count}</summary><div class="source-list">${items}</div></details>`;
}
function audit(){
 const reasons=new Set(shops.flatMap(s=>Object.keys(data.audits[s])));
 const ordered=sortedRows('audit',[...reasons],[k=>k,...shops.map(s=>k=>data.audits[s][k]||0)]);
 el('audit').innerHTML=ordered.map(k=>'<tr><td>'+esc(k)+'</td>'+shops.map(s=>'<td>'+auditCell(k,s)+'</td>').join('')+'</tr>').join('');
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
 document.addEventListener('click',event=>{if(!popup.contains(event.target)){
   close();
   for(const detail of document.querySelectorAll('details.price-source[open]')){
     if(!detail.contains(event.target)) detail.open=false;
   }
 }});
 document.addEventListener('keydown',event=>{if(event.key==='Escape') close();});
 window.addEventListener('resize',close);
 document.addEventListener('scroll',event=>{if(!popup.contains(event.target)) close();},true);
}
el('cloud-pair').onchange=()=>{
 el('cloud-select').selectedIndex=0;
 catalogChart(el('metric').value);
};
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
 el('audit').closest('table').tHead.rows[0].innerHTML='<th>Строки каталогов</th>'+shopHeaders;
 sortState.delete('lines');sortState.delete('audit');
 enableSorting('lines',render);
 el('lines').closest('table').tHead.rows[0].cells[0].append(selectionControls);
 enableSorting('audit',audit);
 audit();
 selectBasket();
 if(el('smart-plan') && !el('smart-plan').hidden && typeof renderSmartPreview==='function')renderSmartPreview();
}
const originalShops=availableShops.filter(shop=>!data.additional_shops.includes(shop));
const additionalShops=availableShops.filter(shop=>data.additional_shops.includes(shop));
function shopFilterGroup(group,checked){
 if(!group.length) return '';
 const options=group.map(shop=>`<label data-shop="${esc(shop)}"><input type="checkbox" id="shop-${esc(shop)}"${checked?' checked':''}>${esc(shopName(shop))}</label>`).join('');
 return `<div class="shop-group">${options}</div>`;
}
el('shop-filters').innerHTML=shopFilterGroup(originalShops,true)+shopFilterGroup(additionalShops,false);
el('shop-filters').onchange=updateShopSelection;
enableSorting('evidence',evidence);
el('line').onchange=evidence;el('metric').onchange=()=>{render();evidence();};
document.querySelector('a[href="#method"]').onclick=()=>el('method').open=true;
const alcohol=el('alcohol'), ageDialog=el('age-dialog');
function askAge(){if(!ageDialog.open) ageDialog.showModal();}
alcohol.querySelector('summary').onclick=event=>{if(!alcohol.open){event.preventDefault();askAge();}};
document.querySelector('a[href="#alcohol"]').onclick=()=>{if(!alcohol.open)askAge();};
el('age-yes').onclick=()=>{ageDialog.close();alcohol.open=true;};
el('age-no').onclick=()=>ageDialog.close();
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
updateShopSelection();
updateBackToTop();
__SMART_SCRIPT__
</script></html>'''


def render_page(data, *, smart_panel='', smart_script=''):
    project_dir = Path(__file__).resolve().parent
    payload = json.dumps(data, separators=(',', ':'), ensure_ascii=False, allow_nan=False).replace('<', r'\u003c')
    logo = base64.b64encode((project_dir / 'assets' / 'logo.png').read_bytes()).decode('ascii')
    editor = (project_dir / 'assets' / 'basket-editor.js').read_text(encoding='utf-8')
    return (HTML.replace('__BASKET_EDITOR__', editor).replace('__LOGO__', 'data:image/png;base64,' + logo)
            .replace('__SMART_PANEL__', smart_panel).replace('__SMART_SCRIPT__', smart_script)
            .replace('__DATA__', payload))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    project_dir = Path(__file__).resolve().parent
    parser.add_argument('--folder', type=Path, help='CSV input directory (default: product_lists beside the script)')
    parser.add_argument('--output', type=Path, help='HTML output path (default: beside the script, or in an explicit --folder)')
    args = parser.parse_args()
    data = analyze(args.folder or project_dir / 'product_lists')
    output = args.output or (args.folder or project_dir) / 'grocery_dashboard.html'
    output.write_text(render_page(data), encoding='utf-8')
    shared = [line for line in data['lines'] if line['name'] in BASKETS['Default'] and len(data['active']) >= 2 and all(s in line['stats'] for s in data['active'])]
    print(f'{output} | {len(shared)} shared staples')
    for key in ('low', 'average', 'median', 'high'):
        print(key, {s: round(sum(l['qty'] * l['stats'][s][key] for l in shared), 2) for s in data['active']})


if __name__ == '__main__':
    main()
