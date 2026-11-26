"""Generate docs/project-visual.html (SVG diagrams + reference tables).  Usage: python3 docs/tools/build_visual.py docs/project-visual.html

The tables (ERD columns, routes, settings, logs, deploy phases) are defined below: update them when the code changes."""
import html
import sys

OUT = sys.argv[1]
E = html.escape

# ---------------------------------------------------------------- ERD ----
ROW, HEAD, W = 19, 30, 266
TABLES = {  # name: (x, y, [(col, type, key, note)])
    "contacts": (20, 20, [("id", "integer", "PK", ""), ("name", "varchar(100)", "", ""),
                          ("phone", "varchar(20)", "UK", ""), ("active", "boolean", "", "")]),
    "group_members": (336, 20, [("group_id", "int", "PK FK", ""), ("contact_id", "int", "PK FK", "")]),
    "groups": (652, 20, [("id", "integer", "PK", ""), ("name", "varchar(100)", "UK", ""),
                         ("description", "varchar(255)", "", "")]),
    "users": (20, 230, [("id", "integer", "PK", ""), ("username", "varchar(50)", "UK", ""),
                        ("password_hash", "varchar(255)", "", "")]),
    "file_offsets": (20, 380, [("file_name", "varchar(50)", "PK", ""), ("byte_offset", "int", "", ""),
                               ("updated_at", "datetime UTC", "", "")]),
    "rule_groups": (652, 230, [("rule_id", "int", "PK FK", ""), ("group_id", "int", "PK FK", "")]),
    "rules": (968, 230, [("id", "integer", "PK", ""), ("tag", "varchar(255)", "IX", ""),
                         ("message", "varchar(255)", "", "null = any"), ("description", "varchar(255)", "", ""),
                         ("enabled", "boolean", "", ""), ("in_project", "boolean", "", "")]),
    "incidents": (652, 470, [("id", "integer", "PK", ""), ("rule_id", "int", "FK", "null"),
                             ("tag", "varchar(255)", "UQ", ""), ("message", "varchar(255)", "UQ", ""),
                             ("value", "varchar(50)", "", ""), ("raised_at", "datetime UTC", "UQ", ""),
                             ("state", "varchar(10)", "IX", ""), ("normalized_at", "datetime UTC", "", ""),
                             ("repeats_sent", "int", "", ""),
                             ("last_notified_at", "datetime UTC", "", ""), ("next_action_at", "datetime UTC", "IX", ""),
                             ("created_at", "datetime UTC", "", "")]),
    "messages": (336, 470, [("id", "integer", "PK", ""), ("incident_id", "int", "FK", "null"),
                            ("phone", "varchar(20)", "", ""),
                            ("body", "text", "", ""), ("status", "varchar(10)", "IX", ""),
                            ("attempts", "int", "", ""), ("next_attempt_at", "datetime UTC", "", ""),
                            ("error", "text", "", ""), ("created_at", "datetime UTC", "", ""),
                            ("sent_at", "datetime UTC", "", "")]),
}
GROUP = {"contacts": "people", "group_members": "people", "groups": "people", "rule_groups": "routing",
         "rules": "routing", "incidents": "events", "messages": "events",
         "users": "system", "file_offsets": "system"}


def row_y(t, col):
    x, y, cols = TABLES[t]
    i = [c[0] for c in cols].index(col)
    return y + HEAD + ROW * i + ROW / 2 + 2


def box(t):
    x, y, cols = TABLES[t]
    h = HEAD + ROW * len(cols) + 4
    out = [f'<g class="ent {GROUP[t]}">',
           f'<rect class="ent-body" x="{x}" y="{y}" width="{W}" height="{h}"/>',
           f'<rect class="ent-head" x="{x}" y="{y}" width="{W}" height="{HEAD}"/>',
           f'<text class="ent-name" x="{x + 12}" y="{y + 20}">{t}</text>']
    for i, (c, typ, key, note) in enumerate(cols):
        cy = y + HEAD + ROW * i + ROW / 2 + 6
        if i:
            out.append(f'<line class="ent-rule" x1="{x}" x2="{x + W}" y1="{y + HEAD + ROW * i + 2}" y2="{y + HEAD + ROW * i + 2}"/>')
        k = key.split()
        out.append(f'<text class="k {"pk" if "PK" in k else "fk" if "FK" in k else ""}" x="{x + 10}" y="{cy}">{" ".join(k)}</text>')
        out.append(f'<text class="col{" bold" if "PK" in k else ""}" x="{x + 58}" y="{cy}">{c}</text>')
        out.append(f'<text class="typ" x="{x + W - 10}" y="{cy}" text-anchor="end">{typ}</text>')
    out.append("</g>")
    return "\n".join(out)


def rel(path, label="", lx=0, ly=0):
    s = f'<path class="rel" d="{path}" marker-start="url(#one)" marker-end="url(#many)"/>'
    if label:
        s += f'<text class="rel-label" x="{lx}" y="{ly}" text-anchor="middle">{label}</text>'
    return s


