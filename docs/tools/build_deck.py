"""Build the technical flow deck (A4 landscape PDF). Needs Chrome.

    cd gateway && uv run --with playwright python ../docs/tools/build_deck.py [out_dir]

Every slide is one fixed A4 page. The script fails if any slide's content overflows its page.
Update the tables here when the code changes: they are written by hand from gateway/app.
"""
import html
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/home/p4i/Documents/SMSGatewayDeck")
FONTS = (REPO / "gateway/app/static/fonts").as_uri()


def md(s) -> str:
    """Escape, then `code` and **bold**."""
    s = html.escape(str(s), quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)


def table(head, rows, widths=None, cls=""):
    cols = "".join(f'<col style="width:{w}%">' for w in widths) if widths else ""
    th = "".join(f"<th>{md(h)}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{cell(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><colgroup>{cols}</colgroup><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>'


TAGS = {"OK": "ok", "PARTIAL": "warn", "GAP": "bad", "P1": "bad", "P2": "warn", "P3": "gray"}


def cell(c):
    return f'<span class="tag {TAGS[c]}">{c}</span>' if c in TAGS else md(c)


def pre(title, body, status="", cls=""):
    st = f'<span class="st">{md(status)}</span>' if status else ""
    return f'<figure class="code {cls}"><figcaption><span>{md(title)}</span>{st}</figcaption><pre>{html.escape(body, quote=False)}</pre></figure>'


def note(text, cls=""):
    return f'<p class="note {cls}">{md(text)}</p>'


def bullets(items):
    return "<ul>" + "".join(f"<li>{md(i)}</li>" for i in items) + "</ul>"


# ---------------------------------------------------------------- diagrams ----
def esc(t):
    return html.escape(str(t), quote=False)


def box(x, y, w, h, title, sub=None, cls=""):
    lines = sub if isinstance(sub, (list, tuple)) else ([sub] if sub else [])
    total = 16 + 14 * len(lines)
    ty = y + (h - total) / 2 + 12
    s = f'<rect class="n {cls}" x="{x}" y="{y}" width="{w}" height="{h}"/>'
    s += f'<text class="t {cls}" x="{x + w / 2}" y="{ty}" text-anchor="middle">{esc(title)}</text>'
    for i, l in enumerate(lines):
        s += f'<text class="s {cls}" x="{x + w / 2}" y="{ty + 16 + 14 * i}" text-anchor="middle">{esc(l)}</text>'
    return s


def diamond(cx, cy, w, h, lines):
    p = f"{cx},{cy - h / 2} {cx + w / 2},{cy} {cx},{cy + h / 2} {cx - w / 2},{cy}"
    s = f'<polygon class="n q" points="{p}"/>'
    y0 = cy - (len(lines) - 1) * 7 + 4
    for i, l in enumerate(lines):
        s += f'<text class="s dk" x="{cx}" y="{y0 + 14 * i}" text-anchor="middle">{esc(l)}</text>'
    return s


def ar(d, cls=""):
    return f'<path class="l {cls}" d="{d}" marker-end="url(#m{"r" if "red" in cls else ""})"/>'


def lb(x, y, t, cls="", anchor="middle"):
    return f'<text class="lb {cls}" x="{x}" y="{y}" text-anchor="{anchor}">{esc(t)}</text>'


def svg(w, h, body, label):
    return (f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}"><defs>'
            '<marker id="m" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#111"/></marker>'
            '<marker id="mr" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#b42318"/></marker>'
            f"</defs>{body}</svg>")


def entity(x, y, w, name, cols, cls=""):
    h = 26 + 17 * len(cols) + 6
    s = f'<rect class="n" x="{x}" y="{y}" width="{w}" height="{h}"/><rect class="eh {cls}" x="{x}" y="{y}" width="{w}" height="26"/>'
    s += f'<text class="eht" x="{x + 10}" y="{y + 18}">{esc(name)}</text>'
    for i, (c, t) in enumerate(cols):
        yy = y + 26 + 17 * i + 15
        kind = "pk" if c.startswith("*") else "fk" if c.startswith(">") else ""
        s += f'<text class="ec {kind}" x="{x + 10}" y="{yy}">{esc(c.lstrip("*>"))}</text><text class="et" x="{x + w - 8}" y="{yy}" text-anchor="end">{esc(t)}</text>'
    return s


ARCH = svg(1040, 480, (
    '<rect class="zone" x="210" y="20" width="490" height="345"/>'
    + lb(224, 42, "DJP SERVER  ·  sms-gateway.exe  ·  one Python process", "zl", "start")
    + box(10, 60, 165, 74, "MConex", ["separate service", "not changed by us"], "ext")
    + box(10, 196, 165, 74, "Alarm log", ["Alarm\\alYYMMDD.alh", "UTF-16 LE, | fields"], "store")
    + box(10, 306, 165, 74, "Tag database", ["Database\\tagl.txt", "alarm definitions"], "store")
    + ar("M92 134V196") + lb(100, 160, "appends", "", "start")
    + box(232, 60, 140, 66, "Watcher thread", ["every 1 s"], "key")
    + box(232, 148, 140, 66, "Tick thread", ["every 10 s"], "key")
    + box(232, 236, 140, 66, "Sender thread", ["every 5 s or on wake"], "key")
    + box(418, 60, 130, 66, "Engine", ["routing, flood,", "repeat"])
    + box(418, 236, 130, 66, "Router client", ["rut240.py"])
    + box(570, 148, 118, 66, "smsgw.db", ["SQLite, WAL"], "db")
    + box(232, 315, 456, 40, "FastAPI + uvicorn: console pages, actions, /healthz, Excel and PDF reports")
    + ar("M175 220H200V93H232") + lb(195, 170, "read", "", "end")
    + ar("M372 93H418") + ar("M372 181H395V110H418")
    + ar("M548 100L590 148") + '<path class="l" d="M570 200L372 262" marker-start="url(#m)" marker-end="url(#m)"/>'
    + ar("M372 269H418")
    + ar("M175 345H232") + lb(203, 337, "Sync")
    + ar("M630 315V214")
    + box(765, 236, 125, 66, "RUT240", ["RutOS 7 REST", "HTTPS :443"], "ext")
    + box(915, 236, 115, 66, "Telkomsel", ["cellular network"], "ext")
    + box(915, 345, 115, 56, "Phones", ["SMS, one-way"], "ext")
    + ar("M548 269H765") + lb(827, 226, "JSON + bearer token")
    + ar("M890 269H915") + ar("M972 302V345")
    + box(765, 335, 125, 66, "Operator browser", ["session cookie"], "ext")
    + ar("M765 345H688") + lb(726, 337, "HTTP :8000")
    + box(232, 400, 150, 56, "config.json", ["settings + secrets"], "store")
    + box(400, 400, 150, 56, "logs\\gateway.log", ["5 MB x 6 files"], "store")
    + box(568, 400, 120, 56, "Supervisor", ["restarts server"], "key")
    + ar("M307 400V355") + ar("M475 355V400") + ar("M628 400V355")
    + '<rect class="n store" x="10" y="440" width="16" height="12"/>' + lb(32, 451, "file", "", "start")
    + '<rect class="n key" x="100" y="440" width="16" height="12"/>' + lb(122, 451, "our code", "", "start")
    + '<rect class="n ext" x="10" y="464" width="16" height="12"/>' + lb(32, 475, "external", "", "start")
    + '<rect class="n db" x="100" y="464" width="16" height="12"/>' + lb(122, 475, "database", "", "start")
), "Architecture: MConex writes files, three threads in one process read them, store to SQLite and send through the router to phones.")


def stage(x, n, title, fn, data, cls=""):
    s = f'<rect class="n {cls}" x="{x}" y="60" width="150" height="150"/>'
    s += f'<text class="num" x="{x + 10}" y="84">{n}</text><text class="t" x="{x + 30}" y="84">{esc(title)}</text>'
    for i, l in enumerate(fn):
        s += f'<text class="s mono" x="{x + 10}" y="{108 + 15 * i}">{esc(l)}</text>'
    for i, l in enumerate(data):
        s += f'<text class="s" x="{x + 10}" y="{168 + 15 * i}">{esc(l)}</text>'
    return s


E2E = svg(1040, 225, (
    lb(10, 30, "WATCHER THREAD", "zl", "start") + lb(690, 30, "SENDER THREAD", "zl", "start")
    + '<path class="band" d="M10 40H670"/><path class="band" d="M690 40H1030"/>'
    + stage(10, 1, "Read file", ["watch_once()", "read_new()"], ["new bytes after", "file_offsets row"])
    + stage(180, 2, "Parse", ["parse_line()"], ["28 fields become", "an AlarmEvent"])
    + stage(350, 3, "Decide", ["process_events()", "match_rule()"], ["raised, normalized", "or ignored"])
    + stage(520, 4, "Queue", ["notify(), queue()", "commit"], ["incident + messages", "+ offset, atomically"])
    + stage(690, 5, "Send", ["send_once()", "Rut240.send()"], ["POST to router,", "one per phone"])
    + stage(860, 6, "Record", ["status = sent", "commit per SMS"], ["or back off and", "retry, then failed"])
    + "".join(ar(f"M{x} 135H{x + 20}") for x in (160, 330, 500, 840))
    + ar("M670 135H690", "") + lb(680, 225, "")
), "Six stages of an alarm: read, parse, decide, queue, send, record.")

DECIDE = svg(1040, 460, (
    box(10, 12, 170, 44, "AlarmEvent", ["from parse_line()"], "key")
    + diamond(95, 118, 170, 80, ["kind from fields", "5 and 6"])
    + ar("M95 56V78")
    + ar("M180 118H250") + lb(215, 110, "raised")
    + diamond(335, 118, 170, 76, ["same tag, message,", "raised_at exists?"])
    + ar("M335 80V50") + lb(343, 72, "yes", "", "start") + box(265, 12, 140, 38, "Skip (dedup)", None, "mut")
    + ar("M420 118H480") + lb(450, 110, "no")
    + diamond(565, 118, 170, 76, ["enabled rule", "with groups?"])
    + ar("M650 118H710") + lb(680, 110, "yes")
    + box(710, 88, 150, 60, "Incident open", ["add to opened[]"], "key")
    + ar("M565 156V190") + lb(573, 178, "no", "", "start")
    + box(490, 190, 150, 60, "Incident unrouted", ["recorded, no SMS"], "mut")
    + ar("M860 118H890")
    + box(890, 88, 140, 60, "notify(opened)", ["after the batch"], "key")
    + ar("M960 148V192")
    + diamond(960, 235, 140, 86, ["more than 10", "opened in", "this read?"])
    + ar("M960 278V320") + lb(968, 304, "no", "", "start")
    + box(880, 320, 150, 54, "One SMS per alarm", ["per phone, linked"], "db")
    + ar("M890 235H830") + lb(860, 227, "yes")
    + box(680, 208, 150, 54, "One summary", ["per phone, no incident"], "db")
    + ar("M955 374V400") + box(790, 400, 240, 46, "schedule(): next repeat, if enabled", None)
    + ar("M95 158V300") + lb(103, 240, "normalized", "", "start")
    + diamond(95, 340, 170, 80, ["incident found", "and not closed?"])
    + ar("M180 340H250") + lb(215, 332, "yes")
    + diamond(335, 340, 170, 76, ["was open, has rule,", "send_on_normal?"])
    + ar("M420 340H480") + lb(450, 332, "yes")
    + box(480, 315, 150, 50, "Queue Normalise", ["per phone, no summary"], "db")
    + ar("M630 340H680") + box(680, 315, 160, 50, "state = closed", ["normalized_at set"], "key")
    + ar("M335 378V400H760V365") + lb(530, 414, "no: close without SMS")
    + ar("M95 380V412") + lb(103, 400, "no", "", "start") + box(10, 412, 170, 36, "Ignore line", None, "mut")
    + lb(10, 190, "acked lines", "dk", "start") + lb(10, 205, "are ignored", "dk", "start")
), "Decision flow of process_events for raised and normalized alarm lines.")

STATES = svg(620, 330, (
    '<circle cx="30" cy="150" r="9" fill="#111"/>'
    + box(170, 40, 150, 70, "open", ["rule found", "SMS queued"], "key")
    + box(170, 200, 150, 70, "unrouted", ["no usable rule", "no SMS"], "mut")
    + box(450, 120, 150, 70, "closed", ["normalized_at set"], "db")
    + ar("M39 145L170 85") + lb(92, 100, "raised + rule")
    + ar("M39 155L170 225") + lb(92, 214, "raised, no rule")
    + ar("M320 75L450 140") + lb(345, 62, "normalized: Normalise SMS queued", "", "start")
    + ar("M320 235L450 170") + lb(395, 228, "normalized: no SMS", "", "start")
    + '<path class="l" d="M200 40V10H290V40" marker-end="url(#m)"/>' + lb(298, 26, "tick: repeat SMS, up to repeat_max", "", "start")
), "Incident states: open, unrouted, closed.")

MSGSTATE = svg(560, 200, (
    '<circle cx="20" cy="70" r="8" fill="#111"/>'
    + box(70, 40, 120, 60, "queued", ["attempts = k"], "key")
    + box(270, 10, 120, 60, "sent", ["sent_at set"], "db")
    + box(270, 120, 120, 60, "failed", ["after 6 attempts"], "bad")
    + ar("M28 70H70") + ar("M190 60L270 40") + lb(225, 40, "router OK")
    + ar("M190 85L270 150", "red") + lb(244, 108, "attempts = 6", "", "start")
    + '<path class="l" d="M100 100V135H160V100" marker-end="url(#m)"/>' + lb(130, 152, "error: back off")
    + '<path class="l" d="M330 180V196H45V85H70" marker-end="url(#m)"/>' + lb(200, 191, "Retry button: attempts = 0")
), "Message states: queued, sent, failed.")

