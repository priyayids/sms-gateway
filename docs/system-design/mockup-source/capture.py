"""Screenshot every page, state and section of the running mock_server.py, and save browsable HTML copies."""
import re, shutil, sys
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:8765"
PAGES, SECTIONS, HTML = ROOT / "screenshots/pages", ROOT / "screenshots/sections", ROOT / "mockup-html"
ORIGINAL_CSS = Path("/home/p4i/Project/sms-gateway/gateway/app/static/app.css")
W = 1440

SHOTS = [  # name, path, what to do first
    ("02-overview", "/", None),
    ("03-incidents-all", "/incidents", None),
    ("03-incidents-open", "/incidents?state=open", None),
    ("03-incidents-empty", "/incidents?from=2020-01-01&to=2020-01-02", None),
    ("04-incident-detail-open", "/incidents/1", None),
    ("04-incident-detail-closed", "/incidents/4", None),
    ("05-messages-all", "/messages", None),
    ("05-messages-failed", "/messages?status=failed", None),
    ("06-messages-inbox", "/messages/inbox", None),
    ("07-alarm-groups", "/alarm-groups", None),
    ("08-rules", "/rules", None),
    ("08-rules-item-expanded", "/rules", "details.item >> nth=1 >> summary"),
    ("08-rules-new-rule", "/rules", "details#new > summary, a[href=\"#new\"]"),
    ("09-contacts", "/people", None),
    ("10-settings", "/settings", None),
    ("11-alert-success", "/people?msg=Contact%20saved", None),
    ("11-alert-error", "/people?err=1&msg=That%20phone%20number%20is%20already%20used", None),
]
HTML_NAMES = {"/": "overview", "/incidents": "incidents", "/messages": "messages", "/messages/inbox": "messages-inbox", "/alarm-groups": "alarm-groups",
              "/rules": "rules", "/people": "contacts", "/settings": "settings", "/login": "index", "/incidents/1": "incident-open", "/incidents/4": "incident-closed"}


def slug(t): return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")


def fit(pg):
    """Grow the window to the content, so the side menu reaches the bottom and sticky bars don't cover anything."""
    pg.add_style_tag(content=".matrix { max-height: none !important; }")  # show every row, not the scroll box
    for _ in range(3):
        h = pg.evaluate("document.documentElement.scrollHeight")
        pg.set_viewport_size({"width": W, "height": max(900, h)})
        pg.wait_for_timeout(120)


def clean_paths(pg):
    pg.evaluate(r"""() => { const fix = s => s.replace(/\/home\/p4i\/Pictures\/[^"'\s<]*?\/work\/project\/?/g, 'C:\\Users\\Public\\Documents\\AVEVA Edge 2020 Projects\\DJP\\').replace(/\/home\/p4i\/Pictures\/[^"'\s<]*?\/work\/config\.json/g, 'C:\\SMSGateway\\config.json');
      document.querySelectorAll('input').forEach(i => { if (i.value.includes('/home/p4i')) { i.value = fix(i.value); i.setAttribute('value', i.value); } });
      const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); while (w.nextNode()) if (w.currentNode.data.includes('/home/p4i')) w.currentNode.data = fix(w.currentNode.data); }""")


def sections(pg, page_name):
    fit(pg)
    seen = {}
    for loc, label in [(".stats", lambda e: "stats"), (".card, .block", lambda e: (e.locator("h2").first.inner_text() if e.locator("h2").count() else "card")),
                       (".settings-row", lambda e: e.locator(".section-title").first.inner_text() if e.locator(".section-title").count() else "row"),
                       (".sidebar", lambda e: "side-menu"), (".pagehead", lambda e: "page-header"), (".tabs", lambda e: "tabs"), (".date-filter", lambda e: "date-filter")]:
        for i in range(pg.locator(loc).count()):
            e = pg.locator(loc).nth(i)
            if not e.is_visible():
                continue
            n = slug(label(e)) or "section"
            seen[n] = seen.get(n, 0) + 1
            suffix = f"-{seen[n]}" if seen[n] > 1 else ""
            d = SECTIONS / page_name
            d.mkdir(parents=True, exist_ok=True)
            e.screenshot(path=str(d / f"{n}{suffix}.png"))