def erd():
    gx, gy = lambda t: TABLES[t][0], lambda t: TABLES[t][1]
    r = []
    # contacts.id → group_members.contact_id
    r.append(rel(f"M{gx('contacts') + W} {row_y('contacts', 'id')} H{(gx('contacts') + W + gx('group_members')) / 2} V{row_y('group_members', 'contact_id')} H{gx('group_members')}", "is in", 309, row_y('contacts', 'id') - 6))
    # groups.id → group_members.group_id
    r.append(rel(f"M{gx('groups')} {row_y('groups', 'id')} H{gx('group_members') + W}", "has", 627, row_y('groups', 'id') - 6))
    # groups.id → rule_groups.group_id (down)
    r.append(rel(f"M{gx('groups') + 60} {gy('groups') + HEAD + ROW * 3 + 4} V{gy('rule_groups')}", "notified by", gx('groups') + 104, 175))
    # rules.id → rule_groups.rule_id
    r.append(rel(f"M{gx('rules')} {row_y('rules', 'id')} H{gx('rule_groups') + W}", "notifies", 935, row_y('rules', 'id') - 6))
    # rules.id → incidents.rule_id  (rules bottom → incidents right)
    rb = gy('rules') + HEAD + ROW * len(TABLES['rules'][2]) + 4
    r.append(rel(f"M{gx('rules') + 60} {rb} V{row_y('incidents', 'rule_id')} H{gx('incidents') + W}", "matched", gx('rules') + 60, row_y('incidents', 'rule_id') + 16))
    # incidents.id → messages.incident_id
    r.append(rel(f"M{gx('incidents')} {row_y('incidents', 'id')} H{(gx('incidents') + gx('messages') + W) / 2} V{row_y('messages', 'incident_id')} H{gx('messages') + W}", "produces", 627, row_y('incidents', 'id') - 6))
    boxes = "\n".join(box(t) for t in TABLES)
    legend = ('<g class="legend" transform="translate(20 520)">'
              '<text class="lg-title" x="0" y="0">How to read</text>'
              '<line class="rel" x1="0" x2="60" y1="22" y2="22" marker-start="url(#one)" marker-end="url(#many)"/>'
              '<text class="lg" x="72" y="26">one → many</text>'
              '<text class="k pk" x="0" y="50">PK</text><text class="lg" x="30" y="50">primary key</text>'
              '<text class="k fk" x="0" y="70">FK</text><text class="lg" x="30" y="70">foreign key</text>'
              '<text class="k" x="0" y="90">UK</text><text class="lg" x="30" y="90">unique</text>'
              '<text class="k" x="0" y="110">UQ</text><text class="lg" x="30" y="110">unique together (dedup key)</text>'
              '<text class="k" x="0" y="130">IX</text><text class="lg" x="30" y="130">indexed</text>'
              '<rect class="sw people" x="0" y="148" width="12" height="12"/><text class="lg" x="20" y="158">people</text>'
              '<rect class="sw routing" x="90" y="148" width="12" height="12"/><text class="lg" x="110" y="158">routing</text>'
              '<rect class="sw events" x="0" y="172" width="12" height="12"/><text class="lg" x="20" y="182">events</text>'
              '<rect class="sw system" x="90" y="172" width="12" height="12"/><text class="lg" x="110" y="182">standalone</text>'
              '</g>')
    return f'''<svg viewBox="0 0 1270 820" role="img" aria-label="Entity relationship diagram of the 9 gateway tables: contacts and groups linked by group_members; rules linked to groups by rule_groups; incidents reference rules; messages reference incidents; users and file_offsets stand alone.">
<defs>
<marker id="many" viewBox="0 0 12 12" refX="12" refY="6" markerWidth="12" markerHeight="12" orient="auto-start-reverse"><path d="M0 6 L12 0 M0 6 L12 6 M0 6 L12 12" class="mk"/></marker>
<marker id="one" viewBox="0 0 12 12" refX="2" refY="6" markerWidth="12" markerHeight="12" orient="auto-start-reverse"><path d="M6 0 V12 M10 0 V12" class="mk"/></marker>
</defs>
{"".join(r)}
{boxes}
{legend}
</svg>'''


# --------------------------------------------------------- architecture ----
def arch():
    def node(x, y, w, h, title, sub="", cls=""):
        s = f'<rect class="node {cls}" x="{x}" y="{y}" width="{w}" height="{h}"/>'
        s += f'<text class="n-title" x="{x + w / 2}" y="{y + (h / 2 if not sub else h / 2 - 3)}" text-anchor="middle">{title}</text>'
        if sub:
            s += f'<text class="n-sub" x="{x + w / 2}" y="{y + h / 2 + 13}" text-anchor="middle">{sub}</text>'
        return s

    def arrow(d, label="", lx=0, ly=0, cls=""):
        s = f'<path class="flow {cls}" d="{d}" marker-end="url(#arr)"/>'
        if label:
            s += f'<text class="f-label" x="{lx}" y="{ly}" text-anchor="middle">{label}</text>'
        return s

    parts = [
        '<rect class="frame" x="10" y="10" width="820" height="440"/>',
        '<text class="frame-label" x="24" y="32">WINDOWS PC · MConex EDGE</text>',
        node(30, 60, 160, 50, "MConex runtime", "writes alarm history"),
        node(30, 170, 160, 50, "alYYMMDD.alh", "Project\\Alarm", "store"),
        node(30, 300, 160, 50, "tagl.txt", "Project\\Database", "store"),
        '<rect class="frame inner" x="250" y="50" width="560" height="380"/>',
        '<text class="frame-label" x="264" y="72">SMS-GATEWAY.EXE · ONE PROCESS</text>',
        node(270, 160, 130, 50, "Watcher", "every 1 s"),
        node(270, 250, 130, 50, "Scheduler tick", "every 10 s"),
        node(450, 160, 140, 50, "Engine", "incidents · routing", "accent"),
        node(640, 160, 150, 50, "Sender", "on wake / 5 s"),
        node(270, 340, 200, 56, "Web console + API", ":8000 · reports · healthz"),
        node(670, 340, 130, 56, "config.json", "logs\\gateway.log", "store"),
        node(450, 500, 140, 50, "smsgw.db", "SQLite: data + SMS queue", "store"),
        node(30, 500, 160, 50, "Browser", "admin console"),
        node(900, 160, 170, 56, "RUT240 + SIM", "RutOS 7 REST API"),
        node(900, 340, 170, 50, "Operators' phones"),
        arrow("M110 110 V170", "appends lines", 152, 145),
        arrow("M190 195 H270", "new bytes", 230, 188),
        arrow("M400 185 H450", "events", 425, 178),
        arrow("M400 275 C 440 275, 470 245, 490 210", "due", 455, 270),
        arrow("M590 185 H640", "wake", 615, 178),
        arrow("M190 325 C 230 325, 230 368, 270 368", "Sync", 228, 318),
        arrow("M520 210 V500", ""),
        '<text class="f-label" x="528" y="300">incidents +</text><text class="f-label" x="528" y="314">queued SMS</text>',
        arrow("M650 210 V525 H590", "claim · mark sent", 700, 470),
        arrow("M380 396 V525 H450", "read / write", 418, 470),
        arrow("M190 525 H330 V396", "HTTP :8000", 258, 518),
        arrow("M790 185 H900", "HTTPS login + send", 845, 177),
        arrow("M1000 216 V340", "SMS", 1020, 285),
    ]
    return f'''<svg viewBox="0 0 1090 570" role="img" aria-label="Architecture: MConex writes the alarm file on the Windows PC; inside sms-gateway.exe the watcher feeds the engine, which stores incidents and queued SMS in the SQLite file; the sender sends them through the RUT240 to phones.">
<defs><marker id="arr" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M0 0 L10 5 L0 10 z" class="mk-fill"/></marker></defs>
{"".join(parts)}
</svg>'''