BACKOFF = svg(1040, 120, (
    '<path class="band" d="M20 60H1020"/>'
    + "".join(f'<circle cx="{x}" cy="60" r="7" fill="{c}"/><text class="s dk" x="{x}" y="38" text-anchor="middle">{a}</text><text class="s" x="{x}" y="86" text-anchor="middle">{t}</text>'
              for x, c, a, t in [(30, "#111", "try 1", "0 s"), (70, "#111", "try 2", "+30 s"), (125, "#111", "try 3", "+1 min"), (215, "#111", "try 4", "+2 min"), (420, "#111", "try 5", "+5 min"), (825, "#b42318", "try 6: failed", "+10 min")])
    + lb(825, 108, "18.5 minutes after the first try, plus send time", "dk")
), "Retry timing: six tries over about 18.5 minutes.")

ERD = svg(1040, 560, (
    entity(10, 20, 195, "contacts", [("*id", "int"), ("name", "varchar 100"), ("phone UQ", "varchar 20"), ("active", "bool")])
    + entity(265, 20, 170, "group_members", [("*>group_id", "FK cascade"), ("*>contact_id", "FK cascade")], "link")
    + entity(495, 20, 200, "groups", [("*id", "int"), ("name UQ", "varchar 100"), ("description", "varchar 255")])
    + entity(495, 165, 200, "rule_groups", [("*>rule_id", "FK cascade"), ("*>group_id", "FK cascade")], "link")
    + entity(495, 290, 200, "rules", [("*id", "int"), ("tag IDX", "varchar 255"), ("message", "null = any"), ("description", "varchar 255"), ("enabled", "bool"), ("in_project", "bool null")])
    + entity(30, 240, 230, "incidents", [("*id", "int"), (">rule_id", "FK set null"), ("tag, message", "varchar 255"), ("value", "varchar 50"), ("raised_at", "UTC"), ("state IDX", "varchar 10"), ("normalized_at", "UTC null"), ("repeats_sent", "int"), ("last_notified_at", "UTC null"), ("next_action_at IDX", "UTC null"), ("created_at", "UTC")])
    + entity(800, 20, 230, "messages", [("*id", "int"), (">incident_id", "FK set null"), ("phone", "varchar 20"), ("body", "text"), ("status IDX", "varchar 10"), ("attempts", "int"), ("next_attempt_at", "UTC null"), ("error", "text null"), ("created_at", "UTC"), ("sent_at", "UTC null")])
    + entity(800, 330, 230, "file_offsets", [("*file_name", "varchar 50"), ("byte_offset", "int"), ("updated_at", "UTC")], "alone")
    + entity(800, 440, 230, "users", [("*id", "int"), ("username UQ", "varchar 50"), ("password_hash", "argon2")], "alone")
    + '<path class="l" d="M205 50H265"/><path class="l" d="M435 50H495"/><path class="l" d="M595 103V165"/><path class="l" d="M595 231V290"/>'
    + '<path class="l" d="M495 350H260"/>'
    + lb(235, 42, "1:N") + lb(465, 42, "N:1") + lb(606, 145, "1:N", "", "start") + lb(606, 260, "N:1", "", "start")
    + lb(378, 342, "1 rule : N incidents")
    + '<path class="l" d="M260 440H750V100H800"/>' + lb(505, 456, "1 incident : N messages (null for summary and test SMS)")
    + lb(30, 477, "UNIQUE (tag, message, raised_at)", "dk", "start") + lb(30, 492, "is the dedup key", "dk", "start") + lb(30, 530, "Blue = primary key  ·  Orange = foreign key  ·  UQ = unique  ·  IDX = indexed  ·  UTC = stored as UTC", "dk", "start")
    + lb(800, 318, "NO RELATION: BOOKKEEPING", "zl", "start")
), "Entity relationship diagram of nine tables.")

STARTUP = svg(1040, 310, (
    box(10, 10, 150, 60, "Windows boot", ["or shortcut starts it"], "ext")
    + box(190, 10, 150, 60, "Scheduled Task", ["SYSTEM, no login"], "ext")
    + box(370, 10, 150, 60, "--service", ["supervise() loop"], "key")
    + box(550, 10, 150, 60, "--serve", ["child process"], "key")
    + box(730, 10, 150, 60, "settings import", ["config.json, new secret"])
    + box(890, 10, 140, 60, "logging", ["logs\\gateway.log"])
    + "".join(ar(f"M{x} 40H{x + 30}") for x in (160, 340, 520, 700)) + ar("M880 40H890")
    + ar("M960 70V110")
    + box(890, 110, 140, 60, "init_db()", ["WAL, create tables"], "db")
    + box(730, 110, 130, 60, "default admin", ["if users is empty"], "db")
    + box(570, 110, 130, 60, "start_workers()", ["3 daemon threads"], "key")
    + box(370, 110, 170, 60, "uvicorn listens", ["web_port, default 8000"], "key")
    + ar("M890 140H860") + ar("M730 140H700") + ar("M570 140H540")
    + ar("M455 170V215") + box(370, 215, 170, 44, "Running", None, "ok")
    + box(10, 200, 310, 60, "Server exits with an error", ["supervise() logs it, waits 15 s, starts --serve again"], "bad")
    + ar("M320 230H345V90H625V70", "red") + lb(490, 84, "--serve restarted by the --service loop", "red")
), "Startup sequence from Windows boot to a running server, with the restart loop.")

SENDFLOW = svg(620, 330, (
    box(10, 10, 170, 50, "Wake or 5 s passed", None, "key")
    + box(10, 90, 170, 60, "SELECT queued, due", ["oldest first, max 20"], "db")
    + box(10, 180, 170, 50, "commit", ["release the DB lock"], "db")
    + ar("M95 60V90") + ar("M95 150V180") + ar("M180 205H240")
    + box(240, 175, 150, 60, "router.send()", ["HTTP POST, up to 15 s"], "ext")
    + ar("M390 190L450 90") + lb(412, 125, "OK", "", "end")
    + ar("M390 220L450 270", "red") + lb(356, 268, "RouterError", "red", "start")
    + box(450, 60, 160, 60, "status = sent", ["error cleared"], "db")
    + box(450, 240, 160, 70, "attempts + 1", ["next_attempt_at, or", "failed at attempt 6"], "bad")
    + box(450, 150, 160, 60, "commit per message", ["a crash can't resend all"], "db")
    + ar("M530 120V150") + ar("M530 240V210")
    + '<path class="l" d="M450 162H315V175" marker-end="url(#m)"/>' + lb(382, 156, "next SMS")
    + box(10, 255, 335, 56, "Other exception: batch stops, the loop logs it", ["and tries again next cycle"], "bad")
), "Sender flow: read due messages, release the lock, send one by one, commit per message.")

LIFECYCLE = svg(1040, 150, (
    box(10, 40, 130, 70, "Browser", ["form or link"], "ext")
    + box(180, 40, 130, 70, "Uvicorn", ["HTTP/1.1, threadpool"], "key")
    + box(350, 40, 140, 70, "SessionMiddleware", ["signed cookie, 12 h"], "key")
    + box(530, 40, 140, 70, "Route + Depends", ["user(), db()"], "key")
    + box(710, 40, 130, 70, "SQLAlchemy", ["BEGIN IMMEDIATE"], "db")
    + box(880, 40, 150, 70, "Jinja template", ["or 303 + ?msg="], "key")
    + "".join(ar(f"M{x} 75H{y}") for x, y in ((140, 180), (310, 350), (490, 530), (670, 710), (840, 880)))
    + lb(600, 28, "no session: 303 to /login", "red")
), "Console request lifecycle.")

ROUTERSEQ = svg(1040, 395, (
    '<path class="life" d="M150 34V390"/><path class="life" d="M700 34V390"/><path class="life dashed" d="M980 34V390"/>'
    + lb(150, 22, "Gateway: rut240.py", "b") + lb(700, 22, "RUT240 REST API", "b") + lb(980, 22, "Modem to phone", "b")
    + '<rect class="bandr" x="10" y="42" width="1020" height="80"/>' + lb(712, 60, "LOG IN: first use, or after a 401", "zl", "start")
    + ar("M150 78H700") + lb(425, 72, "POST /api/login   { username, password }")
    + ar("M700 108H150") + lb(425, 102, "200   { success, data: { token, expires: 299 } }")
    + '<rect class="bandr" x="10" y="130" width="1020" height="82"/>' + lb(712, 148, "SEND: one request per phone number", "zl", "start")
    + ar("M150 166H700", "key") + lb(425, 160, "POST /api/messages/actions/send   Authorization: Bearer token")
    + '<path class="l" stroke-dasharray="5 4" d="M700 176H980" marker-end="url(#m)"/>' + lb(840, 170, "SMS, not visible to us")
    + ar("M700 198H150") + lb(425, 192, "200   { success: true }  marks the message sent")
    + '<rect class="bandr" x="10" y="220" width="1020" height="96"/>' + lb(712, 238, "TOKEN EXPIRED: retried once, new token", "zl", "start")
    + ar("M150 252H700") + lb(425, 246, "POST send   old token")
    + ar("M700 276H150", "red") + lb(425, 270, "401   code 123, Expired bearer token", "red")
    + ar("M150 304H700") + lb(425, 298, "POST /api/login, then POST send again")
    + '<rect class="bandr" x="10" y="324" width="1020" height="62"/>' + lb(712, 342, "HEALTH: at most once a minute", "zl", "start")
    + ar("M150 354H700") + lb(425, 349, "GET /api/modems/status")
    + ar("M700 376H150") + lb(425, 371, "200   netstate, oper, conntype, signal, rsrp")
), "Sequence of router API calls.")

INSTALL = svg(1040, 215, (
    box(10, 10, 170, 60, "Double-click exe", ["no arguments"], "ext")
    + box(210, 10, 150, 60, "UAC prompt", ["ShellExecuteW runas"], "ext")
    + box(390, 10, 180, 60, "Stop old gateway", ["schtasks /End, taskkill"], "key")
    + box(600, 10, 170, 60, "Port free?", ["15 s wait, connect test"], "key")
    + box(800, 10, 230, 60, "Copy exe to C:\\SMSGateway", ["via .new, then atomic replace"], "key")
    + "".join(ar(f"M{a} 40H{b}") for a, b in ((180, 210), (360, 390), (570, 600), (770, 800)))
    + ar("M915 70V110")
    + box(800, 110, 230, 60, "Folder permissions", ["SYSTEM + Admins full, Users list only"], "db")
    + box(590, 110, 180, 60, "Scheduled Task", ["at boot, runs --service"], "db")
    + box(390, 110, 170, 60, "Firewall rule", ["inbound TCP web_port"], "db")
    + box(210, 110, 150, 60, "Shortcuts", ["Desktop, Start Menu"], "db")
    + box(10, 110, 170, 60, "Start + open browser", ["un-elevated, via Explorer"], "ok")
    + "".join(ar(f"M{a} 140H{b}") for a, b in ((800, 770), (590, 560), (390, 360), (210, 180)))
    + lb(685, 190, "Any failure stops here and shows a message box. Data in C:\\SMSGateway is never touched.", "dk")
), "One click install flow.")

# ---------------------------------------------------------------- slides ----
S = []


def slide(section, title, body, lead=""):
    S.append((section, title, lead, body))


SEC_OV, SEC_RUN, SEC_PARSE, SEC_LOGIC, SEC_DB, SEC_HTTP, SEC_ROUTER, SEC_CODE, SEC_FAIL, SEC_STATUS = (
    "1 Overview", "2 Runtime", "3 Data parsing", "4 Process logic", "5 Database", "6 HTTP console", "7 Router API", "8 Code map", "9 Failures", "10 Status")

slide(SEC_OV, "The system on one page", f"""
<div class="kpis">
<div><b>3</b><span>background threads in one exe</span></div><div><b>9</b><span>database tables</span></div>
<div><b>37</b><span>HTTP routes: 15 GET, 22 POST</span></div><div><b>7</b><span>router API calls used</span></div><div><b>106</b><span>automated tests passing</span></div></div>
<div class="cols">
<div><h3>What it does</h3>{bullets([
 "Reads the alarm history files MConex writes, about once a second.",
 "Matches each alarm to a rule, then to groups of contacts.",
 "Sends an SMS through a Teltonika RUT240 when an alarm is raised and when it returns to normal.",
 "Records every alarm and SMS in SQLite, with a web console and Excel and PDF reports.",
 "Installs itself on Windows from one exe, and starts at boot with no login."])}</div>
<div><h3>What it deliberately doesn't do</h3>{bullets([
 "**One-way only.** No acknowledge by SMS or web, and no escalation (decided 4 Nov 2026).",
 "**Doesn't touch MConex.** It only reads MConex's files, and never writes to them.",
 "**No alerting about itself.** Status is shown on the console and `/healthz`; nobody is texted if the gateway fails.",
 "**One role.** Every console user is an admin."])}</div>
<div><h3>Stack</h3>{table(["Layer", "Technology"], [
 ["Language", "Python 3.12 (3.11 or newer)"], ["Web", "FastAPI, uvicorn, Jinja2"], ["Database", "SQLite with SQLAlchemy 2"], ["Router client", "httpx"],
 ["Passwords", "argon2"], ["Reports", "openpyxl, reportlab"], ["Packaging", "PyInstaller, one exe"]], [36, 64])}</div>
</div>""", "A one-way SMS alarm gateway for the EMS at DJP, 1,900 lines of Python.")

