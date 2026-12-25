import asyncio
import json
import os
from pathlib import Path
from patchright.async_api import async_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]


async def main():
    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=PROJECT_ROOT / "service_scripts" / "profiles" / "chrome_profile_chizhik",
            channel="chrome",
            headless=False,
            viewport={"width": 1440, "height": 900},
        )
        page = context.pages[0] if context.pages else await context.new_page()
        
        print("🌐 Открываем chizhik.club...")
        await page.goto("https://chizhik.club/", wait_until="domcontentloaded")
        
        print("\n" + "="*60)
        print("👉 ВАШЕ ДЕЙСТВИЕ:")
        print("1. Введите адрес (например, 'Ибрагимова 59') в поиск.")
        print("2. ОБЯЗАТЕЛЬНО кликните на желтую точку (пин) магазина на карте, чтобы слева появилась карточка ИМЕННО этого магазина.")
        print("3. НЕ пытайтесь нажать кнопку 'Выбрать магазин', просто нажмите ENTER здесь.")
        print("="*60)
        
        input("\n⏳ Нажмите ENTER здесь, когда выберете пин магазина... ")
        await page.wait_for_timeout(2000)

        print("\n🔧 Пытаемся применить магазин...")
        
        try:
            # Пытаемся кликнуть по кнопке, даже если она скрыта
            btn = page.locator('button:has-text("Выбрать магазин")').first
            await btn.click(force=True, timeout=3000)
            print("✅ Кнопка 'Выбрать магазин' была нажата (force=True)!")
            await page.wait_for_timeout(3000)
        except Exception as e:
            print(f"⚠️ Кнопка не нажалась ({e}). Делаем жесткую подмену в localStorage...")
            
            await page.evaluate("""
                () => {
                    const storeData = JSON.parse(localStorage.getItem('DeliveryPanelStore') || '{}');
                    if (storeData.filterData && storeData.filterData.sapCode) {
                        storeData.selectedAddress = { value: null, coordinates: [], sapCode: storeData.filterData.sapCode, shopAddress: storeData.filterData.shopAddress };
                        storeData.selectedStore = { coordinates: [], sapCode: storeData.filterData.sapCode, shopAddress: storeData.filterData.shopAddress };
                        localStorage.setItem('DeliveryPanelStore', JSON.stringify(storeData));
                    }
                }
            """)
            await page.reload(wait_until="domcontentloaded")
            await page.wait_for_timeout(3000)
            print("✅ localStorage принудительно обновлен.")

        # Проверяем, что сохранилось
        ls_data = await page.evaluate("() => localStorage.getItem('DeliveryPanelStore')")
        
        # Выводим только sapCode и адрес магазина для проверки
        try:
            store_json = json.loads(ls_data)
            selected = store_json.get("selectedStore", {})
            print(f"\n🔍 Выбранный магазин (sapCode): {selected.get('sapCode')}")
            print(f"🔍 Адрес магазина: {selected.get('shopAddress')}")
        except:
            print(f"\n🔍 Текущий DeliveryPanelStore (сырой): {ls_data[:200]}...")

        print("\n💾 Сохраняем сессию в chizhik_state.json...")
        await context.storage_state(path=PROJECT_ROOT / "service_scripts" / "chizhik_state.json")
        print("✅ Готово! Теперь можно запускать основной парсер.")
        
        await context.close()

if __name__ == "__main__":
    asyncio.run(main())