# ------------------------------------------------------------- sequence ----
def sequence():
    lanes = ["MConex file", "Watcher", "Engine", "SQLite", "Sender", "RUT240", "Phone"]
    x0, gap = 70, 146
    xs = [x0 + gap * i for i in range(len(lanes))]
    steps = [  # (from, to, label, kind)
        (0, 1, "new line: active=1, ack_pending=1", ""),
        (1, 1, "read bytes after offset, parse", "self"),
        (1, 2, "AlarmEvent", ""),
        (2, 3, "seen (tag, message, raised_at)? → stop", ""),
        (2, 3, "match rule → INSERT incident (open)", ""),
        (2, 3, "INSERT 1 queued SMS per phone", ""),
        (1, 3, "save file offset · COMMIT", ""),
        (1, 4, "wake", ""),
        (4, 3, "read queued, end transaction", ""),
        (4, 5, "POST /api/login · /messages/actions/send", ""),
        (5, 6, "SMS", ""),
        (4, 3, "status = sent  (or retry 30 s … → failed)", ""),
    ]
    top, step_h = 50, 38
    H = top + 20 + step_h * len(steps) + 20
    p = []
    for x, name in zip(xs, lanes):
        p.append(f'<rect class="lane-head" x="{x - 60}" y="10" width="120" height="28"/>'
                 f'<text class="lane-name" x="{x}" y="29" text-anchor="middle">{name}</text>'
                 f'<line class="lifeline" x1="{x}" x2="{x}" y1="38" y2="{H - 10}"/>')
    for i, (a, b, label, kind) in enumerate(steps):
        y = top + 20 + step_h * i
        n = f'<circle class="num-c" cx="16" cy="{y - 4}" r="9"/><text class="num" x="16" y="{y}" text-anchor="middle">{i + 1}</text>'
        if kind == "self":
            p.append(n + f'<path class="flow" d="M{xs[a]} {y - 8} h40 v14 h-36" marker-end="url(#arr2)"/>'
                     f'<text class="s-label" x="{xs[a] + 48}" y="{y + 2}">{E(label)}</text>')
            continue
        x1, x2 = xs[a], xs[b]
        mid = (x1 + x2) / 2
        p.append(n + f'<line class="flow" x1="{x1}" x2="{x2 - 4 if x2 > x1 else x2 + 4}" y1="{y}" y2="{y}" marker-end="url(#arr2)"/>'
                 f'<text class="s-label" x="{mid}" y="{y - 6}" text-anchor="middle">{E(label)}</text>')
    return f'''<svg viewBox="0 0 1020 {H}" role="img" aria-label="Sequence from an alarm line to a delivered SMS in twelve steps, with dedup, one transaction for incident plus offset, and retry on router errors.">
<defs><marker id="arr2" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 L10 5 L0 10 z" class="mk-fill"/></marker></defs>
{"".join(p)}
</svg>'''


# --------------------------------------------------------- state machine ----
def states():
    def st(x, y, name, cls):
        return (f'<rect class="state {cls}" x="{x}" y="{y}" width="130" height="46" rx="23"/>'
                f'<text class="st-name" x="{x + 65}" y="{y + 28}" text-anchor="middle">{name}</text>')

    def ar(d, label, lx, ly, anchor="middle"):
        return (f'<path class="flow" d="{d}" marker-end="url(#arr3)"/>'
                f'<text class="f-label" x="{lx}" y="{ly}" text-anchor="{anchor}">{label}</text>')

    p = [
        '<circle class="start" cx="40" cy="133" r="9"/>',
        st(200, 40, "open", "s-open"), st(200, 180, "unrouted", "s-unrouted"),
        st(540, 180, "closed", "s-closed"),
        ar("M49 128 C 90 100, 140 66, 200 63", "rule with recipients", 30, 72, "start"),
        ar("M49 138 C 90 170, 140 200, 200 203", "no rule", 60, 206, "start"),
        ar("M330 80 C 430 120, 470 160, 540 192", "back to normal", 470, 125, "start"),
        ar("M330 203 H540", "back to normal", 435, 196),
        '<path class="flow" d="M250 40 C 235 4, 300 4, 285 40" marker-end="url(#arr3)"/>',
        '<text class="f-label" x="302" y="18">tick: repeat</text>',
    ]
    return f'''<svg viewBox="0 0 700 250" role="img" aria-label="Incident states: open or unrouted at raise; open and unrouted go to closed on back to normal; ticks repeat while open if repeat is switched on.">
<defs><marker id="arr3" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 L10 5 L0 10 z" class="mk-fill"/></marker></defs>
{"".join(p)}
</svg>'''