slide(SEC_OV, "Architecture", ARCH + table(["Connection", "Protocol", "Direction", "Notes"], [
 ["MConex files → gateway", "Local file read", "Read only", "Alarm log every 1 s; `tagl.txt` only on Sync"],
 ["Gateway → RUT240", "HTTPS, JSON, bearer token", "Outbound :443", "One request per SMS, per phone; self-signed certificate"],
 ["Browser → gateway", "HTTP, HTML forms, signed cookie", "Inbound :8000", "LAN only; firewall rule added by the installer"],
 ["Monitor → gateway", "HTTP, JSON", "Inbound :8000", "`/healthz` needs no login"]], [24, 28, 14, 34]), "Everything runs in one program. MConex and the router are outside it, and files and HTTPS are the only connections.")

slide(SEC_OV, "End to end: from alarm to phone", E2E + f"""
<div class="cols c2"><div>{table(["Stage", "What's guaranteed", "Timing"], [
 ["1 Read", "Only complete lines. A half-written line waits for the next read", "Every 1 s"],
 ["2 Parse", "A malformed line is skipped, and never stops the read", "Same cycle"],
 ["3 Decide", "The same alarm is never opened twice (unique key)", "Same cycle"],
 ["4 Queue", "Incident, SMS and file position commit together", "Same cycle"],
 ["5 Send", "The sender wakes at once when alarms were read. No DB lock is held during HTTP", "Immediately"],
 ["6 Record", "Each SMS commits on its own", "After each send"]], [17, 61, 22])}</div>
<div><h3>Example SMS (defaults in Settings)</h3>{pre("Alarm", "05/11/2026 13:55 (DJP)" + chr(10) + "T2 Hi Alarm DC lama > Alarm" + chr(10) + "Value: 28.4")}
{pre("Back to normal", "05/11/2026 14:12 (DJP)" + chr(10) + "T2 Hi Alarm DC lama > Normalise" + chr(10) + "Value: 25")}
{note("In normal conditions the gateway adds about 1 to 2 seconds plus the router's send time. Delivery time after the router accepts the SMS isn't visible to us.")}</div></div>""", "Six stages on two threads. The database is the handover between them, so nothing is lost if the sender is slow.")

slide(SEC_RUN, "Runtime: processes and threads", f"""
<div class="cols c2"><div><h3>Processes</h3>{table(["Started with", "Role", "Lifetime"], [
 ["no arguments", "Install or update (asks for admin)", "Exits when done"],
 ["`--open PORT`", "Desktop shortcut: start if stopped, open browser", "Exits when done"],
 ["`--stop` `--uninstall`", "Start Menu actions", "Exit when done"],
 ["`--service`", "Scheduled Task target: `supervise()` restart loop", "Always on"],
 ["`--serve`", "The server itself: web and three threads", "Restarted 15 s after it exits"]], [31, 47, 22])}
<h3>Thread loop: `Workers._loop()`</h3>
{bullets(["Runs its function, and on success clears `health[name_error]`.",
 "Any exception is caught, logged with a traceback and stored in `health`, so the thread stays alive and Overview shows it.",
 "Then waits for its interval, or for the wake event (sender only)."])}</div>
<div><h3>Background threads</h3>{table(["Thread", "Interval", "Function", "Does"], [
 ["watcher", "1 s", "`_watch()` → `watch_once()`", "Read files, open and close incidents, queue SMS, wake sender"],
 ["tick", "10 s", "`_tick()` → `engine.tick()`", "Queue due repeat SMS, wake sender"],
 ["sender", "5 s or wake", "`_send()` → `send_once()`", "Send up to 20 due SMS; router status at most once a minute"]], [13, 13, 33, 41])}
<h3>Shared state</h3>{table(["State", "Where", "Used by"], [
 ["`health` dict", "Memory", "Threads write; `/healthz`, Overview read"],
 ["`wake` event", "Memory", "Watcher, tick and web actions set it; sender waits on it"],
 ["Everything else", "`smsgw.db`", "All threads, through short transactions"]], [24, 18, 58])}
{note("**Throughput:** the sender is sequential. Each SMS is one HTTP request, and a batch is 20. A burst larger than 20 continues in the next cycle, up to 5 s later unless more alarms wake it. The maximum rate on the real router hasn't been measured.")}</div></div>""",
"Threads never call each other. They share only the database, a health dictionary and a wake signal.")

slide(SEC_RUN, "Startup, restart and first run", STARTUP + f"""
<div class="cols c3" style="margin-top:6px"><div><h3>First start on an empty folder</h3>{bullets(["`session_secret` is generated and saved to `config.json`.","`smsgw.db` and 9 tables are created.","User `admin / admin123` is created; a banner warns until it's changed.","Today's existing alarm lines are skipped (`alarm_start_at = end`)."])}</div>
<div><h3>Normal restart</h3>{bullets(["Reading continues from the saved `file_offsets` position.","Alarms raised during a short stop are picked up, then texted late.","Queued SMS survive and are sent."])}</div>
<div><h3>Shutdown</h3>{bullets(["`lifespan` sets the stop and wake events; the threads are daemons.","A forced kill is safe for data: see the transaction page.","`--stop` ends the task and kills the SYSTEM processes."])}</div></div>""",
"The Scheduled Task only keeps the supervisor running. The supervisor keeps the server running.")

raw = "005|29/10/2026|13:22:43.694|rH6|H6 Hi Alarm DC lama|1|1|71.672772|1|0|a|2|1|          |            |          |            |support| |support|DESKTOP-HM33682|0.000000|-420|0|58:0:0:2| ||"
slide(SEC_PARSE, "Parsing the alarm file: format", pre("One real line from docs/samples/al261029_windows_utf16.alh (format 005, 28 fields)", raw, "UTF-16 LE on Windows, UTF-8 on Linux, both with a BOM") + f"""
<div class="cols c2"><div>{table(["Field", "Meaning", "Example", "Becomes"], [
 ["0", "Format version", "`005`", "Line must start with digits"],
 ["1, 2", "Raise date, time", "`29/10/2026`, `13:22:43.694`", "`raised_at`, part of dedup key"],
 ["3", "Tag", "`rH6`", "`tag`: rule match, SMS"],
 ["4", "Alarm message", "`H6 Hi Alarm DC lama`", "`message`: rule match, SMS"],
 ["5", "Ack pending, 1 or 0", "`1`", "`ack_pending`"],
 ["6", "Active, 1 or 0", "`1`", "`active`"],
 ["7", "Tag value now", "`71.672772`", "`value`, SMS shows `71.6728`"],
 ["13, 14", "Normalize date, time", "blank", "`normalized_at`"],
 ["22", "Bias in minutes, sign inverted", "`-420`", "Time zone UTC+7"]], [10, 32, 30, 28])}
{note("Other fields (priority, type, group, ack time, user, computer) are read past and not used.")}</div>
<div><h3>Field 5 and 6 decide the event</h3>{table(["active", "ack_pending", "`AlarmEvent.kind`", "Action"], [
 ["1", "1", "`raised`", "Open an incident, send SMS"],
 ["1", "0", "`acked`", "Ignored: one-way"],
 ["0", "any", "`normalized`", "Close, send Normalise SMS"]], [15, 22, 28, 35])}
<h3>Result: `AlarmEvent` (frozen dataclass)</h3>{pre("Parsed from the line above", 'AlarmEvent(tag="rH6", message="H6 Hi Alarm DC lama",' + chr(10) + '  value="71.672772", active=True, ack_pending=True,' + chr(10) + '  raised_at=2026-10-29 13:22:43.694+07:00,' + chr(10) + '  normalized_at=None)   # kind == "raised"')}
<h3>Line rejected, returns `None`, read continues</h3>{bullets(["Fewer than 23 fields, or field 0 isn't digits (the `Alarm Summary` header, blank lines).","Date or time can't be parsed, or there is no raise date."])}</div></div>""",
"MConex appends a new line for every state change. A raise and its normalize are two lines with the same raise time.")

slide(SEC_PARSE, "Parsing the alarm file: reading safely", f"""
<div class="cols c2"><div><h3>`read_new(path, offset)`, step by step</h3>
<ol class="steps">
<li>Read the first 2 bytes. `FF FE` means UTF-16 LE, otherwise UTF-8.</li>
<li>If the file is now shorter than the offset, it was replaced: start from 0.</li>
<li>Seek to the offset and read everything new.</li>
<li>Find the last complete newline (`0A 00` in UTF-16). Text after it is a half-written line, left for the next call.</li>
<li>UTF-16 only: step back until the cut is on a 2-byte boundary.</li>
<li>Decode with `errors="replace"`, remove the BOM, split into lines.</li>
<li>`parse_line()` each one, and drop the `None` results.</li>
<li>Return the events and the new offset.</li></ol>
<h3>`watch_once()`: which files</h3>{bullets([
 "Checks **yesterday's and today's** file, so an alarm written just before midnight is still read.",
 "No saved position for yesterday: skipped, so history isn't replayed.",
 "No saved position for today: starts at the end only on the first read after process start, otherwise from 0."])}</div>
<div><h3>Why this is safe</h3>{table(["Situation", "What protects it"], [
 ["MConex is mid-write", "Only complete lines are consumed"],
 ["Crash after reading", "`s.commit()` stores events and offset together. A crash re-reads the same lines"],
 ["Line read twice", "Lookup on tag, message, raised_at, plus a database `UNIQUE` constraint"],
 ["File replaced or truncated", "Offset resets to 0, and the dedup prevents a second SMS"],
 ["Corrupt bytes", "`errors=\"replace\"` keeps the read going"],
 ["Different encodings", "BOM check handles Windows and Linux files"],
 ["Different time zones", "Each line carries its own offset; everything is stored as UTC"],
 ["Normalize with no raise seen", "Ignored"]], [36, 64])}
{note("The gateway opens the alarm files read-only, and never locks or changes them.")}
<h3>Time handling</h3>{pre("Bias to UTC", 'bias = int(f[22])            # -420' + chr(10) + 'tz = timezone(timedelta(minutes=-bias))   # UTC+7' + chr(10) + '# stored: UTC.  displayed and in SMS: settings.site_tz')}</div></div>""",
"The reader must cope with a file another program is writing, and a process that can die at any moment.")

tagl = "#3|rT2|0|2| |Temp Sensor Server Room 2|1|0| |\n#Alarm\n<[0]>|3|1|1|0.000000|0.000000| | | | | |2|2|0|1|0|T2 Hi Alarm DC lama|a|27.000000|4|0|1|0|T2 Lo Alarm DC lama|a|17.000000|"
slide(SEC_PARSE, "Parsing the MConex project: alarm definitions", pre("Database\\tagl.txt: layout verified on DJP, MConex 2020", tagl, "553 alarms at DJP") + f"""
<div class="cols c2"><div><h3>`mconex_project.parse(text)`</h3>{table(["Line starts with", "Means", "Reads"], [
 ["`#` + digit", "A new tag", "Name (field 1), array size (2), description (5)"],
 ["`#` + word", "A section starts", "Remembers the section name"],
 ["`<[` in `#Alarm`", "Alarm line", "Field 11 = alarm count, then 7 fields per alarm"]], [22, 26, 52])}
<h3>The 7 fields of each alarm</h3>
{pre("From field 12 onward", "type | priority | group | ? | message | selection | limit" + chr(10) + "type: 1 HiHi, 2 Hi, 4 Lo, 8 LoLo, 16 Rate, 32 Dev+, 64 Dev-")}
{note("Array tags are named `tag[i]`. DJP has none, so this path is unverified on real data. Each `AlarmDef` holds only tag, message and description.")}</div>
<div><h3>`POST /rules/import`: Sync from MConex project</h3>{table(["Case", "Action"], [
 ["In project, not in the database", "Add a rule with **no groups** (texts nobody yet), `in_project = true`"],
 ["In both", "Keep groups. Only the description follows the project"],
 ["In database, not in project", "`in_project = false`: flagged, **never deleted automatically**"],
 ["Tag-wide rule (`message` null)", "`in_project` is true while the tag still exists"],
 ["User presses Delete gone", "`POST /rules/delete-gone` deletes only the flagged rules"]], [38, 62])}
{note("Sync is safe to repeat. It never removes the group assignments people made.")}</div></div>""",
"Sync fills the alarm list, so people choose recipients instead of typing 553 alarm names.")

slide(SEC_LOGIC, "Engine: every alarm event, `process_events()`", DECIDE + f"""<div class="cols c3"><div><h3>Rules that matter</h3>{bullets(["The rule is chosen once, when the alarm is raised, and stored on the incident.","A disabled rule, or one with no groups, doesn't count."])}</div>
<div><h3>Not in this flow</h3>{bullets(["`acked` lines are ignored: the gateway is one-way.","Unrouted alarms close without an SMS when they normalize."])}</div>
<div><h3>Same logic, three doors</h3>{bullets(["The watcher calls it for real lines.","`POST /test-alarm` calls it with a fake event, and the SMS is **really sent**.","`cli simulate` appends a test line to the file."])}</div></div>""", "The core decision logic in `engine.py`. Incidents are created first, then notified as a batch, so the flood check sees the whole read.")

