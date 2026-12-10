"""Объединить каталоги трёх магазинов, сохранив исходные поля и строки."""

import argparse
import csv
import os
import tempfile
from collections import Counter
from pathlib import Path


SOURCES = {
    'Chizhik': 'Chizhik_ALL_PRODUCTS.csv',
    'Magnit': 'Magnit_ALL_PRODUCTS.csv',
    '5Ka': '5ka_ALL_PRODUCTS.csv',
}


def merge_products(folder, output):
    fields = ['shop']
    rows = []
    counts = Counter()
    for shop, filename in SOURCES.items():
        source = folder / filename
        if source.resolve() == output.resolve():
            raise ValueError('Выходной файл должен отличаться от исходных каталогов.')
        with source.open(encoding='utf-8-sig', newline='') as stream:
            reader = csv.DictReader(stream)
            headers = reader.fieldnames or []
            if not headers or len(headers) != len(set(headers)) or 'shop' in headers:
                raise ValueError(f'{filename}: отсутствуют или повторяются заголовки либо уже есть поле shop.')
            if shop == 'Magnit' and 'category' not in headers:
                raise ValueError(f'{filename}: отсутствует поле category.')
            for field in headers:
                if field not in fields:
                    fields.append(field)
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError(f'{filename}, строка {reader.line_num}: число полей отличается от заголовка.')
                if shop == 'Magnit':
                    row['parent_category'] = row['category']
                rows.append({'shop': shop, **row})
                counts[shop] += 1
    if 'parent_category' not in fields:
        fields.append('parent_category')

    output.parent.mkdir(parents=True, exist_ok=True)
    # Replace the result only after the complete CSV has been written successfully.
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w', encoding='utf-8-sig', newline='', dir=output.parent,
            prefix=output.name + '.', suffix='.tmp', delete=False,
        ) as stream:
            temporary_path = Path(stream.name)
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary_path, output)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return counts, len(fields)


def main():
    default_folder = Path(__file__).resolve().parent / 'product_lists'
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', type=Path, default=default_folder, help='Папка исходных CSV')
    parser.add_argument('--output', type=Path, help='Путь объединённого CSV')
    args = parser.parse_args()
    output = args.output or args.folder / 'ALL_SHOPS_PRODUCTS.csv'
    try:
        counts, columns = merge_products(args.folder, output)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f'Ошибка объединения: {error}\n')
    print(f'{output} — {sum(counts.values())} строк, {columns} столбцов')
    for shop, count in counts.items():
        print(f'{shop}: {count}')


if __name__ == '__main__':
    main()
