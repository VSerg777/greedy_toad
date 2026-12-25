"""
Select a Perekrestok shop and save the browser session for the scraper.

Fixes for the "SELECT button not visible" issue:
  * 1920x1080 viewport + device_scale_factor=1  → fixes HiDPI / OS scaling
  * --force-device-scale-factor=1               → Chrome internal scale override
  * --disable-extensions                        → prevents ad-blockers in the
                                                    profile from hiding the CTA
  * 'd' → diagnostic dump of the "Выбрать" buttons
  * ENTER → auto force-click the "Выбрать" button (even if off-screen)
"""
import asyncio
import json
import os
from pathlib import Path

from patchright.async_api import async_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STATE_JSON = PROJECT_ROOT / "service_scripts" / "perekrestok_state.json"

SHOPS_URL = "https://www.perekrestok.ru/shops/kazan"

PROXY = os.environ.get("PEREKRESTOK_PROXY") or None


def launch_args():
    return [
        "--force-device-scale-factor=1",
        "--disable-features=CalculateNativeWinOcclusion",
        "--disable-extensions",
        "--disable-component-extensions-with-background-pages",
        "--disable-background-networking",
        "--start-maximized",
    ]


async def find_select_buttons(page):
    """Return a list of candidate 'Выбрать' buttons with their geometry/state."""
    return await page.evaluate("""
        () => {
            const all = [...document.querySelectorAll('button, a, [role=button]')];
            const re = /(^|\\s)(выбрать|выберите|выбор)(\\s|$)/i;
            const matches = all.filter(el => re.test((el.textContent || '').trim()));
            return matches.map(el => {
                const r = el.getBoundingClientRect();
                const cs = getComputedStyle(el);
                return {
                    text: (el.textContent || '').trim().slice(0, 80),
                    tag: el.tagName,
                    x: Math.round(r.x), y: Math.round(r.y),
                    w: Math.round(r.width), h: Math.round(r.height),
                    display: cs.display,
                    visibility: cs.visibility,
                    opacity: cs.opacity,
                    disabled: el.disabled || false,
                    ariaHidden: el.getAttribute('aria-hidden'),
                    inViewport: r.top < window.innerHeight && r.bottom > 0
                             && r.left < window.innerWidth && r.right > 0,
                };
            });
        }
    """)


async def force_click_select(page):
    """Scroll the last 'Выбрать' button into view, force-show if hidden, click it."""
    return await page.evaluate("""
        () => {
            const all = [...document.querySelectorAll('button, a, [role=button]')];
            const re = /(^|\\s)(выбрать|выберите|выбор)(\\s|$)/i;
            const matches = all.filter(el => re.test((el.textContent || '').trim()) && !el.disabled);
            if (!matches.length) return { ok: false, reason: 'no_buttons' };

            // Prefer the last match — usually the active shop card's CTA.
            const btn = matches[matches.length - 1];

            // Force-show if it's clipped / hidden.
            if (btn.getClientRects().length === 0 || getComputedStyle(btn).visibility === 'hidden') {
                btn.style.cssText +=
                    ';position:fixed !important;top:50% !important;left:50% !important;' +
                    'transform:translate(-50%,-50%) !important;z-index:2147483647 !important;' +
                    'opacity:1 !important;visibility:visible !important;display:block !important;' +
                    'background:#e52322 !important;color:#fff !important;padding:12px 24px !important;' +
                    'border-radius:8px !important;font-size:16px !important;';
            }

            btn.scrollIntoView({ block: 'center', behavior: 'instant' });

            try {
                btn.click();
                return { ok: true, method: 'click', text: (btn.textContent || '').trim() };
            } catch (e) {
                try {
                    btn.dispatchEvent(new MouseEvent('click', {
                        bubbles: true, cancelable: true, view: window
                    }));
                    return { ok: true, method: 'dispatch', text: (btn.textContent || '').trim() };
                } catch (e2) {
                    return { ok: false, reason: String(e2) };
                }
            }
        }
    """)


async def main():
    STATE_JSON.parent.mkdir(parents=True, exist_ok=True)

    launch_kwargs = dict(
        user_data_dir=PROJECT_ROOT / "service_scripts" / "profiles" / "chrome_profile_perekrestok",
        channel="chrome",
        headless=False,
        viewport={"width": 1920, "height": 1080},
        device_scale_factor=1,
        args=launch_args(),
    )
    if PROXY:
        launch_kwargs["proxy"] = {"server": PROXY}
        print(f"🌐 Используем прокси: {PROXY}")

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(**launch_kwargs)
        page = context.pages[0] if context.pages else await context.new_page()

        print("🌐 Открываем perekrestok.ru/shops/kazan ...")
        await page.goto(SHOPS_URL, wait_until="domcontentloaded")
        await page.wait_for_timeout(4000)

        print("\n" + "=" * 60)
        print("👉 ВАШЕ ДЕЙСТВИЕ:")
        print("1. Найдите магазин на карте ИЛИ в списке справа и КЛИКНИТЕ по нему.")
        print("2. Должна появиться карточка магазина с кнопкой «Выбрать».")
        print("3. Если кнопки не видно — введите 'd' для диагностики,")
        print("   затем ENTER — скрипт сам найдёт и нажмёт кнопку.")
        print("4. Если всё-таки не получается — нажмите 'q'.")
        print("=" * 60)

        while True:
            cmd = input(
                "\n⏳ ENTER = нажать «Выбрать» / 'd' = диагностика / 'q' = выход: "
            ).strip().lower()

            if cmd == "q":
                print("⏹️  Выход без сохранения.")
                await context.close()
                return

            if cmd == "d":
                info = await find_select_buttons(page)
                print(f"\n🔎 Найдено кнопок с текстом 'Выбрать': {len(info)}")
                for b in info:
                    print(
                        f"   • <{b['tag']}> '{b['text']}' "
                        f"@ ({b['x']},{b['y']}) {b['w']}x{b['h']} "
                        f"vis={b['visibility']} op={b['opacity']} "
                        f"inViewport={b['inViewport']} disabled={b['disabled']}"
                    )
                print("\n💡 Если кнопок 0 — карточка магазина не открылась.")
                print("   Кликните по магазину в списке справа (не на карте).")
                continue

            break

        clicked = await force_click_select(page)
        if clicked.get("ok"):
            print(f"✅ Кнопка «{clicked.get('text','')}» нажата ({clicked.get('method')}).")
            await page.wait_for_timeout(2500)
        else:
            print(f"⚠️ Автонажатие не удалось: {clicked}")
            print("   Если магазин уже выбран вручную (видно в шапке сайта) — продолжаем.")

        await context.storage_state(path=str(STATE_JSON))
        print(f"\n💾 Сессия сохранена в {STATE_JSON}")
        print("✅ Теперь можно запускать основной парсер: parsers/perekrestok_shop_scraper.py")

        await context.close()


if __name__ == "__main__":
    asyncio.run(main())