slide(SEC_LOGIC, "Incident lifecycle and routing", f"""
<div class="cols c2"><div>{STATES}
{table(["Field", "Set when"], [
 ["`last_notified_at`", "Alarm or repeat SMS queued"],
 ["`next_action_at`", "`schedule()`: last_notified + interval; null if repeat is off, or the max is reached"],
 ["`repeats_sent`", "+1 for each repeat, stops at `repeat_max`"]], [32, 68])}</div>
<div><h3>`match_rule(tag, message)`</h3><ol class="steps">
<li>Select enabled rules with this tag, where message is equal or null.</li>
<li>Drop rules with no groups.</li>
<li>An exact-message rule beats a tag-wide rule.</li>
<li>None left: the incident is `unrouted`.</li></ol>
<h3>Who gets the SMS: `rule_phones()`</h3>{pre("Flatten, active only, no duplicates", "rule → groups → members where active = true → phone" + chr(10) + "a person in two groups gets one SMS")}
<h3>Phone format: `normalize_phone()`</h3>{table(["Input", "Stored"], [["`0812-3456 7890`", "`+6281234567890`"], ["`6281234567890`", "`+6281234567890`"], ["`12345` or letters", "Rejected: must be `+` and 8 to 15 digits"]], [45, 55])}
<h3>SMS text: `fill()` and `check_template()`</h3>
{bullets(["Placeholders: `{time} {site} {tag} {message} {value} {id}`.","Unknown placeholders are refused on Save, so a template can't fail on a live alarm.","`{value}`: `28.000000` is shown as `28`. Normalise uses the value at normalize time."])}</div></div>""",
"Three incident states. Routing goes from rule to groups to active contacts, and is evaluated when the alarm is raised.")

slide(SEC_LOGIC, "Flood guard and repeat", f"""
<div class="cols c2"><div><h3>Flood guard: `notify()`</h3>
{table(["New routed alarms in one read", "Result"], [["10 or fewer", "One SMS per alarm, per phone, linked to its incident"], ["More than 10 (`flood_threshold`)", "One summary SMS per phone, up to 300 characters, not linked to an incident"]], [46, 54])}
{pre("Summary SMS", "05/11/2026 13:55 (DJP)" + chr(10) + "15 alarms raised: T1 Hi Alarm; T2 Hi Alarm; UPS On Battery; ...")}
<h3>Measured on 5 Nov (temporary database, 3 phones)</h3>{table(["Scenario", "SMS queued"], [
 ["15 alarms raised in one read", "**3** (one summary per phone)"],
 ["Those 15 clear in one read", "**45** (no summary for clears)"],
 ["10 alarms per read, 3 reads", "**90** (never over the threshold)"]], [62, 38])}
{note("The guard is per read and covers raises and repeats only. See Known gaps.", "warn")}</div>
<div><h3>Repeat: `engine.tick()`, every 10 s</h3><ol class="steps">
<li>Select open incidents where `next_action_at &lt;= now`.</li>
<li>Keep those with an enabled rule, repeat on and `repeats_sent &lt; repeat_max`.</li>
<li>`notify()` them. The flood guard applies here too.</li>
<li>Add 1 to `repeats_sent`, then `schedule()` the next one, or clear it.</li></ol>
{table(["Setting", "Default", "Allowed", "Effect"], [
 ["`repeat_enabled`", "off", "on, off", "Global switch"],
 ["`repeat_interval_min`", "10", "1 to 30", "Minutes between SMS"],
 ["`repeat_max`", "3", "1 to 20", "Repeats per alarm"]], [38, 14, 16, 32])}
{bullets(["Applies to alarms raised after it's switched on.","Stops as soon as the alarm returns to normal: `next_action_at` is cleared.","A repeat uses the same alarm text and raise-time value."])}</div></div>""",
"Two rules that control how many SMS people receive.")

slide(SEC_LOGIC, "Sending and retry: `send_once()`", f"""
<div class="cols c2"><div>{SENDFLOW}</div><div>{MSGSTATE}
{bullets(["**Lock rule:** the transaction ends before any HTTP call, so a slow router never blocks the watcher from recording alarms.",
 "**One commit per message:** a crash resends at most the one SMS in flight.",
 "**Retry button:** `POST /messages/{id}/retry` sets `queued`, `attempts = 0`.",
 "**Router timeout:** 15 s per HTTP step (70 s for the USSD credit check)."])}</div></div>
<h3>Retry schedule: `BACKOFF_S` and `max_send_attempts = 6`</h3>{BACKOFF}""",
"Messages wait in the database until the router accepts them. A failed send backs off and retries by itself.")

slide(SEC_DB, "ERD: nine tables", ERD, "SQLite, one file. `messages.phone` is a copy, not a link, so history survives when a contact is deleted.")

slide(SEC_DB, "Schema: configuration tables", f"""
<div class="cols c2"><div><h3>contacts: the people</h3>{table(["Column", "Type", "Rule"], [["id", "int", "PK"], ["name", "varchar(100)", "Required"], ["phone", "varchar(20)", "**UNIQUE**, E.164, from `normalize_phone()`"], ["active", "bool", "Default true; false = skipped, kept in groups"]], [20, 26, 54])}
<h3>groups: named lists</h3>{table(["Column", "Type", "Rule"], [["id", "int", "PK"], ["name", "varchar(100)", "**UNIQUE**"], ["description", "varchar(255)", "Default empty"]], [20, 26, 54])}
<h3>group_members: contact ↔ group (N:M)</h3>{table(["Column", "Type", "Rule"], [["group_id", "FK groups.id", "PK, ON DELETE CASCADE"], ["contact_id", "FK contacts.id", "PK, ON DELETE CASCADE"]], [20, 26, 54])}</div>
<div><h3>rules: one alarm, or one tag</h3>{table(["Column", "Type", "Rule"], [["id", "int", "PK"], ["tag", "varchar(255)", "**INDEX**. MConex tag"], ["message", "varchar(255)", "Null = any message of this tag"], ["description", "varchar(255)", "From the tag database, or typed"], ["enabled", "bool", "Default true"], ["in_project", "bool, null", "Set by Sync. False = no longer in MConex"]], [20, 26, 54])}
<h3>rule_groups: rule ↔ group (N:M)</h3>{table(["Column", "Type", "Rule"], [["rule_id", "FK rules.id", "PK, ON DELETE CASCADE"], ["group_id", "FK groups.id", "PK, ON DELETE CASCADE"]], [20, 26, 54])}
<h3>users: console login</h3>{table(["Column", "Type", "Rule"], [["id", "int", "PK"], ["username", "varchar(50)", "**UNIQUE**"], ["password_hash", "varchar(255)", "argon2"]], [27, 25, 48])}</div></div>""",
"Who gets told about what. People edit these tables in the console; the engine only reads them.")

slide(SEC_DB, "Schema: operational tables", f"""
<div class="cols c2"><div><h3>incidents: every alarm occurrence</h3>{table(["Column", "Type", "Rule"], [
 ["id", "int", "PK. Shown as `#n`, `{id}` in SMS"], ["rule_id", "FK rules.id, null", "ON DELETE SET NULL. Null when unrouted"],
 ["tag, message", "varchar(255)", "Copied from the line. **UNIQUE with raised_at**"], ["value", "varchar(50)", "Value at raise"],
 ["raised_at", "UTC", "From the file"], ["state", "varchar(10)", "**INDEX**. open, closed, unrouted"],
 ["normalized_at", "UTC, null", "From the file"], ["repeats_sent", "int", "Default 0"],
 ["last_notified_at", "UTC, null", "Set by `notify()`"], ["next_action_at", "UTC, null", "**INDEX**. Next repeat"], ["created_at", "UTC", "When we saw it"]], [26, 24, 50])}</div>
<div><h3>messages: the SMS queue and history</h3>{table(["Column", "Type", "Rule"], [
 ["id", "int", "PK, send order"], ["incident_id", "FK incidents.id, null", "ON DELETE SET NULL. Null: summary, test"],
 ["phone", "varchar(20)", "Copied, no FK"], ["body", "text", "Final rendered text"],
 ["status", "varchar(10)", "**INDEX**. queued, sent, failed"], ["attempts", "int", "Failed tries"],
 ["next_attempt_at", "UTC, null", "Back-off time"], ["error", "text, null", "Router error, first 500 characters"],
 ["created_at, sent_at", "UTC", "Queued, sent"]], [26, 24, 50])}
<h3>file_offsets: reading position</h3>{table(["Column", "Type", "Rule"], [["file_name", "varchar(50)", "PK, e.g. `al261105.alh`"], ["byte_offset", "int", "Next byte to read"], ["updated_at", "UTC", "On each change"]], [26, 24, 50])}
{note("**`UtcDateTime` column type:** stores UTC and refuses a time with no zone, because SQLite would drop it silently. No row is ever purged, so these tables only grow.")}</div></div>""",
"What happened. Written by the threads, and kept as history.")

slide(SEC_DB, "Database flow: who touches which table", table(
 ["Function or route", "contacts", "groups", "members", "rules", "rule_groups", "incidents", "messages", "file_offsets", "users"], [
 ["`watch_once()` watcher", "", "", "", "", "", "", "", "R W", ""],
 ["`process_events()` engine", "R", "R", "R", "R", "R", "R W", "W", "", ""],
 ["`engine.tick()` repeat", "R", "R", "R", "R", "R", "R W", "W", "", ""],
 ["`send_once()` sender", "", "", "", "", "", "", "R W", "", ""],
 ["`POST /test-alarm`", "R", "R", "R", "R", "R", "R W", "W", "", ""],
 ["`POST /settings/test-sms`", "", "", "", "", "", "", "W", "", ""],
 ["`POST /messages/{id}/retry`", "", "", "", "", "", "", "W", "", ""],
 ["`POST /rules/import`, delete-gone", "", "", "", "R W", "W", "", "", "", ""],
 ["`POST /rules`, `/rules/{id}`", "", "R", "", "R W", "W", "", "", "", ""],
 ["`POST /alarm-groups`", "", "R", "", "R", "W", "", "", "", ""],
 ["`POST /contacts...`", "R W", "", "W", "", "", "", "", "", ""],
 ["`POST /groups...`", "R", "R W", "W", "", "W", "", "", "", ""],
 ["`GET /`, `/incidents`, `/messages`", "", "", "", "R", "", "R", "R", "", ""],
 ["`GET` Excel, PDF report", "", "", "", "R", "", "R", "R", "", ""],
 ["`POST /login`, `/account/password`", "", "", "", "", "", "", "", "", "R W"],
 ["`ensure_default_admin()` startup", "", "", "", "", "", "", "", "", "R W"]],
 [25, 8, 7, 8, 7, 10, 9, 9, 11, 6], "matrix") + f"""
<div class="cols c3" style="margin-top:10px"><div><h3>Delete rules</h3>{table(["Delete", "Effect"], [["Contact", "Removed from groups"], ["Group", "Removed from rules"], ["Rule", "Links removed; incidents stay with `rule_id` null"], ["Incident", "Not possible in the console"]], [28, 72])}</div>
<div><h3>Copied on purpose</h3>{bullets(["`incidents.tag, message`: still correct after a rule changes.","`messages.phone, body`: exactly what was sent, even if the contact is gone."])}</div>
<div><h3>Read paths</h3>{bullets(["`status` and `next_attempt_at`: what the sender selects.","`state` and `next_action_at`: what tick selects.","Lists show at most 300 rows; exports have no limit."])}</div></div>""",
"R = read, W = write. Threads write only incidents, messages and offsets; people write the configuration.")

slide(SEC_DB, "Transactions and durability", f"""
<div class="cols c2"><div><h3>Connection settings: `db.py`</h3>{table(["Setting", "Why"], [
 ["`journal_mode = WAL`", "Crash-safe, with fast commits. Creates `smsgw.db-wal` and `-shm`"],
 ["`synchronous = FULL`", "A committed `sent` survives a power cut, so that SMS isn't sent again"],
 ["`foreign_keys = ON`", "Off by default in SQLite. The delete rules depend on it"],
 ["`BEGIN IMMEDIATE`", "Takes the write lock up front. Otherwise a read followed by a write fails instantly when another thread wrote in between"],
 ["Busy timeout 30 s", "Threads queue for the lock instead of failing"]], [34, 66])}
{note("**Rule in code:** never hold a transaction open over slow work. `send_once()` commits before each HTTP call.")}
<h3>Schema changes</h3>{bullets(["`create_all()` only adds missing tables. Changing an existing table needs a manual step until Alembic is added.","`config.json` isn't in the database; back it up with it."])}</div>
<div><h3>Commit boundaries, and what a crash means</h3>{table(["Flow", "Commits together", "Crash at the worst moment"], [
 ["Watcher", "Events, incidents, SMS and offset", "Nothing committed: lines are re-read, no loss, no duplicate"],
 ["Tick", "Repeat SMS, counters, next time", "Runs again on the next tick"],
 ["Sender before HTTP", "Nothing held", "SMS stays queued"],
 ["Sender after HTTP", "One message's status", "**Between send and commit: that one SMS is sent again**"],
 ["Sync from MConex", "All rule changes", "All or nothing"],
 ["Save assignments", "All shown rows", "All or nothing"]], [24, 34, 42])}
<h3>Backup and restore</h3>{bullets(["**Not automatic.** Stop the gateway, copy `smsgw.db*` and `config.json`, start it again.","On restore, delete the old `-wal` and `-shm` files first."])}</div></div>""",
"Three threads and the web server all write to one file. These settings make that safe.")

