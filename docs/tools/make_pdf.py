"""Print docs/project-visual.html to PDF (A4 landscape). Needs Chrome/Chromium.

    cd gateway && uv run --with playwright python ../docs/tools/make_pdf.py [out.pdf]
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

DOCS = Path(__file__).resolve().parents[1]
out = sys.argv[1] if len(sys.argv) > 1 else "/home/p4i/Documents/SMS-Alarm-Gateway-Reference.pdf"
footer = ('<div style="font:9px IBM Plex Mono,monospace;color:#8a8a85;width:100%;padding:0 12mm;display:flex;'
          'justify-content:space-between"><span>SMS Alarm Gateway · Project reference · © 2026 PT Cube Teknologi Indonesia'
          '</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>')
with sync_playwright() as p:
    # executable_path: use the installed Chrome; --no-sandbox only needed when running as root
    b = p.chromium.launch(executable_path="/opt/google/chrome/chrome", args=["--no-sandbox"])
    pg = b.new_page()
    pg.emulate_media(media="print", color_scheme="light")
    pg.goto((DOCS / "project-visual.html").as_uri(), wait_until="networkidle")
    pg.evaluate("document.fonts.ready")
    pg.pdf(path=out, prefer_css_page_size=True, print_background=True, display_header_footer=True,
           header_template="<span></span>", footer_template=footer)
    b.close()
print("wrote", out)
