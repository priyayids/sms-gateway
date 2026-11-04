import sys
from playwright.sync_api import sync_playwright
html, pdf, S = sys.argv[1:4]
foot = '<div style="font:8px sans-serif;color:#73736e;width:100%;padding:0 12mm;display:flex;justify-content:space-between"><span>SMS Alarm Gateway · How a message reaches the modem · © 2026 PT Cube Teknologi Indonesia</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>'
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/google/chrome/chrome", args=["--no-sandbox"])
    pg = b.new_page(viewport={"width":1280,"height":900}); errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("file://"+html, wait_until="networkidle"); pg.evaluate("document.fonts.ready")
    pg.screenshot(path=S+"/proto-web.png", full_page=True)
    print("overflow", pg.evaluate("document.documentElement.scrollWidth > innerWidth"), "errors", errs)
    pg.set_viewport_size({"width":420,"height":800}); print("mobile body overflow", pg.evaluate("document.documentElement.scrollWidth > innerWidth"))
    print("mobile overflow els", pg.evaluate("[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1 && !e.closest('svg,.panel,table')).slice(0,5).map(e=>e.tagName+'.'+e.className)"))
    pg.screenshot(path=S+"/proto-mobile.png")
    pg.set_viewport_size({"width":1280,"height":900})
    pg.emulate_media(media="print", color_scheme="light")
    pg.pdf(path=pdf, prefer_css_page_size=True, print_background=True, display_header_footer=True, header_template="<span></span>", footer_template=foot)
    b.close()