slide(SEC_HTTP, "HTTP console: how a request works", LIFECYCLE + f"""
<div class="cols c2"><div><h3>Conventions</h3>{table(["Item", "Rule"], [
 ["Methods", "**GET and POST only.** No PATCH, PUT or DELETE: updates and deletes are POST form actions"],
 ["Requests", "`application/x-www-form-urlencoded` from HTML forms"],
 ["Writes", "Respond `303 See Other` to a page, so a reload can't repeat the action"],
 ["Result messages", "Sent in the redirect: `?msg=...`, plus `&err=1` for errors"],
 ["Auth", "`Depends(user)`. No session gives `303 Location: /login`"],
 ["No login needed", "`/login`, `/healthz`, `/static/*`"],
 ["Live update", "Monitoring pages poll `/api/changes` every 2 s and re-render when it changes"]], [24, 76])}</div>
<div><h3>Headers</h3>{pre("Request, signed in", "POST /settings/test-sms HTTP/1.1" + chr(10) + "Host: 192.168.55.20:8000" + chr(10) + "Content-Type: application/x-www-form-urlencoded" + chr(10) + "Cookie: session=eyJ1c2VyIjoiYWRtaW4i...signature" + chr(10) + chr(10) + "phone=081234567890&text=Test+from+SMS+gateway")}
{pre("Response", "HTTP/1.1 303 See Other" + chr(10) + "Location: /messages?msg=Test%20SMS%20queued" + chr(10) + "Set-Cookie: session=...; path=/; Max-Age=43200; httponly; samesite=strict")}
{note("The session is a signed cookie holding `user` and `default_pw`. There's no session table. HTTP only, on the LAN.")}</div></div>""",
"A classic server-rendered app. There is no JavaScript front-end framework and no JSON API to maintain.")

slide(SEC_HTTP, "Routes: pages and machine endpoints", f"""
<div class="cols c2"><div><h3>Pages (`GET`, login required)</h3>{table(["Path", "Query", "Template and purpose"], [
 ["`/`", "", "`dashboard`: counters, active alarms, system, recent SMS"],
 ["`/incidents`", "`state, from, to`", "`incidents`: list, 300 rows"],
 ["`/incidents/{id}`", "", "`incident`: details and SMS history"],
 ["`/messages`", "`status, from, to`", "`messages`: list, 300 rows, Retry"],
 ["`/messages/inbox`", "`from, to`", "`messages_inbox`: live from the SIM"],
 ["`/alarm-groups`", "`q`", "`alarm_groups`: alarm × group grid"],
 ["`/rules`", "`tag, message`", "`rules`: rules that have groups"],
 ["`/people`", "", "`people`: contacts and groups"],
 ["`/settings`", "", "`settings`: all settings, tests"]], [33, 18, 49])}
<h3>Public</h3>{table(["Path", "Returns"], [["`GET /login`", "Login page"], ["`POST /login`", "303 to `/`, or back with an error"], ["`GET /healthz`", "JSON. 200 when OK, 503 when not"], ["`GET /static/*`", "CSS and fonts"]], [34, 66])}</div>
<div><h3>Downloads and data (`GET`, login required)</h3>{table(["Path", "Content-Type", "Filename"], [
 ["`/incidents/export`", "`...spreadsheetml.sheet`", "`incidents-YYYYMMDD.xlsx`"],
 ["`/incidents/{id}/report.pdf`", "`application/pdf`", "`incident-{id}.pdf`"],
 ["`/api/changes`", "`application/json`", "Fingerprint"],
 ["`/settings/browse?path=`", "`application/json`", "Folder names"]], [44, 29, 27])}
{pre("GET /healthz → 200, or 503 when not ok", '''{"alarm_dir_ok": true, "watcher_lag_s": 0.4,
 "router": {"sim": "Inserted", "state": "Connected",
   "netstate": "Registered, home", "registered": true,
   "operator": "Telkomsel", "network": "4G (LTE)",
   "signal_dbm": -71, "rsrp_dbm": -98},
 "errors": {}, "queued": 0, "failed": 0, "ok": true}''')}
{pre("ok is true only when", "alarm folder exists  AND  watcher read within 60 s" + chr(10) + "AND no loop or router error  AND  modem registered")}
{pre("GET /settings/browse?path=C:\\Users", '''{"path": "C:\\\\Users", "parent": "C:\\\\", "project": false, "error": null,
 "folders": [{"name": "Public", "path": "C:\\\\Users\\\\Public", "project": false}]}''')}</div></div>""",
"15 GET routes. The only JSON endpoints are health, the live-update fingerprint and the folder picker.")

slide(SEC_HTTP, "Routes: actions (`POST`), all form-encoded", table(["Path", "Form fields", "Does", "Success → redirect", "Failure message"], [
 ["`/login`", "`username, password`", "Verify argon2, set session", "`/`", "Wrong username or password"],
 ["`/logout`", "", "Clear session", "`/login`", ""],
 ["`/contacts`", "`name, phone`", "Normalize, insert", "`/people`", "Invalid phone; already exists"],
 ["`/contacts/{id}/toggle`, `/delete`", "", "Flip active, or delete", "`/people`", ""],
 ["`/groups`", "`name, description`", "Insert", "`/people`", "Already exists"],
 ["`/groups/{id}/delete`", "", "Delete group", "`/people`", ""],
 ["`/groups/{id}/members`", "`contact_id`", "Add member", "`/people`", ""],
 ["`/groups/{id}/members/{cid}/delete`", "", "Remove member", "`/people`", ""],
 ["`/rules`", "`tag, message, description, group_ids[]`", "Create rule", "`/rules`", ""],
 ["`/rules/{id}`", "same + `enabled`", "Update rule", "`/rules`", "Not found"],
 ["`/rules/{id}/delete`", "", "Delete rule", "`/rules`", ""],
 ["`/rules/import`", "", "Sync from MConex", "`/alarm-groups`", "Folder not set; can't read file"],
 ["`/rules/delete-gone`", "", "Delete flagged rules", "`/alarm-groups`", ""],
 ["`/alarm-groups`", "`shown[], cell[] (rule:group), q`", "Save the grid", "`/alarm-groups`", ""],
 ["`/messages/{id}/retry`", "", "Failed → queued, attempts 0", "`/messages`", ""],
 ["`/messages/inbox/delete`", "`key[], from, to`", "Delete from the SIM, verify", "`/messages/inbox`", "No longer on SIM; router kept n; router error"],
 ["`/settings`", "All settings fields", "Validate, save, reload router", "`/settings`", "Not saved: reason"],
 ["`/settings/test-sms`", "`phone, text`", "Queue an SMS, wake sender", "`/messages`", "Invalid phone"],
 ["`/settings/sim-credit`", "", "USSD `balance_ussd`", "`/settings`", "Router error; no reply"],
 ["`/test-alarm`", "`alarm (tag|message), action, value`", "Fake event into the real engine", "`/incidents`", "No active alarm to clear"],
 ["`/account/password`", "`current, new, new2`", "Check, hash, save", "`/settings`", "Wrong current; under 8; default"]],
 [28, 19, 19, 14, 20], "dense"),
"22 actions. All need a session except login. Every success and failure is a 303 redirect with a message on the next page.")

slide(SEC_ROUTER, "Router API: sequence", ROUTERSEQ + table(["Router's answer", "`_call()` does", "Result in the gateway"], [
 ["`200`, `success: true`", "Returns the body", "SMS marked `sent`"],
 ["`401` on the first try", "Clears the token, logs in, repeats once", "Usually `sent`; no visible effect"],
 ["`success: false`", "Raises `RouterError`: Router refused + reason", "Retry with back-off, reason on Messages"],
 ["Connection error or timeout", "Wraps `httpx.HTTPError` as `RouterError`: Router not reachable", "Retry with back-off"],
 ["Not JSON", "**Not wrapped:** `ValueError` escapes", "**Gap:** the sender loop stops on this SMS. See Known gaps"]], [26, 42, 32]) + note("Verified on RUT240 firmware RUT2_R_00.07.06.15, modem EC25-EC. Client timeout 15 s. TLS verification is off by default because the router has a self-signed certificate (`rut_verify_tls`)."),
"HTTPS and JSON to the router. The gateway's knowledge ends when the router says `success`.")

slide(SEC_ROUTER, "Router API: payloads", f"""
<div class="cols c3"><div>
{pre("Log in", 'POST /api/login' + chr(10) + 'Content-Type: application/json' + chr(10) + chr(10) + '{"username":"USER","password":"PASS"}', "captured")}
{pre("200", '{"success":true,"data":{"username":"***",' + chr(10) + ' "token":"***","expires":299}}', "captured")}
{pre("Send SMS", 'POST /api/messages/actions/send' + chr(10) + 'Authorization: Bearer ***' + chr(10) + 'Content-Type: application/json' + chr(10) + chr(10) + '{"data":{"number":"+6281234567890",' + chr(10) + ' "message":"04/11/2026 09:47 (DJP)\\nT2 Lo' + chr(10) + ' Alarm DC lama > Alarm\\nValue: 16",' + chr(10) + ' "modem":"1-1"}}', "captured shape")}
{pre("200", '{"success":true,"data":{"sms_used":1}}' + chr(10) + '# the gateway reads only "success"', "test data")}
</div><div>
{pre("Modem status", 'GET /api/modems/status' + chr(10) + 'Authorization: Bearer ***' + chr(10) + chr(10) + '{"data":[{"id":"1-1","model":"EC25-EC",' + chr(10) + ' "pinstate":"Inserted",' + chr(10) + ' "netstate":"Registered, home",' + chr(10) + ' "state":"Connected","oper":"Telkomsel",' + chr(10) + ' "conntype":"4G (LTE)","signal":-87,' + chr(10) + ' "rsrp":-118,"sinr":0}]}', "captured, shortened")}
{pre("SIM credit (timeout 70 s)", 'POST /api/modems/1-1/actions/send_ussd' + chr(10) + chr(10) + '{"data":{"ussd":"*888#"}}' + chr(10) + chr(10) + '200 → data.response is the operator text', "fields the code uses")}
{pre("Errors", '401 {"success":false,"errors":[{' + chr(10) + ' "source":"Authorization","code":123,' + chr(10) + ' "error":"Expired bearer token"}]}' + chr(10) + chr(10) + 'wrong login: code 120, "Login failed"', "captured")}
</div><div>
{pre("Inbox (read live)", 'GET /api/messages/status' + chr(10) + 'GET /api/messages/storage/status' + chr(10) + chr(10) + 'message: id, modem_id, date, sender,' + chr(10) + '         message, status' + chr(10) + 'date: "Wed Nov 04 09:47:00 2026"' + chr(10) + 'storage: modem_id, used, total', "fields the code uses")}
{pre("Delete from SIM", 'POST /api/messages/actions/remove_messages' + chr(10) + chr(10) + '{"data":{"modem_id":"1-1","sms_id":[3,5]}}', "fields the code uses")}
{table(["Router call", "Client method"], [["login", "`_login()`"], ["any call, 401 → re-login once", "`_call()`"], ["send", "`send()`"], ["send_ussd", "`ussd()`"], ["status + storage", "`inbox()`"], ["remove_messages", "`remove_messages()`"], ["modems/status", "`status()`"]], [46, 54])}
{note("Inbox items get a key `id|date|sender`, because the router reuses ids. Delete only touches what the page showed.")}
</div></div>""", "Seven calls. Credentials are masked. Each box says if it was captured from the real router or read from the code.")

slide(SEC_CODE, "Function map: core logic", f"""
<div class="cols c3 fn"><div><h3>`alarm_file.py`: parse</h3>{table(["Function", "Does"], [
 ["`file_name(day)`", "`alYYMMDD.alh`"], ["`_ts(d, t, tz)`", "Date and time to datetime"], ["`parse_line(line)`", "Line → `AlarmEvent`, or None"],
 ["`read_new(path, offset)`", "New complete lines → events, offset"], ["`end_offset(path)`", "Offset after the last line"], ["`AlarmEvent.kind`", "raised, acked or normalized"]], [58, 42])}
<h3>`mconex_project.py`: alarm list</h3>{table(["Function", "Does"], [["`tag_file(project)`", "Path of `tagl.txt`"], ["`parse(text)`", "Text → `AlarmDef` list"], ["`read_alarm_defs(project)`", "Read, decode, parse"]], [58, 42])}
<h3>`rut240.py`: router client</h3>{table(["Function", "Does"], [["`sms_time(message)`", "Parse router date"], ["`_login()`", "Get a token"], ["`_call(method, path)`", "Auth, 401 retry, errors"], ["`send(number, text)`", "Send one SMS"], ["`ussd(code)`", "Ask operator, 70 s"], ["`inbox()`", "SIM messages, storage"], ["`remove_messages(ids)`", "Delete from SIM"], ["`status()`", "Modem summary"]], [58, 42])}</div>
<div><h3>`engine.py`: decisions</h3>{table(["Function", "Does"], [
 ["`normalize_phone(raw)`", "To E.164, or ValueError"], ["`check_template(t)`", "Allow known placeholders only"], ["`fill(t, inc, at, value)`", "Render SMS text"],
 ["`alarm_text(inc)`", "Alarm SMS"], ["`normal_text(inc, at, v)`", "Normalise SMS"], ["`summary_text(incs)`", "Flood SMS, 300 max"], ["`rule_phones(rule)`", "Active phones, no repeats"],
 ["`queue(s, phones, body...)`", "Insert messages"], ["`match_rule(s, tag, msg)`", "Best usable rule"], ["`schedule(inc)`", "Set next repeat"], ["`notify(s, incs, now)`", "Per alarm, or summary"],
 ["`process_events(s, evs, now)`", "Main decision logic"], ["`tick(s, now)`", "Due repeats"]], [58, 42])}</div>
<div><h3>`workers.py`: threads</h3>{table(["Function", "Does"], [
 ["`watch_once(...)`", "Read files, process, commit"], ["`send_once(...)`", "Send up to 20 due SMS"], ["`Workers.reload_router()`", "New client after Save"],
 ["`_watch()`, `_tick()`, `_send()`", "One cycle each"], ["`_loop(name, ...)`", "Run forever, catch all"], ["`start()`, `shutdown()`", "Start and stop threads"]], [58, 42])}
<h3>`db.py`, `models.py`, `settings.py`</h3>{table(["Function", "Does"], [
 ["`configure_connection()`", "WAL, FK, FULL"], ["`_begin_immediate()`", "Write lock up front"], ["`init_db()`", "Create tables"], ["`Group.phones()`", "Active members' phones"],
 ["`UtcDateTime`", "UTC column type"], ["`Settings`", "Typed config, sources"], ["`Settings.alarm_path`", "Alarm folder"], ["`settings.save(changes)`", "Validate, write, apply"]], [58, 42])}</div></div>""",
"Every function in the alarm path, file by file.")

