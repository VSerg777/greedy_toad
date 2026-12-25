import asyncio
import json
import os
from pathlib import Path
from patchright.async_api import async_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]


async def main():
    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=PROJECT_ROOT / "service_scripts" / "profiles" / "chrome_profile_5ka",
            channel="chrome",
            headless=False,
            viewport={"width": 1440, "height": 900},
        )
        page = context.pages[0] if context.pages else await context.new_page()
        
        print("🌐 Открываем 5ka.ru...")
        await page.goto("https://5ka.ru/", wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)

        print("\n" + "="*60)
        print("👉 ВАШЕ ДЕЙСТВИЕ:")
        print("1. В открывшемся окне браузера введите адрес (например, 'Ибрагимова 55').")
        print("2. Выберите его из выпадающего списка.")
        print("3. Дождитесь, пока карта переместится на нужную точку.")
        print("="*60)
        
        # Ждем, пока вы не нажмете Enter в терминале
        input("\n⏳ Нажмите ENTER здесь, когда введете адрес и карта загрузится... ")

        print("\n🖱️ Адрес введен. Теперь скрипт ищет кнопку и кликает по ней...")
        await page.wait_for_timeout(2000) # Даем сайту 2 секунды, чтобы отрисовать кнопку

        # Выполняем JS, который находит кнопку и насильно кликает по ней
        result = await page.evaluate("""
            () => {
                // Ищем все элементы с текстом "Доставить"
                const elements = Array.from(document.querySelectorAll('button, div, span, a'));
                // Отфильтровываем именно "Доставить сюда"
                const target = elements.find(el => el.textContent && el.textContent.trim() === 'Доставить сюда');
                
                if (!target) return "not_found";

                // Насильно делаем кнопку видимой и кликабельной
                target.style.position = 'fixed';
                target.style.bottom = '50px';
                target.style.left = '50px';
                target.style.zIndex = '999999';
                target.style.display = 'block';
                target.style.visibility = 'visible';
                target.style.opacity = '1';
                target.style.transform = 'scale(1)';
                target.style.backgroundColor = '#e52322'; 
                target.style.color = 'white';
                target.style.padding = '15px 30px';
                target.style.borderRadius = '10px';
                target.style.cursor = 'pointer';

                // Пытаемся кликнуть
                try {
                    target.click();
                    return "clicked";
                } catch (e) {
                    // Если не выходит, эмулируем событие мыши
                    const event = new MouseEvent('click', { view: window, bubbles: true, cancelable: true });
                    target.dispatchEvent(event);
                    return "dispatched";
                }
            }
        """)
        
        print(f"Результат клика: {result}")

        if result in ["clicked", "dispatched"]:
            print("✅ Кнопка была нажата программно! Ждем 5 секунд...")
            await page.wait_for_timeout(5000)
        else:
            print("⚠️ Кнопка не найдена в коде страницы. Возможно, нужно кликнуть по карте, чтобы она появилась.")
            input("👉 Пожалуйста, нажмите 'Доставить сюда' вручную (если получится) и нажмите ENTER... ")

        print("\n💾 Сохраняем cookie в 5ka_state.json...")
        await context.storage_state(path=PROJECT_ROOT / "service_scripts" / "5ka_state.json")
        print("✅ Готово! Теперь запускайте основной парсер (parsers/5ka_shop_scraper.py).")
        
        await context.close()

if __name__ == "__main__":
    asyncio.run(main())