def save_html(pg, path):
    name = HTML_NAMES.get(path)
    if not name:
        return
    s = pg.content()
    s = s.replace('"/static/', '"static/')
    s = re.sub(r"<script.*?</script>", "", s, flags=re.S)
    for p, n in sorted(HTML_NAMES.items(), key=lambda x: -len(x[0])):
        s = s.replace(f'href="{p}"', f'href="{n}.html"')
    s = re.sub(r'href="/incidents/\d+"', 'href="incident-open.html"', s)
    s = re.sub(r'href="/incidents\?[^"]*"', 'href="incidents.html"', s)
    s = re.sub(r'href="/messages\?[^"]*"', 'href="messages.html"', s)
    (HTML / f"{name}.html").write_text(s, encoding="utf-8")


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/google/chrome/chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": W, "height": 900})
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 and "/__" not in r.url else None)
    pg.route("**/settings/browse*", lambda r: r.fulfill(json={
        "path": "C:\\Users\\Public\\Documents\\AVEVA Edge 2020 Projects", "parent": "C:\\Users\\Public\\Documents", "project": False, "error": None,
        "folders": [{"name": "DJP", "path": "C:\\x\\DJP", "project": True}, {"name": "Backup 2025", "path": "C:\\x\\b", "project": False}, {"name": "Template", "path": "C:\\x\\t", "project": False}]}))

    # sign-in
    pg.goto(URL + "/login"); fit(pg)
    pg.screenshot(path=str(PAGES / "01-login.png")); save_html(pg, "/login")
    pg.locator(".auth").screenshot(path=str((SECTIONS / "01-login").mkdir(parents=True, exist_ok=True) or SECTIONS / "01-login/sign-in-card.png"))
    pg.fill("[name=username]", "admin"); pg.fill("[name=password]", "wrong"); pg.click("button.btn-primary"); pg.wait_for_load_state("networkidle")
    pg.screenshot(path=str(PAGES / "01-login-error.png"))
    pg.fill("[name=username]", "admin"); pg.fill("[name=password]", "mockup-preview"); pg.click("button.btn-primary"); pg.wait_for_url(URL + "/")

    for name, path, action in SHOTS:
        pg.set_viewport_size({"width": W, "height": 900})
        pg.goto(URL + path); pg.wait_for_load_state("networkidle"); clean_paths(pg)
        if action:
            pg.locator(action).first.click(); pg.wait_for_timeout(200)
        else:
            save_html(pg, path)
        fit(pg)
        pg.screenshot(path=str(PAGES / f"{name}.png"))
        if name in ("02-overview", "03-incidents-all", "04-incident-detail-open", "05-messages-all", "06-messages-inbox", "07-alarm-groups", "08-rules", "09-contacts", "10-settings"):
            sections(pg, name)

    # how it looks at a normal window size
    for name, path in [("02-overview", "/"), ("10-settings", "/settings")]:
        pg.set_viewport_size({"width": W, "height": 900})
        pg.goto(URL + path); pg.wait_for_load_state("networkidle"); clean_paths(pg)
        pg.screenshot(path=str(PAGES / f"{name}-screen-1440x900.png"))

    # folder picker
    pg.set_viewport_size({"width": W, "height": 900})
    pg.goto(URL + "/settings"); clean_paths(pg); pg.click("#browse-open"); pg.wait_for_timeout(400)
    pg.screenshot(path=str(PAGES / "10-settings-folder-picker.png"))

    # problem state
    urlopen(URL + "/__mock/state?degraded=1").read()
    pg.goto(URL + "/"); pg.wait_for_load_state("networkidle"); fit(pg)
    pg.screenshot(path=str(PAGES / "02-overview-degraded.png"))
    urlopen(URL + "/__mock/state?degraded=0").read()

    # before, for comparison: the current stylesheet and no theme
    pg.route("**/static/djp-theme.css", lambda r: r.fulfill(body="", content_type="text/css"))
    pg.route("**/static/app.css", lambda r: r.fulfill(body=ORIGINAL_CSS.read_text(), content_type="text/css"))
    pg.set_viewport_size({"width": W, "height": 900})
    pg.goto(URL + "/"); pg.wait_for_load_state("networkidle"); fit(pg)
    pg.screenshot(path=str(ROOT / "design-reference/current-design-overview.png"))
    b.close()

shutil.rmtree(HTML / "static", ignore_errors=True)
shutil.copytree(ROOT / "mockup-source/app/static", HTML / "static")
print("errors:", errors)
print(len(list(PAGES.glob('*.png'))), "pages,", len(list(SECTIONS.rglob('*.png'))), "sections")