slide(SEC_CODE, "Function map: web, reports, install", f"""
<div class="cols c3 fn"><div><h3>`web.py`: helpers</h3>{table(["Function", "Does"], [
 ["`_local(ts, fmt)`, `_ago(ts)`", "Time display filters"], ["`db()`", "Session per request"], ["`user(request)`", "Login check"], ["`back(url, msg, error)`", "303 with a message"],
 ["`page(request, name, ...)`", "Render a template"], ["`counts(s, col)`", "Counts per status"], ["`wake_sender(request)`", "Wake the sender"], ["`ensure_default_admin()`", "First admin"],
 ["`health_data(s)`", "Status and `ok`"], ["`_day()`, `_between()`", "Date filters, site zone"], ["`_save_rule(...)`", "Shared rule update"], ["`_router_client(request)`", "Shared or new client"], ["`test_alarm_options(s)`", "Alarms that can text"]], [58, 42])}
{note("All 37 route handlers are on the Routes pages.")}</div>
<div><h3>`reports.py`</h3>{table(["Function", "Does"], [
 ["`incidents_xlsx(incs, sms)`", "Excel. Alarm text is forced to text, never a formula"], ["`incident_pdf(inc, msgs, now)`", "One incident, with SMS history"], ["`_site_time()`, `_pdf_time()`", "Site time zone"], ["`_number(value)`", "Numbers stay numeric"], ["`_p()`", "Escapes alarm text for the PDF"], ["`_footer()`", "PT Cube footer, page number"]], [58, 42])}
<h3>`main.py`, `run.py`, `cli.py`</h3>{table(["Function", "Does"], [
 ["`start_workers(app)`", "Start the threads"], ["`lifespan(app)`", "Init DB, admin, start, stop"], ["`run.serve()`", "Start uvicorn"], ["`run` main block", "Picks the mode from arguments"], ["`cli.main(argv)`", "init-db, create-user, simulate, router-status"]], [58, 42])}</div>
<div><h3>`installer.py`: Windows</h3>{table(["Function", "Does"], [
 ["`main(argv)`", "Route options, ask admin"], ["`install()`", "Stop, check port, copy, set up"], ["`stop()`", "Stop, confirm port is free"], ["`uninstall()`", "Remove task, rule, shortcuts"], ["`open_console(port)`", "Start if needed, open browser"], ["`supervise()`", "Restart loop, logs exits"],
 ["`_stop_gateway()`", "`schtasks /End`, taskkill SYSTEM"], ["`_copy_exe()`", "Atomic replace, retries"], ["`_port()`", "`web_port` from config"], ["`_listening(port)`", "TCP connect test"], ["`_wait_until_free(port)`", "Wait up to 15 s"],
 ["`_powershell(script)`", "Run setup, encoded"], ["`_run(*cmd)`", "Windowless subprocess"], ["`_elevate()`, `_is_admin()`", "UAC"], ["`_box(text)`", "Message box"]], [58, 42])}</div></div>""",
"Everything around the alarm path.")

slide(SEC_CODE, "Configuration", f"""
<div class="cols c2"><div>{note("**Order of precedence:** environment variable > `config.json` (Settings page) > `.env` > default. Applied at once on Save, except the web port.")}
{table(["Key", "Default", "UI", "Meaning"], [
 ["`site_name`", "`DJP`", "yes", "Console name, `{site}` in SMS"], ["`site_tz`", "`Asia/Jakarta`", "yes", "Display and SMS time"],
 ["`project_path`", "empty", "yes", "MConex project folder"], ["`alarm_dir`", "empty", "yes", "Empty = project\\Alarm"], ["`alarm_start_at`", "`end`", "yes", "Skip history on first start"],
 ["`rut_url`", "`https://192.168.1.1`", "yes", "Router address"], ["`rut_user`, `rut_password`", "empty", "yes", "Plain text in `config.json`"], ["`rut_modem`", "`1-1`", "yes", "Modem id"], ["`rut_verify_tls`", "false", "yes", "Self-signed certificate"],
 ["`web_port`", "`8000`", "yes", "Rerun the exe to apply"], ["`web_host`", "`0.0.0.0`", "no", "Listen address"]], [33, 26, 7, 34])}</div>
<div>{table(["Key", "Default", "UI", "Meaning"], [
 ["`alarm_sms`, `normal_sms`", "see page 5", "yes", "SMS templates"], ["`send_on_normal`", "true", "yes", "Send Normalise SMS"],
 ["`repeat_enabled`", "false", "yes", "Global repeat switch"], ["`repeat_interval_min`", "10", "yes", "1 to 30"], ["`repeat_max`", "3", "yes", "1 to 20"],
 ["`flood_threshold`", "10", "no", "More than this = summary"], ["`watch_interval_s`", "1.0", "no", "Watcher"], ["`tick_interval_s`", "10.0", "no", "Tick"], ["`send_interval_s`", "5.0", "no", "Sender"], ["`max_send_attempts`", "6", "no", "Then failed"],
 ["`balance_ussd`", "`*888#`", "no", "Telkomsel credit code"], ["`session_secret`", "random", "no", "Generated at first start"], ["`demo_login`", "empty", "no", "Development only"], ["`run_workers`", "true", "no", "Tests turn it off"]], [38, 17, 7, 38])}
<h3>Files on the server: `C:\\SMSGateway`</h3>{table(["File", "Contents"], [["`sms-gateway.exe`", "The program"], ["`config.json`", "Settings and passwords"], ["`smsgw.db`, `-wal`, `-shm`", "Database"], ["`logs\\gateway.log`", "5 MB, plus 5 old files"]], [40, 60])}</div></div>""",
"All settings live in one typed class. Values are validated before they are written.")

slide(SEC_CODE, "Install and operate on Windows", INSTALL + f"""
<div class="cols c3" style="margin-top:4px"><div><h3>Daily operation</h3>{table(["Action", "How"], [["Open or start", "Desktop shortcut (`--open PORT`). UAC only if stopped"], ["Stop", "Start Menu (`--stop`)"], ["Uninstall", "Start Menu (`--uninstall`), keeps data"], ["Update", "Double-click the new exe"]], [34, 66])}</div>
<div><h3>Observability</h3>{table(["Where", "Shows"], [["Overview", "Feed, router, SIM, queue, loop errors"], ["Messages", "Each SMS, attempts, router error"], ["`/healthz`", "JSON, for an external monitor"], ["`gateway.log`", "All events and tracebacks"]], [40, 60])}</div>
<div><h3>Log levels</h3>{table(["Level", "Examples"], [["INFO", "`incident #2 opened`, `SMS #5 sent`, `unrouted alarm`"], ["WARNING", "`send to +62... failed (2)`, `flood: 15 alarms`"], ["ERROR", "`SMS #5 FAILED`, `sender failed`, `supervisor: server exited`"]], [30, 70])}</div></div>""",
"One exe, no PowerShell for the operator. Needs one Windows permission prompt.")

FAILHEAD = ["Failure", "Detected by", "What the system does", "What the operator sees", "Solution", ""]
FAILW = [17, 16, 22, 17, 22, 6]

slide(SEC_FAIL, "Failures: alarm input", table(FAILHEAD, [
 ["Alarm folder missing or drive lost", "`alarm_dir.is_dir()`", "Keeps checking each second", "Overview red, Degraded, `/healthz` 503", "Settings → Browse. Use a local folder", "OK"],
 ["File can't be opened", "Exception in `_loop()`", "Logs, retries in 1 s, position kept", "`Watcher error` on Overview", "Check permissions, antivirus", "OK"],
 ["Half-written last line", "`read_new()`", "Left for the next read", "Nothing", "None needed", "OK"],
 ["Malformed or foreign line", "`parse_line()` returns None", "Skipped, with no log line", "Nothing", "None needed; add a log if audits need it", "OK"],
 ["Corrupt bytes", "`errors=\"replace\"`", "Read continues, text may be garbled", "Odd characters", "None needed", "OK"],
 ["File replaced or shrinks", "Size below offset", "Re-reads from 0, dedup stops repeats", "Nothing", "None needed", "OK"],
 ["Same alarm logged twice", "Lookup + `UNIQUE`", "Second one skipped", "Nothing", "None needed", "OK"],
 ["Normalize with no raise seen", "`inc is None`", "Ignored", "Nothing", "None needed", "OK"],
 ["No rule, or rule has no groups", "`match_rule()`", "Incident `unrouted`, no SMS", "Unrouted counter", "Tick groups in Alarm groups", "OK"],
 ["Rule's contacts all inactive", "Not detected", "Incident `open`, **zero SMS**", "Looks like a normal open alarm", "Treat as unrouted, or warn", "GAP"],
 ["Wrong bias field", "`ValueError`", "Bias 0: time read as UTC", "Wrong alarm time", "Not seen in real files", "PARTIAL"],
 ["Wrong server clock or zone", "Not detected", "Looks for the wrong day's file", "No alarms", "Runbook check before go-live", "PARTIAL"],
 ["MConex stopped", "Not detected", "Nothing to read", "**Still Operational**", "Add an MConex process check", "GAP"],
 ["Restart across midnight", "Not detected", "`first_run` skips today's earlier lines", "Alarms missing", "Skip history only on a fresh install", "GAP"],
 ["Stopped for 2 days or more", "Not detected", "Only yesterday and today are read", "Days missing", "Read all files since the last position", "GAP"],
 ["`tagl.txt` unreadable", "`OSError`", "Sync stops, nothing changed", "Red message", "Check the folder", "OK"],
], FAILW, "dense"), "`OK` handled and tested, `PARTIAL` limited, `GAP` not handled yet. Gaps were reproduced on 5 Nov with a temporary database, or read from the code.")

slide(SEC_FAIL, "Failures: router and SMS", table(FAILHEAD, [
 ["Router unreachable or timeout", "`httpx.HTTPError` → `RouterError`", "Back off 30 s to 10 min, 6 tries", "Queued, error on Messages", "Check the cable and address", "OK"],
 ["Token expired", "HTTP 401", "Logs in again, repeats once", "Nothing", "None needed", "OK"],
 ["Wrong router password", "`success: false`", "Retries, then failed", "Router error on Overview", "Fix in Settings", "OK"],
 ["Router refuses the SMS", "`success: false`", "Retries, then failed", "Reason on Messages", "Read the error, press Retry", "OK"],
 ["All 6 tries failed", "`attempts >= 6`", "`failed`, log ERROR, stays in the database", "Failed counter, Retry button", "Fix the cause, press Retry", "OK"],
 ["SIM not registered", "`status()` once a minute", "SMS keep retrying", "SIM amber, Degraded, 503", "Check SIM and antenna", "OK"],
 ["Send hangs, modem shows Registered", "15 s timeout", "Retries, then failed. **Seen on 4 Nov at RSRP -118**", "**`/healthz` still ok**", "Fix signal. Include failed in `ok`", "GAP"],
 ["Router sent it, but the reply timed out", "Not detectable", "Retry sends it again: **duplicate SMS**", "Phone gets two", "No idempotency in the API. Fix signal, test", "GAP"],
 ["Router replies non-JSON", "Not caught in sender", "**Queue stops:** first SMS raises each cycle, `attempts` stays 0", "`Sender error`, queued grows", "Wrap as `RouterError` (small fix)", "GAP"],
 ["Same, on SIM credit", "Not caught", "HTTP 500", "Error page", "Same fix", "GAP"],
 ["Crash between send and commit", "On restart", "That one SMS is sent again", "One duplicate", "Accepted: at most one", "PARTIAL"],
 ["USSD gets no reply", "70 s timeout, or empty", "Stops", "Red message in Settings", "Try the SIM in a phone", "OK"],
 ["Inbox can't be read", "`RouterError`, `ValueError`", "Page still opens", "Warning on the page", "Check the router", "OK"],
 ["Delete from SIM fails", "Re-reads the inbox", "Reports exactly how many were kept", "Red message", "Try again", "OK"],
 ["SIM storage 80% full", "`used * 5 >= total * 4`", "Warns", "Inbox warning", "Delete old messages", "OK"],
 ["Sustained alarm burst", "Per-read threshold only", "One SMS each, no summary", "Large queue", "Use a time window", "GAP"],
], FAILW, "dense"), "The biggest risk today is the router's radio link, not the software.")

