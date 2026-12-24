"""
Select a Perekrestok shop (e.g. Kazan) and save the browser session
(cookies + localStorage) for the scraper.
"""
import asyncio
import json
import os
from pathlib import Path

from patchright.async_api import async_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]  # greedy_toads/
STATE_JSON = PROJECT_ROOT / "service_scripts" / "perekrestok_state.json"

SHOPS_URL = "https://www.perekrestok.ru/shops/kazan"


async def main():
    STATE_JSON.parent.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir="./chrome_profile_perekrestok",
            channel="chrome",
            headless=False,
            viewport={"width": 1440, "height": 900},
        )
        page = context.pages[0] if context.pages else await context.new_page()

        print("🌐 Открываем perekrestok.ru/shops/kazan ...")
        await page.goto(SHOPS_URL, wait_until="domcontentloaded")
        await page.wait_for_timeout(4000)

        print("\n" + "=" * 60)
        print("👉 ВАШЕ ДЕЙСТВИЕ:")
        print("1. На странице магазинов Казани найдите нужный магазин.")
        print("2. Нажмите кнопку «Выбрать» (или аналогичную) рядом с ним.")
        print("3. Дождитесь, пока магазин применится (может появиться подтверждение).")
        print("4. Вернитесь в терминал и нажмите ENTER.")
        print("=" * 60)

        input("\n⏳ Нажмите ENTER, когда магазин выбран... ")
        await page.wait_for_timeout(2000)

        # Try to detect the selected shop from cookies / localStorage for logging.
        try:
            cookies = await context.cookies()
            shop_cookies = [
                (c["name"], c["value"])
                for c in cookies
                if any(k in c["name"].lower() for k in ("shop", "store", "city", "point"))
            ]
            if shop_cookies:
                print("\n🔍 Найденные cookie, связанные с магазином:")
                for name, value in shop_cookies[:10]:
                    print(f"   • {name} = {value[:80]}")
        except Exception:
            pass

        await context.storage_state(path=str(STATE_JSON))
        print(f"\n💾 Сессия сохранена в {STATE_JSON}")
        print("✅ Теперь можно запускать основной парсер: perekrestok_shop_scraper.py")

        await context.close()


if __name__ == "__main__":
    asyncio.run(main())