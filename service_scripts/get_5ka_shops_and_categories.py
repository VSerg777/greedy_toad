import asyncio
import json
import re
from pathlib import Path
from patchright.async_api import async_playwright


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def translit(text):
    trans = {'а':'a','б':'b','в':'v','г':'g','д':'d','е':'e','ё':'yo','ж':'zh','з':'z','и':'i','й':'y',
             'к':'k','л':'l','м':'m','н':'n','о':'o','п':'p','р':'r','с':'s','т':'t','у':'u','ф':'f',
             'х':'kh','ц':'ts','ч':'ch','ш':'sh','щ':'shch','ъ':'','ы':'y','ь':'','э':'e','ю':'yu','я':'ya',
             ' ':'-', ',':'', '.':'', '&':'i', '(':'', ')':'', '/':''}
    return "".join(trans.get(c.lower(), c) for c in text).replace('--', '-').strip('-')

async def main():
    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=PROJECT_ROOT / "service_scripts" / "profiles" / "chrome_profile_5ka",
            channel="chrome",
            headless=False,
            viewport={"width": 1440, "height": 900}
        )
        page = context.pages[0] if context.pages else await context.new_page()

        store_id = None

        async def handle_response(response):
            nonlocal store_id
            if "5d.5ka.ru/api/catalog" in response.url and response.status == 200:
                if not store_id:
                    match = re.search(r"/stores/([^/]+)/categories", response.url)
                    if match:
                        store_id = match.group(1)
                        print(f"✅ Перехвачен store_id из сети: {store_id}")

        page.on("response", handle_response)

        print("Загружаем страницу категории (чтобы перехватить store_id)...")
        await page.goto("https://5ka.ru/catalog/khleb-i-vypechka--251C12888/", wait_until="domcontentloaded", timeout=60000)
        
        for _ in range(10):
            if store_id:
                break
            await page.wait_for_timeout(1000)

        if not store_id:
            print("❌ Не удалось перехватить store_id.")
            await context.close()
            return

        device_id = await page.evaluate("""
            () => {
                return localStorage.getItem('x-device-id') || 
                       localStorage.getItem('device-id') || 
                       localStorage.getItem('deviceId') || null;
            }
        """)
        if not device_id:
            cookies = await context.cookies()
            for c in cookies:
                if 'device' in c['name'].lower():
                    device_id = c['value']
                    break
        
        if not device_id:
            device_id = "web-1234567890"
            print("⚠️ x-device-id не найден, используем fallback.")
        else:
            print("Идентификатор устройства получен.")

        print("🚀 Запрашиваем дерево категорий через API...")
        
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            "X-Platform": "webapp",
            "X-Device-Id": device_id,
            "X-App-Version": "tc5-v250312-31214353",
            "Origin": "https://5ka.ru",
            "Referer": "https://5ka.ru/",
        }
        
        api_url = f"https://5d.5ka.ru/api/catalog/v2/stores/{store_id}/categories?mode=delivery"
        
        data = await page.evaluate("""
            async (params) => {
                try {
                    const response = await fetch(params.url, {
                        method: 'GET',
                        headers: params.headers,
                        credentials: 'include'
                    });
                    if (!response.ok) return { error: response.status, text: await response.text() };
                    return await response.json();
                } catch (e) {
                    return { error: e.message };
                }
            }
        """, {"url": api_url, "headers": headers})

        if isinstance(data, dict) and "error" in data:
            print(f"❌ Ошибка API: {data['error']}. Ответ: {data.get('text', '')[:200]}")
            await context.close()
            return

        # Рекурсивно собираем категории (смягченный фильтр)
        categories_data = []
        def find_cats(item):
            if isinstance(item, dict):
                # Ищем любые объекты с полями id и name
                if "id" in item and "name" in item and isinstance(item["name"], str) and len(item["name"]) > 1:
                    categories_data.append(item)
                for v in item.values():
                    find_cats(v)
            elif isinstance(item, list):
                for v in item:
                    find_cats(v)

        find_cats(data)

        if categories_data:
            seen = set()
            unique_cats = []
            for cat in categories_data:
                if cat["id"] not in seen:
                    seen.add(cat["id"])
                    unique_cats.append(cat)

            print(f"\n✅ Найдено категорий: {len(unique_cats)}")
            print("Скопируйте этот словарь в ваш скрипт:\n")
            print("CATEGORIES = {")
            for cat in unique_cats:
                name = cat["name"]
                slug = cat.get("slug") or translit(name)
                url = f"https://5ka.ru/catalog/{slug}--{cat['id']}/"
                print(f'    "{name}": "{url}",')
            print("}")
        else:
            print("\n❌ Категории не найдены в ответе API.")
            print("Вот первые 2000 символов ответа, чтобы понять структуру:")
            print(json.dumps(data, ensure_ascii=False, indent=2)[:2000])

        await context.close()

if __name__ == "__main__":
    asyncio.run(main())