slide(SEC_FAIL, "Failures: database, process and host", table(FAILHEAD, [
 ["Unexpected error in a thread", "`_loop()` catches `Exception`", "Logs traceback, tries again next cycle", "`name error` on Overview", "Read the log", "OK"],
 ["Server process crashes", "`supervise()`", "Logs exit code, restarts in 15 s", "Short console outage", "Read the log", "OK"],
 ["Damaged database", "`init_db()` raises", "Exit code 3, log line, restart every 15 s (**tested under Wine**)", "Console down, `file is not a database`", "Restore a backup", "OK"],
 ["Damaged `config.json`", "Before logging starts", "**Under Wine: hangs, no log, no restart**", "Console down, empty log", "Catch and log in `run.py`, write the file atomically", "GAP"],
 ["Power cut", "On next start", "WAL recovers; re-read, dedup", "Short gap", "Set BIOS power-on", "OK"],
 ["PC stays off after a power cut", "Nothing can", "Nothing runs", "Console down", "BIOS: Restore on AC power loss", "PARTIAL"],
 ["Reboot", "Task at boot, no login", "Starts by itself", "Short gap", "Not yet tested on real Windows", "PARTIAL"],
 ["Process alive but frozen", "Not detected", "Supervisor sees it as running", "Console down or stale", "Watchdog on `/healthz`", "GAP"],
 ["Database busy over 30 s", "SQLite timeout", "Threads log and retry; a web request gets 500", "Error, then recovers", "Don't open the live file in tools", "OK"],
 ["Disk full", "Write errors", "Threads log and retry; supervisor's log write can't stop it", "Loop errors", "Free space. Add a disk check", "PARTIAL"],
 ["Database grows forever", "Not handled", "No purge", "Slower over years", "Add a retention job", "GAP"],
 ["Disk or PC lost", "Not handled", "No automatic backup", "All history lost", "Scheduled backup", "GAP"],
 ["Schema change", "Not handled", "`create_all` adds new tables only", "Upgrade may fail", "Add Alembic before it's needed", "PARTIAL"],
 ["Bad setting value", "`model_validate`, `ZoneInfo`", "Refused before writing", "Not saved: reason", "Correct it", "OK"],
 ["Bad SMS template", "`check_template()`", "Refused on Save", "Not saved: reason", "Use listed placeholders", "OK"],
], FAILW, "dense"), "SQLite and the commit design handle crashes well. The gaps are around long-term operation.")

slide(SEC_FAIL, "Failures: console and install", f"""
<div class="cols c2"><div><h3>Console: all shown to the user, none lose data</h3>{table(["Input", "Handled by", "User sees"], [
 ["Wrong login", "`hasher.verify`", "Wrong username or password"],
 ["No session, or expired (12 h)", "`user()`", "303 to `/login`"],
 ["Invalid phone", "`normalize_phone()`", "invalid phone number"],
 ["Duplicate phone or group", "`IntegrityError`", "already exists"],
 ["Unknown incident or rule id", "`s.get()` is None", "not found"],
 ["Missing field, or id not a number", "FastAPI", "`422` JSON (not a friendly page)"],
 ["New password short, different or default", "`change_password`", "Specific message"],
 ["Repeat out of range", "`save_settings`", "Not saved: reason"],
 ["Test alarm clear with nothing active", "`test_alarm`", "No active alarm; raise it first"],
 ["MConex folder not set, for Sync", "`import_rules`", "Set the folder first"],
 ["Folder picker can't open a folder", "`browse_folders`", "Message in the dialog"],
 ["Damaged `tagl.txt` encoding", "Not caught", "HTTP 500 page"],
 ["Any other uncaught error", "FastAPI default", "HTTP 500, traceback in log"]], [36, 34, 30])}</div>
<div><h3>Install, stop and shortcut</h3>{table(["Failure", "What happens", "Solution"], [
 ["UAC answered No", "Message box, nothing changed", "Try again, answer Yes"],
 ["Port used by another program", "Stops before changing anything, names the port", "Close it, or set `web_port`. `remove-old-sms-gateway.bat` does this"],
 ["Old exe still locked", "Retries the copy for 10 s, keeps the old exe if it fails", "Run again"],
 ["A setup step refused", "Message box with Windows' error", "Read it, run again"],
 ["SmartScreen or Defender", "Windows blocks the unsigned exe", "Run anyway, or add an exclusion. Later: code signing"],
 ["Gateway doesn't start from shortcut", "Waits 90 s, then message box", "Read `gateway.log`"],
 ["Stop doesn't free the port", "Message box", "Restart the server"],
 ["Corrupt log folder or locked log", "`supervise()` ignores the write error", "Restart continues"]], [32, 36, 32])}
{note("**Important:** none of the install paths have run on real Windows yet. Wine covers the server, the shortcut's open step and the copy step only.", "warn")}
{note("The Excel export forces alarm text to be text, and the PDF escapes it, so alarm content can't run as a formula or markup.")}</div></div>""",
"Input errors become a clear message on the next page.")

slide(SEC_STATUS, "Known gaps and recommended fixes", table(["", "Gap", "Impact", "Fix", "Size", "Status"], [
 ["P1", "Router replies non-JSON", "One bad reply stalls the whole SMS queue until the router recovers", "Treat as `RouterError` in `_call()` and `_login()`", "Small", "Reproduced"],
 ["P1", "Damaged `config.json` at startup", "Server hangs with no log and no restart", "Catch errors in `run.py`, log, exit; atomic write in `save()`", "Small", "Under Wine"],
 ["P1", "`/healthz` ignores failed sends", "Status says OK while no SMS gets out", "Include recent failures in `ok`", "Small", "Seen 4 Nov"],
 ["P1", "MConex stopped isn't detected", "Operational shown while alarms are not being produced", "Check the MConex process (name needed from the server)", "Small", "By design"],
 ["P1", "Restart across midnight skips the morning", "Alarms missed with no warning", "Skip history only when no offsets exist", "Small", "Reproduced"],
 ["P1", "Duplicate SMS after a timeout", "Phone gets the same alarm more than once", "Fix signal; measure real send time; tune timeout", "Test", "Risk"],
 ["P2", "Flood guard misses clears and bursts", "15 clears on 3 phones = 45 SMS", "Summarize clears; threshold over a time window", "Medium", "Reproduced"],
 ["P2", "Rule with only inactive contacts", "Open alarm, nobody texted, no warning", "Mark unrouted or warn", "Small", "Reproduced"],
 ["P2", "Outage of 2 days or more", "Files in the middle are never read", "Read all files since the last position", "Small", "From code"],
 ["P2", "Frozen process", "Supervisor can't see it", "Watchdog polling `/healthz`", "Medium", "From code"],
 ["P2", "No automatic backup", "Hardware loss means all history lost", "Nightly `VACUUM INTO`, to another disk", "Small", "From code"],
 ["P3", "No retention", "Database grows", "Purge rule, after the policy is agreed", "Small", "From code"],
 ["P3", "Alembic", "Next schema change is manual", "Add before the first table change", "Small", "From code"],
 ["P3", "No self-alert", "Failure only visible if someone looks", "External monitor on `/healthz`", "Medium", "Decision"]],
 [5, 23, 27, 26, 7, 12], "dense"), "All found by testing or reading the code on 5 Nov 2026. None are fixed yet. P1 items are small and should go before go-live.")

slide(SEC_STATUS, "Security", f"""
<div class="cols c2"><div><h3>In place</h3>{table(["Area", "Implementation"], [
 ["Console passwords", "argon2 hash. Default password shows a banner until changed, and can't be chosen again"],
 ["Sessions", "Signed cookie, random secret per install, HttpOnly, SameSite=Strict, 12 h"],
 ["SQL", "All through SQLAlchemy with bound parameters"],
 ["HTML output", "Jinja2 auto-escaping"],
 ["Report output", "Excel cells forced to text; PDF text escaped"],
 ["Alarm files", "Read only"],
 ["USSD", "Fixed code from settings, never user input, because other codes can spend credit"],
 ["Folder picker", "Folder names only, never files"],
 ["Server files", "Installer restricts `C:\\SMSGateway` to SYSTEM and Administrators (not yet run on real Windows)"]], [26, 74])}</div>
<div><h3>Known limits, for a decision</h3>{table(["Limit", "Risk", "Mitigation or option"], [
 ["Console is HTTP", "LAN traffic readable, including the password", "LAN only. Option: TLS reverse proxy"],
 ["One role", "Every user is an admin", "One user today"],
 ["No login rate limit", "Password guessing on the LAN", "Strong password. Option: add a limit"],
 ["No CSRF tokens", "Forged form posts", "SameSite=Strict"],
 ["Router TLS not verified", "LAN spoofing of the router", "Direct cable to the router"],
 ["Router password in plain text", "Readable with admin rights", "Folder permissions"],
 ["`/healthz` has no login", "Shows signal, operator, error text", "Keep on the LAN"],
 ["Open firewall port", "Any LAN host can reach login", "Limit the rule's source addresses"],
 ["Unsigned exe", "SmartScreen warning", "Code-signing certificate"]], [32, 34, 34])}
{note("**Action needed:** the old `password.txt` and the SMB `smsreader` password were shared in chat. Rotate them, and use an SMS-only router user rather than `admin`.", "warn")}</div></div>""",
"Fit for a trusted LAN. Tell us if DJP's security policy needs more.")

slide(SEC_STATUS, "Test and go-live status", f"""
<div class="cols c2"><div><h3>What has been verified</h3>{table(["Check", "Where", "Result"], [
 ["Automated tests: parsing, engine, DB, router client, web, installer", "Linux", "106 pass"],
 ["Real MConex file formats and 553-alarm Sync", "Real DJP samples", "Pass"],
 ["Flood, abrupt kill, backup and restore, on the packaged app", "Linux", "Pass"],
 ["Exe: console, reports, alarm to incident, no terminal", "Wine", "Pass"],
 ["Exe: crash restart, damaged database restart", "Wine", "Pass"],
 ["Exe: damaged `config.json`", "Wine", "**Fails: hangs**"],
 ["PowerShell setup steps", "Syntax only", "No errors"],
 ["One-click install, task, firewall, permissions, shortcuts", "Real Windows", "**Not run**"],
 ["Reboot with no login", "Real Windows", "**Not run**"],
 ["Real SMS on final antenna position", "Real router", "**Not reliable yet**"]], [62, 20, 18])}
<h3>Test suite</h3>{table(["File", "Test functions"], [["`test_web.py`", "48"], ["`test_engine.py`", "15"], ["`test_installer.py`", "12"], ["`test_db.py`, `test_rut240_and_sender.py`", "8 each"], ["`test_alarm_file.py`", "7"]], [75, 25])}</div>
<div><h3>Blocking go-live</h3><ol class="steps">
<li>**SMS signal:** at RSRP about -118, sends hang. Fix the antenna position and test the SIM. Target: registered on 4G, RSRP -100 or better, one test SMS arriving once within seconds.</li>
<li>**First real Windows run.** Install, shortcut, reboot.</li>
<li>**Router connection.** The server must reach the RUT240.</li>
<li>**Port 8000.** The 2012 gateway's XAMPP may hold it. The new gateway can use 8001.</li>
<li>**P1 fixes** from the Known gaps page.</li></ol>
<h3>Then cut over</h3>{bullets(["Enter real contacts and tick groups.","Run the go-live checklist in `docs/DEPLOY-WINDOWS.md`.","Switch off the 2012 gateway only after tests pass. Until then, a real alarm can send two SMS."])}
<h3>Decisions needed</h3>{table(["Question", "From"], [["T2 going HI to LO sends Normalise, then LO, 11 s apart. Keep, hold 15 s, or reword?", "PM"], ["Accept the security limits on a trusted LAN?", "CTO"], ["Retention period, and backup location?", "CTO"], ["Fix P1 before go-live?", "PM, CTO"]], [80, 20])}</div></div>""",
"The software is largely done. The real router link and the first run on real Windows are what's left to prove.")


