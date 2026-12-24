"""
Select a Lenta shop (e.g. Kazan) and save the browser session
(cookies + localStorage + X-Store-Slug) for the scraper.

Lenta is protected by Qrator: the browser must complete the JS challenge
before any API call. This script opens lenta.com, waits for the challenge,
lets you pick the shop, then sniffs the X-Store-Slug header from a real
catalog request.
"""
import asyncio
import json
import os
from pathlib import Path

from patchright.async_api import async_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]  # greedy_toads/
STATE_JSON = PROJECT_ROOT / "service_scripts" / "lenta_state.json"

HOME_URL = "https://lenta.com/"
CATALOG_URL = "https://lenta.com/catalog/"

# Optional: set LENTA_PROXY="http://user:pass@host:port" to force a Russian proxy.
PROXY = os.environ.get("LENTA_PROXY") or None


async def wait_for_qrator(page, timeout_ms=20000):
    """
    Wait until the Qrator JS challenge has finished and the page looks real.
    We consider it solved once a catalog API call succeeds OR a known marker
    element is present.
    """
    # A quick heuristic: wait for the SPA to settle.
    try:
        await page.wait_for_load_state("networkidle", timeout=timeout_ms)
    except Exception:
        pass

    # Check whether the qrator_jsid cookie exists (set by the challenge JS).
    for _ in range(30):
        cookies = await page.context.cookies()
        if any(c["name"] == "qrator_jsid" for c in cookies):
            return True
        await page.wait_for_timeout(500)

    # Fallback: probe an API endpoint from inside the page.
    try:
        probe = await page.evaluate(
            """
            async () => {
                try {
                    const r = await fetch('/api-gateway/v1/catalog/categories', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json', 'Accept': 'application/json'},
                        body: JSON.stringify({}),
                        credentials: 'include'
                    });
                    return { status: r.status, ok: r.ok };
                } catch (e) { return { error: String(e) }; }
            }
            """
        )
        if isinstance(probe, dict) and probe.get("ok"):
            return True
        print(f"   ⚠️ Qrator probe: {probe}")
    except Exception as exc:
        print(f"   ⚠️ Qrator probe failed: {exc}")

    return False


async def main():
    STATE_JSON.parent.mkdir(parents=True, exist_ok=True)

    launch_kwargs = dict(
        user_data_dir="./chrome_profile_lenta",
        channel="chrome",
        headless=False,
        viewport={"width": 1440, "height": 900},
    )
    if PROXY:
        launch_kwargs["proxy"] = {"server": PROXY}
        print(f"🌐 Используем прокси: {PROXY}")

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(**launch_kwargs)
        page = context.pages[0] if context.pages else await context.new_page()

        print("🌐 Открываем lenta.com ...")
        await page.goto(HOME_URL, wait_until="domcontentloaded")
        await page.wait_for_timeout(5000)

        print("🛡️  Проходим Qrator challenge ...")
        solved = await wait_for_qrator(page)
        if solved:
            print("✅ Qrator пройден.")
        else:
            print("⚠️ Qrator не подтверждён — продолжаем, но API может отвечать 403.")

        print("\n" + "=" * 60)
        print("👉 ВАШЕ ДЕЙСТВИЕ:")
        print("1. На сайте выберите город и магазин (адрес доставки).")
        print("2. Откройте любой каталог (например, «Молочные продукты»),")
        print("   чтобы сайт отправил запрос с заголовком X-Store-Slug.")
        print("3. Вернитесь в терминал и нажмите ENTER.")
        print("=" * 60)

        # Sniff X-Store-Slug while the user browses.
        sniffed = {"store_slug": None, "last_store_request": None}

        async def on_request(req):
            try:
                if "/api-gateway/v1/catalog/" in req.url:
                    slug = req.headers.get("x-store-slug")
                    if slug:
                        sniffed["store_slug"] = slug
                        sniffed["last_store_request"] = req.url
            except Exception:
                pass

        page.on("request", on_request)

        input("\n⏳ Нажмите ENTER после выбора магазина и открытия каталога... ")
        await page.wait_for_timeout(2000)

        # Make sure a catalog request has fired, to reliably capture the header.
        if not sniffed["store_slug"]:
            print("🔎 X-Store-Slug ещё не пойман — открываем /catalog/ для триггера...")
            try:
                await page.goto(CATALOG_URL, wait_until="domcontentloaded")
                await page.wait_for_timeout(5000)
            except Exception as exc:
                print(f"   ⚠️ Не удалось открыть /catalog/: {exc}")

        # If still nothing, try one direct probe from inside the page.
        if not sniffed["store_slug"]:
            try:
                probe = await page.evaluate(
                    """
                    async () => {
                        try {
                            const r = await fetch('/api-gateway/v1/catalog/categories', {
                                method: 'POST',
                                headers: {'Content-Type': 'application/json', 'Accept': 'application/json'},
                                body: JSON.stringify({}),
                                credentials: 'include'
                            });
                            const ct = r.headers.get('content-type') || '';
                            const body = ct.includes('json') ? await r.json() : await r.text();
                            return { status: r.status, sample: body };
                        } catch (e) { return { error: String(e) }; }
                    }
                    """
                )
                print(f"   🔎 Probe ответ: {str(probe)[:200]}")
            except Exception as exc:
                print(f"   ⚠️ Probe error: {exc}")

        if sniffed["store_slug"]:
            print(f"✅ X-Store-Slug = {sniffed['store_slug']}")
        else:
            print("⚠️ X-Store-Slug не пойман автоматически.")
            print("   Можно ввести вручную (например: 'lenta-vlg' или код магазина).")
            manual = input("   X-Store-Slug (или ENTER, чтобы пропустить): ").strip()
            if manual:
                sniffed["store_slug"] = manual

        # Save full state + store_slug.
        state = await context.storage_state()
        state["store_slug"] = sniffed["store_slug"]
        state["sniffed_request"] = sniffed["last_store_request"]

        STATE_JSON.write_text(
            json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\n💾 Сессия сохранена в {STATE_JSON}")
        print(f"   cookie: {len(state.get('cookies', []))} шт.")
        print(f"   store_slug: {state['store_slug']}")
        print("✅ Теперь можно запускать основной парсер: lenta_shop_scraper.py")

        await context.close()


if __name__ == "__main__":
    asyncio.run(main())