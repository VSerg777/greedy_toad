"""Shared output, deduplication and logging for store scrapers."""

import csv
import json
import logging
import shutil
import sys
import time
import traceback
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile


LOGGER = logging.getLogger("parser")
LOGGER.setLevel(logging.INFO)
LOGGER.propagate = False


def log(message, level=logging.INFO):
    for line in str(message).splitlines():
        if line.strip():
            LOGGER.log(level, line)


@contextmanager
def run_output(shop, directory, combined_csv, fields):
    """Start a fresh shop-specific output directory and stream one log to both destinations."""
    if combined_csv.resolve().is_relative_to(directory.resolve()):
        raise ValueError("Папка сбора не должна содержать рабочий CSV")
    directory.mkdir(parents=True, exist_ok=True)
    for path in directory.iterdir():
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()

    formatter = logging.Formatter(
        f"%(asctime)s | {shop} | %(levelname)s | %(message)s", "%Y-%m-%d %H:%M:%S"
    )
    handlers = [logging.StreamHandler(sys.stdout),
                logging.FileHandler(directory / "_run.log", mode="w", encoding="utf-8")]
    for handler in handlers:
        handler.setFormatter(formatter)
        LOGGER.addHandler(handler)
    started = time.monotonic()
    log("START")
    log(f"Папка результатов: {directory}")
    log(f"Итоговый CSV: {combined_csv}")
    try:
        yield
        # The store-specific copy is the candidate. Only a normally completed
        # run may publish it at the path watched by the dashboard.
        publish_catalog(directory / combined_csv.name, combined_csv, fields)
        log(f"Итоговый CSV сохранён: {combined_csv}")
    except BaseException:
        log(traceback.format_exc(), logging.ERROR)
        log(f"STOPPED | {time.monotonic() - started:.1f} с", logging.ERROR)
        raise
    else:
        log(f"FINISHED | {time.monotonic() - started:.1f} с")
    finally:
        for handler in handlers:
            LOGGER.removeHandler(handler)
            handler.close()


@contextmanager
def atomic_file(path, encoding, newline=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False, mode="w",
                            encoding=encoding, newline=newline) as stream:
        temporary = Path(stream.name)
        try:
            yield stream
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def write_csv(path, fields, rows):
    with atomic_file(path, "utf-8-sig", "") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, data):
    with atomic_file(path, "utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)


def log_summary(categories_count, raw_count, unique_count, combined_csv):
    log(f"Категорий обработано: {categories_count}")
    log(f"Всего строк по категориям: {raw_count}")
    log(f"Уникальных товаров: {unique_count}")
    log(f"Дубликатов удалено: {raw_count - unique_count}")
    log(f"Подготовлен к проверке: {combined_csv.name}")


def product_key(row, id_field, weight_field, price_field):
    product_id = row.get(id_field)
    name = " ".join(str(row.get("name") or "").casefold().split())
    if product_id is not None and product_id != "":
        return str(product_id), name
    return name, row.get(weight_field), row.get(price_field)


def numeric_price(value):
    try:
        price = Decimal("".join(str(value).split()).replace(",", "."))
    except InvalidOperation:
        return Decimal("Infinity")
    return price if price.is_finite() and price > 0 else Decimal("Infinity")


def catalog_counts(path, fields):
    """Check the on-disk export, counting offers that can participate in comparisons."""
    price, stock = ("price_rub", "stock_status") if "price_rub" in fields else ("price", "in_stock")
    total = usable = 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        headers = reader.fieldnames or []
        if len(set(headers)) != len(headers) or set(headers) != set(fields):
            raise ValueError(f"{path.name}: неверные столбцы CSV. Ожидаются {list(fields)}")
        for row in reader:
            if None in row or None in row.values() or not row["name"].strip():
                raise ValueError(f"{path.name}: повреждена строка {reader.line_num}")
            total += 1
            if row[stock].strip().lower() in ("false", "out_of_stock"):
                continue
            if numeric_price(row[price]).is_finite():
                usable += 1
    return total, usable


def publish_catalog(candidate, destination, fields):
    """Keep the live CSV readable until the entire new catalog passes validation."""
    if not candidate.is_file():
        raise ValueError(f"Парсер не создал итоговый файл {candidate.name}")
    rows, offers = catalog_counts(candidate, fields)
    if not offers:
        raise ValueError(f"{candidate.name}: нет товаров с доступной ценой ({rows} строк)")
    if destination.exists():
        try:
            previous_rows, previous_offers = catalog_counts(destination, fields)
        except (csv.Error, ValueError):
            # A corrupt legacy file should not prevent a validated first replacement.
            log(f"{destination.name}: старый файл повреждён, сравнение объёма пропущено.", logging.WARNING)
            previous_rows = previous_offers = 0
        if rows < previous_rows * 0.75 or offers < previous_offers * 0.75:
            raise ValueError(
                f"{destination.name}: каталог сократился более чем на 25%. "
                f"Строк: {previous_rows} → {rows}, предложений с ценой: {previous_offers} → {offers}. "
                f"Предыдущий CSV сохранён. Проверьте {candidate}."
            )

    # The temporary file must be on the destination filesystem for atomic replacement.
    with candidate.open(encoding="utf-8", newline="") as stream:
        with atomic_file(destination, "utf-8", "") as output:
            shutil.copyfileobj(stream, output)


def prefer_observation(candidate, current, price_field, *, prefer_on_tie=False):
    candidate_price = numeric_price(candidate.get(price_field))
    current_price = numeric_price(current.get(price_field))
    return candidate_price < current_price or (
        candidate_price == current_price and prefer_on_tie
    )


def deduplicate_plu(categories, *, virtual_categories=(), prefer_latest=False):
    """Merge product observations after collection, retaining real category memberships."""
    products = {}
    memberships = {}
    chosen_categories = {}
    product_links = {}
    for category, rows in categories.items():
        for row in rows:
            key = product_key(row, "plu", "weight", "price")
            if key not in products:
                products[key] = row.copy()
                chosen_categories[key] = category
                memberships[key] = {}
            elif prefer_observation(
                row, products[key], "price",
                prefer_on_tie=(
                    chosen_categories[key] in virtual_categories and category not in virtual_categories
                    or prefer_latest and chosen_categories[key] == category
                ),
            ):
                products[key] = row.copy()
                chosen_categories[key] = category
            names = memberships[key].setdefault(category, {})
            names[category] = None
            if row.get("parent_category"):
                names[str(row["parent_category"])] = None
            for field in ("product_url", "url"):
                if row.get(field):
                    product_links.setdefault(key, {}).setdefault(field, row[field])

    for key, row in products.items():
        groups = memberships[key]
        real = [category for category in groups if category not in virtual_categories]
        names = dict.fromkeys(name for category in (real or groups) for name in groups[category])
        row["parent_category"] = " | ".join(names)
        for field, url in product_links.get(key, {}).items():
            if not row.get(field):
                row[field] = url
    return list(products.values())