# ---------------------------------------------------------------- build ----
CSS = f"""
@font-face{{font-family:Plex;font-weight:400;src:url({FONTS}/ibm-plex-sans-400.woff2)}}
@font-face{{font-family:Plex;font-weight:500;src:url({FONTS}/ibm-plex-sans-500.woff2)}}
@font-face{{font-family:Plex;font-weight:600;src:url({FONTS}/ibm-plex-sans-600.woff2)}}
@font-face{{font-family:PlexMono;font-weight:400;src:url({FONTS}/ibm-plex-mono-400.woff2)}}
@font-face{{font-family:PlexMono;font-weight:500;src:url({FONTS}/ibm-plex-mono-500.woff2)}}
@page{{size:297mm 210mm;margin:0}}
*{{box-sizing:border-box}}
html,body{{margin:0;padding:0;background:#fff}}
body{{font:400 12px/1.38 Plex,sans-serif;color:#111;-webkit-print-color-adjust:exact;print-color-adjust:exact}}
.slide{{width:297mm;height:210mm;padding:9mm 12mm 11mm;page-break-after:always;break-after:page;position:relative;overflow:hidden;display:flex;flex-direction:column}}
.head{{border-bottom:1.5px solid #111;padding-bottom:5px;margin-bottom:9px;flex:none}}
.sec{{font:500 9px PlexMono,monospace;text-transform:uppercase;letter-spacing:.09em;color:#6b6b66}}
h2{{font:600 22px/1.15 Plex,sans-serif;letter-spacing:-.012em;margin:2px 0 2px}}
h2 code{{font-size:20px;background:none;padding:0}}
.lead{{margin:0;font-size:13px;color:#4a4a46}}
.body{{flex:1;min-height:0;overflow:hidden}}
.foot{{position:absolute;left:12mm;right:12mm;bottom:5mm;display:flex;justify-content:space-between;font:400 8.5px PlexMono,monospace;color:#6b6b66}}
h3{{font:600 12.5px/1.2 Plex,sans-serif;margin:9px 0 4px;letter-spacing:0}}
h3:first-child{{margin-top:0}}
h3 code{{font-size:12px;background:none;padding:0}}
code{{font:400 .92em PlexMono,monospace;background:#f1f1ee;padding:0 2px}}
ul,ol{{margin:0 0 4px;padding-left:15px}}li{{margin:0 0 3px}}
.steps li{{margin-bottom:4px}}
table{{width:100%;border-collapse:collapse;table-layout:fixed;margin:0 0 4px}}
th{{text-align:left;font:500 9.5px PlexMono,monospace;text-transform:uppercase;letter-spacing:.04em;color:#4a4a46;background:#f1f1ee;padding:3px 5px;border-bottom:1px solid #b7b7b1;overflow-wrap:anywhere}}
td{{padding:2.6px 5px;border-bottom:1px solid #e2e2de;vertical-align:top;overflow-wrap:break-word}}
td code{{overflow-wrap:anywhere}}
table.dense td{{padding:2.4px 4px;font-size:10.4px;line-height:1.27}}table.dense th{{padding:2px 4px}}
table.dense code{{font-size:.9em}}
table.matrix td:not(:first-child),table.matrix th:not(:first-child){{text-align:center}}
table.matrix td{{padding:2.6px 4px}}
.cols{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px}}
.cols.c2{{grid-template-columns:1fr 1fr;gap:20px}}.cols.c3{{grid-template-columns:1fr 1fr 1fr;gap:14px}}
.fn td,.fn th{{font-size:10.5px;padding:2px 4px}}.fn h3{{margin-top:6px}}.fn h3:first-child{{margin-top:0}}
.kpis{{display:grid;grid-template-columns:repeat(5,1fr);border:1px solid #d6d6d1;margin-bottom:14px}}
.kpis div{{padding:9px 12px;border-left:1px solid #d6d6d1}}.kpis div:first-child{{border-left:0}}
.kpis b{{display:block;font:500 29px/1.1 PlexMono,monospace;color:#1f4fd8}}.kpis span{{font-size:12px;color:#4a4a46}}
.note{{border-left:3px solid #1f4fd8;background:#f4f6fd;padding:4px 8px;margin:6px 0;font-size:11.2px}}
.note.warn{{border-left-color:#b45f06;background:#fdf5e8}}
figure.code{{margin:0 0 6px;border:1px solid #d6d6d1}}
figure.code figcaption{{display:flex;justify-content:space-between;gap:8px;background:#f1f1ee;padding:2px 7px;font:500 10px Plex,sans-serif;color:#333}}
figure.code .st{{font:400 8.6px PlexMono,monospace;color:#6b6b66;text-align:right}}
figure.code pre{{margin:0;padding:4px 7px;font:400 10px/1.32 PlexMono,monospace;white-space:pre-wrap;overflow-wrap:anywhere}}
.tag{{display:inline-block;font:500 8.6px PlexMono,monospace;padding:0 3px;border:1px solid}}
.tag.ok{{color:#16693a;background:#e8f4ec;border-color:#b9dcc6}}.tag.warn{{color:#8a5200;background:#fdf1dc;border-color:#ecd09b}}.tag.bad{{color:#b42318;background:#fbecea;border-color:#ecb9b3}}.tag.gray{{color:#4a4a46;background:#f1f1ee;border-color:#d6d6d1}}
svg{{display:block;width:100%;height:auto;font-family:Plex,sans-serif}}
svg .n{{fill:#fff;stroke:#111;stroke-width:1.2}}
svg .n.key{{fill:#e8edfc;stroke:#1f4fd8}}svg .n.db{{fill:#e8f4ec;stroke:#16693a}}svg .n.store{{fill:#f1f1ee;stroke:#73736e}}svg .n.ext{{fill:#fff;stroke:#73736e;stroke-dasharray:5 3}}svg .n.mut{{fill:#f1f1ee;stroke:#a5a5a0}}svg .n.bad{{fill:#fbecea;stroke:#b42318}}svg .n.ok{{fill:#16693a;stroke:#16693a}}svg .n.q{{fill:#fdf6e5;stroke:#a0781e}}
svg .t{{font-weight:600;font-size:12.5px;fill:#111}}svg .t.ok{{fill:#fff}}
svg .s{{font-size:10.5px;fill:#4a4a46}}svg .s.ok{{fill:#fff}}svg .s.dk{{fill:#111}}svg .mono{{font-family:PlexMono;font-size:9.8px;fill:#1f4fd8}}
svg .l{{fill:none;stroke:#111;stroke-width:1.2}}svg .l.red{{stroke:#b42318}}svg .l.key{{stroke:#1f4fd8;stroke-width:2}}
svg .lb{{font-size:10.5px;fill:#333}}svg .lb.red{{fill:#b42318}}svg .lb.b{{font-weight:600;font-size:12px;fill:#111}}svg .lb.dk{{fill:#111}}
svg .zl{{font:500 9.5px PlexMono,monospace;letter-spacing:.06em;fill:#6b6b66}}
svg .zone{{fill:#fafaf8;stroke:#a5a5a0;stroke-width:1;stroke-dasharray:4 3}}
svg .num{{font:600 15px PlexMono,monospace;fill:#1f4fd8}}
svg .band{{stroke:#b7b7b1;stroke-width:1;fill:none}}svg .bandr{{fill:#fafaf8;stroke:#e2e2de}}
svg .life{{stroke:#a5a5a0;stroke-width:1}}svg .life.dashed{{stroke-dasharray:3 4}}
svg .eh{{fill:#111;stroke:#111}}svg .eh.link{{fill:#73736e;stroke:#73736e}}svg .eh.alone{{fill:#4a4a46;stroke:#4a4a46}}
svg .eht{{font:500 11.5px PlexMono,monospace;fill:#fff}}
svg .ec{{font:400 10.5px PlexMono,monospace;fill:#111}}svg .ec.pk{{font-weight:500;fill:#1f4fd8}}svg .ec.fk{{fill:#b45f06}}svg .et{{font-size:9.5px;fill:#6b6b66}}
.cover{{justify-content:space-between;padding:22mm 20mm 14mm;background:#111;color:#fff}}
.cover h1{{font:600 48px/1.05 Plex,sans-serif;letter-spacing:-.02em;margin:0 0 10px}}
.cover .sub{{font-size:19px;color:#d2d2cc;margin:0}}.cover .eyebrow{{font:500 11px PlexMono,monospace;letter-spacing:.1em;text-transform:uppercase;color:#a5a5a0}}
.cover .pipe{{display:flex;align-items:center;gap:8px;font:500 12px PlexMono,monospace;color:#fff;margin-top:26px;flex-wrap:wrap}}.cover .pipe i{{font-style:normal;color:#8ea6ef}}
.cover .meta{{display:flex;justify-content:space-between;font:400 10.5px PlexMono,monospace;color:#a5a5a0;border-top:1px solid #444;padding-top:8px}}
.toc{{display:grid;grid-template-columns:1fr 1fr;gap:6px 34px;margin-top:14px}}
.toc a{{display:flex;justify-content:space-between;border-bottom:1px solid #e2e2de;padding:7px 0;font-size:13.5px;color:#111;text-decoration:none}}
.toc a b{{font-weight:500}}.toc a span{{font:400 11.5px PlexMono,monospace;color:#6b6b66}}
.legend{{display:flex;gap:18px;margin-top:14px}}
"""

cover = """<section class="slide cover"><div><p class="eyebrow">EMS DJP · Technical review for PM and CTO</p></div>
<div><h1>SMS Alarm Gateway</h1><p class="sub">The full technical flow behind the screen</p>
<div class="pipe"><span>MConex</span><i>→</i><span>Alarm files</span><i>→</i><span>Parser</span><i>→</i><span>Engine</span><i>→</i><span>SQLite</span><i>→</i><span>Sender</span><i>→</i><span>RUT240</span><i>→</i><span>Phones</span></div></div>
<div class="meta"><span>© 2026 PT Cube Teknologi Indonesia</span><span>5 November 2026</span></div></section>"""

sections = []
for i, (sec, *_rest) in enumerate(S):
    if sec not in [x[0] for x in sections]:
        sections.append((sec, i + 3))
toc_links = "".join(f'<a href="#p{p}"><b>{md(s[s.index(" ") + 1:])}</b><span>{p}</span></a>' for s, p in sections)
toc = f"""<section class="slide" id="p2"><div class="head"><div class="sec">Contents</div><h2>What this deck covers</h2>
<p class="lead">From the alarm line in the file to the SMS on the phone, and everything that can go wrong along the way.</p></div>
<div class="body"><div class="toc">{toc_links}</div>
<div class="cols c2" style="margin-top:22px"><div><h3>How to read the diagrams</h3>
{svg(470, 70, box(0, 5, 100, 50, "Our code", None, "key") + box(118, 5, 100, 50, "Database", None, "db") + box(236, 5, 100, 50, "File", None, "store") + box(354, 5, 110, 50, "External", None, "ext"), "Legend")}
</div><div><h3>How to read the failure pages</h3>{table(["Mark", "Means"], [["OK", "Handled, and covered by tests or a controlled run"], ["PARTIAL", "Handled with a limit, or not yet run on real Windows"], ["GAP", "Not handled today. A fix is listed"]], [16, 84])}
{note("Code state: working tree of 5 Nov 2026, including the one-click installer that isn't committed yet. Sample phone numbers in this deck are made up.")}</div></div></div>
<div class="foot"><span>© 2026 PT Cube Teknologi Indonesia</span><span>2 / {len(S) + 2}</span></div></section>"""



def inline(body):
    """Apply `code` and **bold** to hand-written HTML, leaving <pre> and <svg> alone."""
    parts = re.split(r"(<pre>.*?</pre>|<svg.*?</svg>)", body, flags=re.S)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"\*\*([^*<]+?)\*\*", r"<b>\1</b>", re.sub(r"`([^`<]+)`", r"<code>\1</code>", parts[i]))
    return "".join(parts)


pages = [cover, toc]
for i, (sec, title, lead, body) in enumerate(S):
    n = i + 3
    pages.append(f"""<section class="slide" id="p{n}"><div class="head"><div class="sec">{md(sec)}</div><h2>{md(title)}</h2>{f'<p class="lead">{md(lead)}</p>' if lead else ''}</div>
<div class="body">{inline(body)}</div><div class="foot"><span>© 2026 PT Cube Teknologi Indonesia</span><span>{n} / {len(S) + 2}</span></div></section>""")
doc = f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>SMS Alarm Gateway: Technical Flow</title><style>{CSS}</style></head><body>{"".join(pages)}</body></html>'

OUT.mkdir(parents=True, exist_ok=True)
tmp = OUT / ".deck.html"
tmp.write_text(doc, encoding="utf-8")
pdf = OUT / "SMS-Gateway-Technical-Flow.pdf"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/google/chrome/chrome", args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": 1123, "height": 794})
    pg.goto(tmp.as_uri(), wait_until="networkidle")
    pg.evaluate("document.fonts.ready")
    # scale each slide's content up to fill its page, to at most 1.3x
    pg.evaluate("""() => document.querySelectorAll('.slide').forEach(s => {
        const body = s.querySelector('.body'); if (!body) return;
        const foot = s.querySelector('.foot').getBoundingClientRect().top;
        const bottom = () => { let b = 0; body.querySelectorAll('*').forEach(e => { const r = e.getBoundingClientRect(); if (r.height) b = Math.max(b, r.bottom); }); return b; };
        for (let z = 1.3; z > 1; z -= 0.02) { body.style.zoom = z; if (bottom() <= foot - 8) return; }
        body.style.zoom = 1; })""")
    over = pg.evaluate("""() => [...document.querySelectorAll('.slide')].map((s, i) => {
        const body = s.querySelector('.body'); if (!body) return null;
        const foot = s.querySelector('.foot').getBoundingClientRect().top;
        let bottom = 0; body.querySelectorAll('*').forEach(e => { const r = e.getBoundingClientRect(); if (r.height) bottom = Math.max(bottom, r.bottom); });
        return bottom > foot - 1 ? [i + 1, Math.round(bottom - foot)] : null; }).filter(Boolean)""")
    pg.pdf(path=str(pdf), prefer_css_page_size=True, print_background=True)
    b.close()
tmp.unlink()
print("pages:", len(pages), "| overflow (page, px):", over or "none", "|", pdf)
if over:
    sys.exit(2)