# ------------------------------------------------------------- startup ----
def startup():
    steps = ["Read config.json", "Generate secret if missing", "Open or create smsgw.db", "Create missing tables", "Create default admin if none", "Start threads, serve console"]
    p, w, gap, y = [], 150, 18, 20
    for i, s in enumerate(steps):
        x = 10 + i * (w + gap)
        cls = "node accent" if i == 2 else "node"
        p.append(f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="58"/>')
        words, lines, cur = s.split(), [], ""
        for wd in words:
            if len(cur) + len(wd) > 16:
                lines.append(cur)
                cur = wd
            else:
                cur = (cur + " " + wd).strip()
        lines.append(cur)
        for j, ln in enumerate(lines):
            p.append(f'<text class="n-sub strong" x="{x + w / 2}" y="{y + 25 + j * 15 - (len(lines) - 1) * 7}" text-anchor="middle">{E(ln)}</text>')
        if i < len(steps) - 1:
            p.append(f'<line class="flow" x1="{x + w}" x2="{x + w + gap - 2}" y1="{y + 29}" y2="{y + 29}" marker-end="url(#arr4)"/>')
    return f'''<svg viewBox="0 0 1020 100" role="img" aria-label="Startup sequence: read config, generate the secret if missing, open or create the database file, create missing tables, create the default admin if there is none, start the background threads and serve the console.">
<defs><marker id="arr4" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0 L10 5 L0 10 z" class="mk-fill"/></marker></defs>
{"".join(p)}
</svg>'''


# ------------------------------------------------------------ data dict ----
DICT = {
    "contacts": ("People who receive SMS. Phone stored as E.164 (+62…); 08… is converted on entry.", {
        "active": "false = paused: stays in groups, not texted"}),
    "groups": ("Named lists of contacts. A contact can be in several groups.", {}),
    "group_members": ("Contact ↔ group. Both FKs ON DELETE CASCADE.", {}),
    "rules": ("One per alarm (tag + message) or per tag (message NULL). Created by hand or by Sync from MConex project.", {
        "message": "NULL = every message of the tag; an exact-message rule wins over a tag-wide one",
        "description": "synced from the MConex tag description",
        "in_project": "set by Sync: true / false (removed from project) / NULL (never synced)"}),
    "rule_groups": ("Rule ↔ group: who gets the alarm. Both FKs ON DELETE CASCADE. A rule with no groups is ignored.", {}),
    "incidents": ("One alarm occurrence from raise to back to normal.", {
        "rule_id": "ON DELETE SET NULL; NULL = unrouted",
        "value": "value at raise, as MConex logs it (28.000000)",
        "state": "open · closed · unrouted",
        "next_action_at": "when the tick must look again; NULL = nothing pending"}),
    "messages": ("Outbox. Every SMS is first queued here, then sent by the sender thread.", {
        "incident_id": "ON DELETE SET NULL; NULL for test SMS, flood summaries",
        "status": "queued → sent | failed",
        "error": "last router error, shown on the Messages page"}),
    "file_offsets": ("Watcher bookmark per alarm file: read only new complete lines.", {}),
    "users": ("Console accounts, argon2 hashes, role admin or superadmin. Empty database → admin / admin123 + superadmin / superadmin123.", {}),
}


def data_dict():
    out = []
    for t in ["contacts", "groups", "group_members", "rules", "rule_groups", "incidents",
              "messages", "file_offsets", "users"]:
        desc, notes = DICT[t]
        rows = "".join(
            f'<tr><td class="mono">{c}</td><td class="mono dim">{typ}</td><td>{"".join(f"<span class=key>{k}</span>" for k in key.split())}</td><td>{E(notes.get(c, note))}</td></tr>'
            for c, typ, key, note in TABLES[t][2])
        out.append(f'''<details class="tbl" open><summary><span class="mono">{t}</span><span class="tbl-desc">{E(desc)}</span></summary>
<table><thead><tr><th>Column</th><th>Type</th><th>Key</th><th>Notes</th></tr></thead><tbody>{rows}</tbody></table></details>''')
    return "\n".join(out)


ROUTES = [
    ("Pages (sign-in required)", [
        ("GET", "/", "Overview: stats, active alarms, system status, recent SMS · live"),
        ("GET", "/incidents?state=&from=&to=", "All alarm occurrences, filter by state and raise date · live"),
        ("GET", "/incidents/export", "Download matching incidents as Excel"),
        ("GET", "/incidents/{id}/report.pdf", "Download one incident as PDF"),
        ("GET", "/incidents/{id}", "One incident with its SMS timeline · live"),
        ("GET", "/messages?status=&from=&to=", "SMS log, filter by status and date · live"),
        ("GET", "/messages/inbox?from=&to=", "Messages on the router SIM, filter by router date"),
        ("GET", "/alarm-groups?q=", "Alarm × group matrix, filter"),
        ("GET", "/alarm-groups/summary", "Alarm groups summary, read only"),
        ("GET", "/messages/export · /messages/inbox/export · /alarm-groups/summary/export", "Messages, SIM inbox or alarm summary as Excel"),
        ("GET", "/people", "Contacts and groups"),
        ("GET", "/settings", "Configuration, test SMS, SIM credit (superadmin only)"),
        ("GET", "/account", "Change own password"),
    ]),
    ("Actions (POST, sign-in required)", [
        ("POST", "/rules/import", "Sync from MConex project"),
        ("POST", "/rules/delete-gone", "Delete rules marked not in project"),
        ("POST", "/alarm-groups", "Save group ticks (rows shown only)"),
        ("POST", "/contacts · …/toggle · …/delete", "Contacts"),
        ("POST", "/groups · …/delete · …/members · …/members/{cid}/delete", "Groups and members"),
        ("POST", "/messages/{id}/retry", "Re-queue a failed SMS"),
        ("POST", "/messages/inbox/delete", "Delete received SMS from the SIM, after confirmation"),
        ("POST", "/settings", "Save configuration (database tested first)"),
        ("GET", "/settings/browse?path=", "Folder picker: the server's folder names, never files"),
        ("POST", "/settings/test-sms", "Queue a plain test SMS"),
        ("POST", "/settings/sim-credit", "Ask the operator for the SIM credit (fixed USSD code)"),
        ("POST", "/settings/import-legacy", "Import the 2012 gateway sent-SMS log (.sql)"),
        ("POST", "/account/password", "Change own password"),
    ]),
    ("Machine and auth", [
        ("GET", "/healthz", "No auth. 200 ok / 503 degraded, JSON"),
        ("GET", "/api/changes", "Fingerprint for live pages"),
        ("GET POST", "/login · /logout", "Session"),
    ]),
]

CONFIG = [
    ("site_name", "DJP", "Project name: top-left and {site} in SMS"),
    ("site_tz", "Asia/Jakarta", "Time zone for SMS times"),
    ("project_path", "—", "MConex project folder (tagl.txt + Alarm)"),
    ("alarm_dir", "empty", "empty = <project>\\Alarm"),
    ("alarm_start_at", "end", "skip today's history on the very first start"),
    ("rut_url / rut_user / rut_password", "https://192.168.1.1", "RUT240 address and user"),
    ("rut_modem / rut_verify_tls", "1-1 / false", "modem id; self-signed certificate"),
    ("alarm_sms / normal_sms", "time, site, alarm, value", "{time} {site} {tag} {message} {value} {id}"),
    ("flood_threshold", "10", "more new alarms at once → one summary SMS; config.json only, restart needed"),
    ("send_on_normal", "true", "send back-to-normal SMS"),
    ("repeat_enabled", "false", "global repeat switch"),
    ("repeat_interval_min", "10", "1 to 30 minutes"),
    ("repeat_max", "3", "1 to 20 repeats per alarm"),
    ("web_port", "8000", "restart needed"),
    ("session_secret", "generated", ""),
]

LOGS = [
    ("INFO", "processed N alarm lines", "watcher read new lines"),
    ("INFO", "incident #N opened: tag / message (rule #R)", "alarm will be texted"),
    ("INFO", "unrouted alarm tag / message", "no rule with recipients"),
    ("INFO", "SMS #N sent to +62… (incident I)", "router accepted it"),
    ("WARN", "send to +62… failed (k): …", "router error, will retry"),
    ("ERROR", "SMS #N to +62… FAILED after k attempts", "gave up; Retry on Messages"),
    ("INFO", "incident #N closed (back to normal)", ""),
    ("WARN", "flood: N alarms in one read, sending summaries", "flood guard"),
    ("ERROR", "watcher / tick / sender failed + traceback", "loop error; shown on Overview"),
]

DEPLOY = [
    ("0", "Check first", "Server reaches RUT240 (router page opens in a browser) · router signal · clock UTC+7 · old gateway running?"),
    ("1", "Build", "GitHub Actions, or a Windows PC with internet: packaging\\build.bat"),
    ("2", "Copy", "sms-gateway.exe to the server"),
    ("3", "Install", "Double-click the exe and answer Yes. The console opens; a desktop shortcut opens it from then on. It starts at boot and restarts after a crash"),
    ("4", "Settings", "Browse to the project folder (green) · router address/user · change admin password · alarm groups"),
    ("5", "Test", "Test SMS · one real MConex alarm · reports · reboot without login"),
    ("6", "Cut over", "Move old gateway startup shortcuts to a backup folder · reboot · one SMS per alarm · first backup"),
]


def tbl(head, rows, mono_cols=()):
    th = "".join(f"<th>{h}</th>" for h in head)
    body = "".join("<tr>" + "".join(f'<td class="{"mono" if i in mono_cols else ""}">{E(c)}</td>' for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f'<div class="scroll"><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


routes_html = "".join(
    f'<h3>{E(g)}</h3>' + tbl(["Method", "Path", "Does"], rs, (0, 1)) for g, rs in ROUTES)
logs_html = tbl(["Level", "Message", "Means"], LOGS, (1,)).replace("<td class=\"\">WARN</td>", '<td><span class="lvl warn">WARN</span></td>').replace("<td class=\"\">ERROR</td>", '<td><span class="lvl err">ERROR</span></td>').replace("<td class=\"\">INFO</td>", '<td><span class="lvl">INFO</span></td>')
deploy_html = "".join(f'<li><span class="ph">{n}</span><div><b>{E(t)}</b><p>{E(d)}</p></div></li>' for n, t, d in DEPLOY)

PAGE = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SMS Alarm Gateway Reference</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&display=swap">
<style>
:root {{
  /* Swiss industrial print, same language as the console: paper, ink, hairlines, colour only for state */
  --paper: #f7f7f5; --surface: #ffffff; --ink: #141414; --ink-2: #4a4a47; --ink-3: #8a8a85;
  --rule: #e2e2dd; --rule-strong: #c4c4be; --accent: #1f4fd8;
  --red: #c4271b; --amber: #a15c00; --green: #1d7a3e; --violet: #5b3cc4;
  --people: #e8eefc; --routing: #fbf1e1; --events: #fbecea; --system: #efefec;
  --sans: "IBM Plex Sans", "Segoe UI", system-ui, sans-serif; --mono: "IBM Plex Mono", Consolas, monospace;
  color-scheme: light;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --paper: #121212; --surface: #1b1b1a; --ink: #ececea; --ink-2: #b4b4ae; --ink-3: #7c7c77;
  --rule: #2e2e2c; --rule-strong: #464643; --accent: #7aa2ff;
  --red: #ff7a6e; --amber: #f0b45a; --green: #6fd294; --violet: #b4a0ff;
  --people: #1e2a44; --routing: #3a2e17; --events: #3d2220; --system: #262625; color-scheme: dark; }} }}
:root[data-theme="dark"] {{
  --paper: #121212; --surface: #1b1b1a; --ink: #ececea; --ink-2: #b4b4ae; --ink-3: #7c7c77;
  --rule: #2e2e2c; --rule-strong: #464643; --accent: #7aa2ff;
  --red: #ff7a6e; --amber: #f0b45a; --green: #6fd294; --violet: #b4a0ff;
  --people: #1e2a44; --routing: #3a2e17; --events: #3d2220; --system: #262625; color-scheme: dark; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; }}
body {{ background: var(--paper); color: var(--ink); font: 15px/1.6 var(--sans); -webkit-font-smoothing: antialiased; }}
.wrap {{ max-width: 1240px; margin: 0 auto; padding: 0 24px 80px; }}
header.top {{ border-bottom: 2px solid var(--ink); padding: 48px 0 24px; margin-bottom: 8px; display: flex; flex-wrap: wrap; gap: 24px; justify-content: space-between; align-items: flex-end; }}
.eyebrow {{ font: 500 12px/1 var(--mono); letter-spacing: .1em; text-transform: uppercase; color: var(--ink-3); margin: 0 0 10px; }}
h1 {{ font-size: clamp(28px, 4vw, 40px); line-height: 1.1; margin: 0; letter-spacing: -.02em; text-wrap: balance; }}
.meta {{ font: 13px/1.6 var(--mono); color: var(--ink-3); text-align: right; }}
nav.toc {{ display: flex; flex-wrap: wrap; gap: 4px 20px; padding: 14px 0; border-bottom: 1px solid var(--rule); font-size: 14px; }}
nav.toc a {{ color: var(--ink-2); text-decoration: none; }}
nav.toc a:hover, nav.toc a:focus-visible {{ color: var(--ink); text-decoration: underline; text-underline-offset: 3px; }}
section {{ padding: 48px 0 8px; border-bottom: 1px solid var(--rule); }}
.sec-head {{ display: grid; grid-template-columns: 56px minmax(0, 1fr); gap: 8px; margin-bottom: 20px; }}
.sec-no {{ font: 500 13px/2.2 var(--mono); color: var(--ink-3); }}
h2 {{ font-size: 24px; margin: 0; letter-spacing: -.01em; text-wrap: balance; }}
h3 {{ font-size: 13px; text-transform: uppercase; letter-spacing: .07em; margin: 28px 0 10px; }}
.lead {{ color: var(--ink-2); max-width: 70ch; margin: 6px 0 0; }}
p {{ max-width: 72ch; }}
figure {{ margin: 0 0 24px; background: var(--surface); border: 1px solid var(--rule); }}
figure .scroll {{ padding: 20px; }}
figcaption {{ border-top: 1px solid var(--rule); padding: 10px 20px; font-size: 13px; color: var(--ink-2); }}
svg {{ display: block; width: 100%; height: auto; min-width: 880px; font-family: var(--sans); }}
.scroll {{ overflow-x: auto; }}
code, .mono {{ font-family: var(--mono); font-size: .9em; }}
table {{ width: 100%; border-collapse: collapse; background: var(--surface); font-size: 14px; font-variant-numeric: tabular-nums; }}
th {{ text-align: left; font: 500 11.5px/1.4 var(--sans); text-transform: uppercase; letter-spacing: .07em; color: var(--ink-3); padding: 9px 14px; border-bottom: 1px solid var(--rule); }}
td {{ padding: 9px 14px; border-bottom: 1px solid var(--rule); vertical-align: top; }}
tbody tr:last-child td {{ border-bottom: 0; }}
td.dim {{ color: var(--ink-3); }}
.key {{ font: 500 11px/1 var(--mono); padding: 2px 5px; margin-right: 4px; background: var(--system); color: var(--ink-2); }}
.grid2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 24px; }}
details.tbl {{ background: var(--surface); border: 1px solid var(--rule); margin-bottom: 12px; }}
details.tbl summary {{ cursor: pointer; padding: 12px 14px; display: flex; gap: 16px; align-items: baseline; flex-wrap: wrap; border-bottom: 1px solid var(--rule); }}
details.tbl summary .mono {{ font-weight: 500; font-size: 14px; min-width: 150px; }}
.tbl-desc {{ color: var(--ink-2); font-size: 14px; }}
.lvl {{ font: 500 11px/1 var(--mono); padding: 2px 6px; background: var(--system); color: var(--ink-2); }}
.lvl.warn {{ color: var(--amber); background: var(--routing); }}
.lvl.err {{ color: var(--red); background: var(--events); }}
ol.phases {{ list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 0; border: 1px solid var(--rule); background: var(--surface); }}
ol.phases li {{ display: grid; grid-template-columns: 36px minmax(0, 1fr); gap: 8px; padding: 16px; border-right: 1px solid var(--rule); border-bottom: 1px solid var(--rule); }}
ol.phases .ph {{ font: 500 22px/1 var(--mono); color: var(--ink-3); }}
ol.phases b {{ display: block; }}
ol.phases p {{ margin: 4px 0 0; color: var(--ink-2); font-size: 13.5px; }}
.risk {{ border-left: 3px solid var(--amber); background: var(--surface); padding: 12px 16px; margin: 16px 0; max-width: 90ch; }}
.facts {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); border: 1px solid var(--rule); background: var(--surface); margin: 20px 0; }}
.fact {{ padding: 14px 16px; border-right: 1px solid var(--rule); }}
.fact .n {{ font: 500 26px/1.1 var(--mono); }}
.fact .l {{ font-size: 13px; color: var(--ink-3); }}
footer {{ padding: 24px 0; color: var(--ink-3); font-size: 13px; display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; }}
a {{ color: var(--accent); }}
:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}

/* diagram marks */
.ent-body {{ fill: var(--surface); stroke: var(--rule-strong); }}
.ent-head {{ stroke: var(--rule-strong); }}
.people .ent-head, .sw.people {{ fill: var(--people); }}
.routing .ent-head, .sw.routing {{ fill: var(--routing); }}
.events .ent-head, .sw.events {{ fill: var(--events); }}
.system .ent-head, .sw.system {{ fill: var(--system); }}
.sw {{ stroke: var(--rule-strong); }}
.ent-name {{ font: 600 13px var(--mono); fill: var(--ink); }}
.ent-rule {{ stroke: var(--rule); }}
.col {{ font: 12px var(--mono); fill: var(--ink); }}
.col.bold {{ font-weight: 500; }}
.typ {{ font: 11px var(--mono); fill: var(--ink-3); }}
.k {{ font: 500 9.5px var(--mono); fill: var(--ink-3); }}
.k.pk {{ fill: var(--amber); }}
.k.fk {{ fill: var(--accent); }}
.rel {{ fill: none; stroke: var(--ink-2); stroke-width: 1.2; }}
.mk {{ fill: none; stroke: var(--ink-2); stroke-width: 1.2; }}
.mk-fill {{ fill: var(--ink-2); }}
.rel-label, .f-label {{ font: 11px var(--sans); fill: var(--ink-3); }}
.lg-title {{ font: 600 12px var(--sans); fill: var(--ink); text-transform: uppercase; letter-spacing: .06em; }}
.lg {{ font: 12px var(--sans); fill: var(--ink-2); }}
.frame {{ fill: none; stroke: var(--rule-strong); stroke-dasharray: 4 4; }}
.frame.inner {{ stroke: var(--ink-2); stroke-dasharray: none; fill: var(--paper); }}
.frame-label {{ font: 500 11px var(--mono); letter-spacing: .08em; fill: var(--ink-3); }}
.node {{ fill: var(--surface); stroke: var(--ink-2); }}
.node.store {{ fill: var(--system); stroke: var(--rule-strong); }}
.node.accent {{ stroke: var(--accent); stroke-width: 2; }}
.node.warn {{ stroke: var(--amber); stroke-dasharray: 4 3; }}
.n-title {{ font: 600 13px var(--sans); fill: var(--ink); }}
.n-sub {{ font: 11px var(--mono); fill: var(--ink-3); }}
.n-sub.strong {{ font: 500 11.5px var(--sans); fill: var(--ink); }}
.flow {{ fill: none; stroke: var(--ink-2); stroke-width: 1.3; }}
.flow.dashed {{ stroke-dasharray: 5 4; }}
.lane-head {{ fill: var(--surface); stroke: var(--ink-2); }}
.lane-name {{ font: 600 12px var(--sans); fill: var(--ink); }}
.lifeline {{ stroke: var(--rule-strong); stroke-dasharray: 3 4; }}
.s-label {{ font: 11.5px var(--sans); fill: var(--ink); }}
.num-c {{ fill: var(--ink); }}
.num {{ font: 600 10px var(--mono); fill: var(--paper); }}
.state {{ stroke-width: 1.5; fill: var(--surface); }}
.s-open {{ stroke: var(--red); }} .s-closed {{ stroke: var(--green); }} .s-unrouted {{ stroke: var(--ink-3); stroke-dasharray: 4 3; }}
.st-name {{ font: 600 13px var(--mono); fill: var(--ink); }}
.start {{ fill: var(--ink); }}
@page {{ size: A4 landscape; margin: 12mm 12mm 14mm; }}
@media print {{
  :root {{ --paper: #ffffff; color-scheme: light; }}
  body {{ font-size: 11.5px; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .wrap {{ max-width: none; padding: 0; }}
  header.top {{ padding-top: 0; }}
  nav.toc {{ display: none; }}
  svg {{ min-width: 0; width: auto; max-width: 100%; max-height: 128mm; margin: 0 auto; }}
  #states svg, #architecture figure + figure svg {{ max-height: 70mm; }}
  figure .scroll {{ padding: 6px; }}
  #erd svg {{ max-height: 140mm; }}
  #erd figcaption {{ padding: 4px 12px; }}
  .sec-head {{ break-after: avoid; }}
  .scroll {{ overflow: visible; }}
  figure, .facts, ol.phases li, .risk, tr {{ break-inside: avoid; }}
  section {{ padding-top: 20px; }}
  #architecture, #erd, #schema, #routes, #deploy {{ break-before: page; }}
  details.tbl {{ break-inside: avoid; }}
  details.tbl summary {{ list-style: none; }}
  a {{ color: inherit; text-decoration: none; }}
}}
@media (max-width: 700px) {{ .meta {{ text-align: left; }} .sec-head {{ grid-template-columns: 1fr; }} }}
@media (prefers-reduced-motion: reduce) {{ * {{ scroll-behavior: auto; }} }}
</style>
</head>
<body>
<div class="wrap">
<header class="top">
  <div>
    <p class="eyebrow">Project reference · PT Cube Teknologi Indonesia</p>
    <h1>SMS Alarm Gateway</h1>
    <p class="lead">MConex alarms → SMS through a Teltonika RUT240, one-way, with optional repeat. Site DJP.</p>
  </div>
  <div class="meta">State 4 Nov 2026<br>Python 3.12 · FastAPI · SQLite<br>Windows, sms-gateway.exe</div>
</header>
<nav class="toc" aria-label="Contents">
  <a href="#architecture">1 Architecture</a><a href="#flow">2 Alarm → SMS</a><a href="#states">3 Incident states</a>
  <a href="#erd">4 ERD</a><a href="#schema">5 Schema</a><a href="#routes">6 Routes</a><a href="#config">7 Configuration</a>
  <a href="#logs">8 Logs</a><a href="#deploy">9 Deploy plan</a>
</nav>

<div class="facts">
  <div class="fact"><div class="n">553</div><div class="l">alarm definitions in the DJP project</div></div>
  <div class="fact"><div class="n">10</div><div class="l">database tables</div></div>
  <div class="fact"><div class="n">1 s · 10 s · 5 s</div><div class="l">watcher · repeat tick · sender</div></div>
  <div class="fact"><div class="n">6</div><div class="l">send attempts: 30 s, 1, 2, 5, 10 min</div></div>
  <div class="fact"><div class="n">:8000</div><div class="l">web console and API</div></div>
</div>

<section id="architecture">
  <div class="sec-head"><span class="sec-no">01</span><div><h2>Architecture</h2>
  <p class="lead">One program on the MConex PC: a web console and three background threads. One SQLite file holds everything and doubles as the SMS queue, so a restart loses nothing and never sends twice.</p></div></div>
  <figure><div class="scroll">{arch()}</div>
  <figcaption>The watcher reads only new lines of today's alarm file; the engine turns them into incidents and queued SMS in one transaction; the sender drains the queue through the router.</figcaption></figure>
  <figure><div class="scroll">{startup()}</div>
  <figcaption>Startup. The database file is created if it's missing, and an empty database gets the default user admin / admin123. If the file is damaged, the program logs why and exits, and the supervisor restarts it.</figcaption></figure>
</section>

<section id="flow">
  <div class="sec-head"><span class="sec-no">02</span><div><h2>Alarm → SMS</h2>
  <p class="lead">From an MConex alarm line to a delivered SMS. Steps 3 to 7 commit together, which is what makes re-reading the file safe.</p></div></div>
  <figure><div class="scroll">{sequence()}</div>
  <figcaption>Dedup key is (tag, message, raised_at). Rules: an exact-message rule beats a tag-wide one; rules with no groups are ignored, so the alarm becomes unrouted. Router failures retry with backoff, then the SMS is marked failed and can be retried from Messages.</figcaption></figure>
  <div class="grid2">
    <div><h3>Other mechanisms</h3>{tbl(["Mechanism", "Behaviour"], [("Back to normal", "Line with active=0; back-to-normal SMS with the value at that moment; incident closed"), ("Repeat", "One Settings switch, off by default: every 1–30 min, up to 1–20 times, while open"), ("MConex ack lines", "Read and ignored; only back to normal closes an incident"), ("SMS time", "From the alarm log, not the gateway clock"), ("Flood guard", "More than 10 new alarms in one read → one summary SMS per person"), ("First start", "Begins at the end of today's file: history is not texted")])}</div>
  </div>
</section>

<section id="states">
  <div class="sec-head"><span class="sec-no">03</span><div><h2>Incident states</h2>
  <p class="lead">Every alarm occurrence is one incident. Only open incidents repeat, if repeat is switched on.</p></div></div>
  <figure><div class="scroll">{states()}</div>
  <figcaption>The scheduler tick checks open incidents whose next_action_at has passed, every 10 seconds.</figcaption></figure>
</section>

<section id="erd">
  <div class="sec-head"><span class="sec-no">04</span><div><h2>Entity relationship diagram</h2>
  <p class="lead">Nine tables in four roles. Colours mark the role; lines run from the referenced key (bar) to the foreign key (crow's foot).</p></div></div>
  <figure><div class="scroll">{erd()}</div>
  <figcaption>Contacts and groups are many-to-many through group_members. Rules pick groups through rule_groups. Incidents point to the rule that matched (null when unrouted); messages point to their incident (null for tests and flood summaries).</figcaption></figure>
  <h3>What a delete takes with it</h3>
  {tbl(["Delete", "Effect"], [("Contact", "removed from all groups (cascade)"), ("Group", "removed from rules (cascade)"), ("Rule", "group links deleted; old incidents keep their data, rule_id → NULL"), ("Incident", "not deletable in the console; messages would keep their data, incident_id → NULL")])}
</section>

<section id="schema">
  <div class="sec-head"><span class="sec-no">05</span><div><h2>Schema in detail</h2>
  <p class="lead">SQLite, in one file next to the program: smsgw.db. Tables are created at startup. All times are stored in UTC.</p></div></div>
  {data_dict()}
</section>

<section id="routes">
  <div class="sec-head"><span class="sec-no">06</span><div><h2>Routes</h2>
  <p class="lead">Server-rendered pages and form posts; three machine endpoints. Sessions last 12 h (SameSite=Strict).</p></div></div>
  {routes_html}
  <h3>Router API used (RutOS 7)</h3>
  {tbl(["Call", "When"], [("POST /api/login → bearer token", "before sending; again on HTTP 401"), ("POST /api/messages/actions/send {{data: {{number, message, modem}}}}", "each SMS"), ("GET /api/modems/status", "once a minute, for the health panel")], (0,))}
</section>

<section id="config">
  <div class="sec-head"><span class="sec-no">07</span><div><h2>Configuration</h2>
  <p class="lead">Edited on the Settings page and saved to config.json next to the exe. Priority: environment variables, then config.json, then .env (development). Applied at once except the web port.</p></div></div>
  {tbl(["Key", "Default", "Notes"], CONFIG, (0, 1))}
  <div class="risk">config.json holds the router and database passwords and the secrets. Keep the folder readable by Administrators and SYSTEM only.</div>
</section>

<section id="logs">
  <div class="sec-head"><span class="sec-no">08</span><div><h2>Logs and monitoring</h2>
  <p class="lead">logs\\gateway.log next to the exe, rotated at 5 MB, 5 old files kept. The Overview page and GET /healthz show the same health.</p></div></div>
  {logs_html}
</section>

<section id="deploy">
  <div class="sec-head"><span class="sec-no">09</span><div><h2>Deploy plan · Windows</h2>
  <p class="lead">Seven steps. Full commands are in gateway/README.md; DJP checks and cut-over are in docs/DEPLOY-WINDOWS.md.</p></div></div>
  <ol class="phases">{deploy_html}</ol>
  <div class="risk"><b>Check first:</b> the RUT240 is cabled to the development PC at 192.168.1.1, while the MConex PC is on Wi-Fi 192.168.55.x. The MConex PC must reach the router before anything can be sent. The exe has not been built on Windows yet; the runbook has a run-from-source fallback. The 2012 gateway may still run on that PC: switch it off only after phase 6 passes.</div>
  <h3>Rollback</h3>
  <p>Start Menu → SMS Gateway → Uninstall SMS Gateway, move the old startup shortcuts back, reboot. Nothing in the MConex project is changed by the gateway.</p>
</section>

<footer><span>© 2026 PT Cube Teknologi Indonesia. All rights reserved.</span><span class="mono">docs/PROJECT.md · docs/DEPLOY-WINDOWS.md</span></footer>
</div>
</body>
</html>
'''
open(OUT, "w", encoding="utf-8").write(PAGE)
print("wrote", OUT, len(PAGE))
