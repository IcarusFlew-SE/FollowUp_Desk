import sys
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(user_data_dir=sys.argv[1], channel="msedge", headless=False)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=30000)
    for sec in (10, 20, 30):
        page.wait_for_timeout(10000)
        print(f"t={sec}s chat_list={page.locator('#pane-side').is_visible()} canvas={page.locator('canvas').count()} "
              f"qr_attr={page.locator('[data-ref]').count()} text={page.inner_text('body')[:90]!r}")
    ctx.close()
