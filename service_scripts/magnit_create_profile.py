"""Select a Magnit shop and save the session (cookies + shopCode/shopType) for the scraper."""
import json
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from selenium import webdriver

STATE_PATH = Path(__file__).resolve().parent / "magnit_state.json"

SHOP_CODE_RE = re.compile(r"^[0-9]+$")
SHOP_TYPE_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _normalize(value: str) -> str:
    """Decode URL-encoding and strip quotes that Magnit sometimes wraps around values."""
    return unquote(value or "").strip().strip('"')


def detect_shop(driver):
    """Return (shopCode, shopType) from current URL or cookies, or (None, None)."""
    query = parse_qs(urlsplit(driver.current_url).query)
    code = _normalize(query.get("shopCode", [""])[0])
    shop_type = _normalize(query.get("shopType", [""])[0])

    if not (SHOP_CODE_RE.match(code) and SHOP_TYPE_RE.match(shop_type)):
        code = _normalize((driver.get_cookie("shopCode") or {}).get("value", ""))
        shop_type = _normalize((driver.get_cookie("shopType") or {}).get("value", ""))

    if SHOP_CODE_RE.match(code) and SHOP_TYPE_RE.match(shop_type):
        return code, shop_type
    return None, None


def main():
    options = webdriver.ChromeOptions()
    options.add_argument("--window-size=1440,1000")
    with webdriver.Chrome(options=options) as driver:
        driver.set_page_load_timeout(50)
        driver.get("https://magnit.ru/categories")
        print("🌐 Открываем magnit.ru ...")
        print("=" * 60)
        print("👉 ВАШЕ ДЕЙСТВИЕ:")
        print("1. Выберите магазин / адрес доставки на сайте.")
        print("2. Убедитесь, что в адресной строке появились shopCode и shopType")
        print("   (например: https://magnit.ru/categories?shopCode=167443&shopType=express).")
        print("3. Нажмите ENTER здесь, когда магазин выбран.")
        print("=" * 60)
        input("\n⏳ Нажмите ENTER после выбора магазина... ")

        code, shop_type = detect_shop(driver)
        if not (code and shop_type):
            print("⚠️ Не удалось определить shopCode / shopType.")
            print(f"   URL: {driver.current_url}")
            print("   cookies:", [(c["name"], c["value"]) for c in driver.get_cookies()])
            raise SystemExit(1)

        print(f"✅ Магазин выбран: shopCode={code}, shopType={shop_type}")

        mg = _normalize((driver.get_cookie("mg_search_pickups") or {}).get("value", ""))
        if mg:
            print(f"   mg_search_pickups (raw): {mg[:200]}{'…' if len(mg) > 200 else ''}")

        state = {
            "shopCode": code,
            "shopType": shop_type,
            "savedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
            "cookies": driver.get_cookies(),
        }
        STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"💾 Сессия сохранена в {STATE_PATH}")
        print("✅ Теперь можно запускать основной парсер (magnit_shop_sraper.py).")


if __name__ == "__main__":
    main()