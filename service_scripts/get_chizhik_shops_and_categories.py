import asyncio
import json
from patchright.async_api import async_playwright

def translit(text):
    trans = {
        'а':'a','б':'b','в':'v','г':'g','д':'d','е':'e','ё':'yo','ж':'zh','з':'z','и':'i','й':'y',
        'к':'k','л':'l','м':'m','н':'n','о':'o','п':'p','р':'r','с':'s','т':'t','у':'u','ф':'f',
        'х':'kh','ц':'ts','ч':'ch','ш':'sh','щ':'shch','ъ':'','ы':'y','ь':'','э':'e','ю':'yu','я':'ya',
        ' ':'-', ',':'', '.':'', '&':'i', '(':'', ')':'', '/':''
    }
    return "".join(trans.get(c.lower(), c) for c in text).replace('--', '-').strip('-')

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=False)
        page = await browser.new_page()
        
        categories_data = []

        async def handle_response(response):
            nonlocal categories_data
            # Ловим любые JSON ответы от API Чижика
            if "app.chizhik.club" in response.url and response.status == 200:
                try:
                    data = await response.json()
                    
                    # Рекурсивно ищем списки, где есть 'id' и 'name'
                    def find_cats(item):
                        if isinstance(item, dict):
                            if "id" in item and "name" in item and isinstance(item["name"], str):
                                categories_data.append(item)
                            for v in item.values():
                                find_cats(v)
                        elif isinstance(item, list):
                            for v in item:
                                find_cats(v)
                    
                    find_cats(data)
                except:
                    pass

        page.on("response", handle_response)
        
        print("Загружаем главную страницу (чтобы прогрузить меню)...")
        # Открываем главную, так как она почти всегда подгружает дерево меню
        await page.goto("https://chizhik.club/", wait_until="networkidle")
        await page.wait_for_timeout(3000)
        
        # На всякий случай кликаем по кнопке "Каталог", чтобы триггернуть загрузку меню
        try:
            await page.locator("text=Каталог").first.click(timeout=3000)
            await page.wait_for_timeout(2000)
        except:
            pass

        if categories_data:
            # Убираем дубликаты по ID
            seen = set()
            unique_cats = []
            for cat in categories_data:
                if cat["id"] not in seen and len(cat["name"]) > 2:
                    seen.add(cat["id"])
                    unique_cats.append(cat)

            print("\n✅ Успех! Скопируйте этот словарь в ваш скрипт:\n")
            print("CATEGORIES = {")
            for cat in unique_cats:
                name = cat["name"]
                cid = cat["id"]
                # Если вдруг API уже отдает готовый slug
                slug = cat.get("slug") or translit(name)
                url = f"https://chizhik.club/catalog/{slug}--{cid}/"
                print(f'    "{name}": "{url}",')
            print("}")
        else:
            print("❌ Не удалось найти категории в ответах API.")
            print("Попробуйте открыть сайт в браузере, нажать 'Каталог' и запустить скрипт снова.")
            
        await browser.close()

if __name__ == "__main__":
    asyncio.run(main())