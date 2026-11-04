import base64, sys
from pathlib import Path
FONTS = Path(__file__).resolve().parents[2] / "gateway" / "app" / "static" / "fonts"
faces = ""
for fam, f, w in (("Plex","ibm-plex-sans-400",400),("Plex","ibm-plex-sans-500",500),("Plex","ibm-plex-sans-600",600),("PlexMono","ibm-plex-mono-400",400),("PlexMono","ibm-plex-mono-500",500)):
    faces += f"@font-face{{font-family:{fam};font-weight:{w};src:url(data:font/woff2;base64,{base64.b64encode((FONTS/(f+'.woff2')).read_bytes()).decode()}) format('woff2')}}\n"

MSG = "04/11/2026 09:47 (DJP)\nT2 Lo Alarm DC lama > Alarm\nValue: 16"
assert len(MSG) == 60

def box(x, w, title, sub, cls=""):
    return (f'<rect class="node {cls}" x="{x}" y="40" width="{w}" height="84"/>'
            f'<text class="t" x="{x+w/2}" y="76" text-anchor="middle">{title}</text>'
            f'<text class="s" x="{x+w/2}" y="100" text-anchor="middle">{sub}</text>')
def link(cx, kind, a, b, c=""):
    dash = ' stroke-dasharray="6 5"' if kind == "seen" else ""
    cls = "ln" + (" key" if kind == "key" else "")
    return (f'<path class="{cls}" d="M{cx-20} 82 H{cx+20}" marker-end="url(#a)"{dash}/>'
            f'<text class="lb{" keyt" if kind=="key" else ""}" x="{cx}" y="158" text-anchor="middle">{a}</text>'
            f'<text class="s" x="{cx}" y="178" text-anchor="middle">{b}</text>'
            f'<text class="s" x="{cx}" y="196" text-anchor="middle">{c}</text>')
MAP = f'''<svg viewBox="0 0 1100 214" role="img" aria-label="Path of an alarm: alarm log file to gateway, HTTPS with JSON to the RUT240 router, then inside the router to its EC25-EC modem, over the cellular network to Telkomsel, and as an SMS to the phone.">
<defs><marker id="a" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M0 0 L10 5 L0 10 z" class="ar"/></marker></defs>
{box(0,150,"Alarm log","alYYMMDD.alh","store")}{box(190,150,"SMS Gateway","sms-gateway.exe","key")}{box(380,150,"RUT240 API","RutOS 7, port 443")}{box(570,150,"EC25-EC modem","inside the router","later")}{box(760,150,"Telkomsel","SMS service","later")}{box(950,150,"Phone","recipient","later")}
{link(170,"seen2","File read","UTF-16 LE text","| separated fields")}{link(360,"key","HTTPS + JSON","HTTP/1.1, TLS 1.3","one request per phone")}{link(550,"seen","Router firmware","not visible","to the gateway")}{link(740,"seen","Cellular radio","LTE or GSM","standard SMS")}{link(930,"seen","SMS","text on the phone","")}
</svg>'''

GW, RT, NET = 170, 650, 980
def arrow(y, x1, x2, label, sub="", cls=""):
    mid = (x1 + x2) / 2
    dash = ' stroke-dasharray="6 5"' if "seen" in cls else ""
    s = f'<path class="ln {cls}" d="M{x1} {y} H{x2}" marker-end="url(#b)"{dash}/><text class="m" x="{mid}" y="{y-8}" text-anchor="middle">{label}</text>'
    if sub: s += f'<text class="s" x="{mid}" y="{y+18}" text-anchor="middle">{sub}</text>'
    return s
def band(y, h, text):
    return f'<rect class="band" x="10" y="{y}" width="1080" height="{h}"/><text class="bl" x="184" y="{y+20}">{text}</text>'
SEQ = f'''<svg viewBox="0 0 1100 690" role="img" aria-label="Message sequence. Gateway logs in and receives a token, sends one request per SMS, logs in again and resends when the token has expired, and checks modem status once a minute.">
<defs><marker id="b" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M0 0 L10 5 L0 10 z" class="ar"/></marker></defs>
{band(44,134,"LOG IN: first use, or after a 401")}{band(186,146,"SEND: one request for each phone number")}{band(340,210,"TOKEN EXPIRED: the send is repeated once with a new token")}{band(558,118,"HEALTH CHECK: once a minute")}
<text class="t" x="{GW}" y="24" text-anchor="middle">SMS Gateway</text><text class="t" x="{RT}" y="24" text-anchor="middle">RUT240 REST API</text><text class="t" x="{NET}" y="24" text-anchor="middle">Modem to phone</text>
<path class="life" d="M{GW} 34 V680"/><path class="life" d="M{RT} 34 V680"/><path class="life" d="M{NET} 34 V680" stroke-dasharray="3 5"/>
{arrow(96,GW,RT,"POST /api/login","JSON: username, password")}
{arrow(150,RT,GW,"200 OK","token, expires: 299 seconds")}
{arrow(238,GW,RT,"POST /api/messages/actions/send","Authorization: Bearer token. JSON: data.number, data.message, data.modem","key")}
{arrow(258,RT,NET,"SMS","","seen")}
{arrow(304,RT,GW,"200 OK, success: true","gateway marks the message sent")}
{arrow(392,GW,RT,"POST /api/messages/actions/send","old token")}
{arrow(442,RT,GW,"401 Unauthorized","code 123, Expired bearer token")}
{arrow(488,GW,RT,"POST /api/login, then send again","new token")}
{arrow(532,RT,GW,"200 OK","")}
{arrow(608,GW,RT,"GET /api/modems/status","Authorization: Bearer token")}
{arrow(656,RT,GW,"200 OK","pinstate, netstate, state, oper, conntype, signal, rsrp")}
</svg>'''

def code(title, status, body):
    return f'<figure class="code"><figcaption><span>{title}</span><span class="st {status[0]}">{status[1]}</span></figcaption><pre>{body}</pre></figure>'

HTML = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SMS Gateway: how a message reaches the modem</title><style>
%%FACES%%
:root{--paper:#f6f6f4;--surface:#fff;--ink:#111;--ink2:#4a4a46;--ink3:#73736e;--rule:#ddddd8;--strong:#b7b7b1;--accent:#1f4fd8;--green:#16693a;--amber:#8a5200;--violet:#5b3cc4;--red:#b42318}
*{box-sizing:border-box}html,body{margin:0}body{background:var(--paper);color:var(--ink);font:15px/1.55 Plex,system-ui,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:0 28px 48px}header{border-bottom:2px solid var(--ink);padding:44px 0 22px}.eyebrow{font:500 12px/1 PlexMono,monospace;letter-spacing:.1em;text-transform:uppercase;color:var(--ink3);margin:0 0 12px}
h1{font-size:36px;line-height:1.12;margin:0;letter-spacing:-.02em;font-weight:600}.lead{font-size:17px;color:var(--ink2);max-width:75ch;margin:12px 0 0}
section{padding:32px 0 8px}h2{font-size:22px;font-weight:600;letter-spacing:-.01em;margin:0 0 6px}h2 small{font:500 13px PlexMono,monospace;color:var(--ink3);margin-right:12px}section>p{color:var(--ink2);max-width:85ch;margin:0 0 16px}
.facts{display:grid;grid-template-columns:repeat(4,1fr);border:1px solid var(--rule);background:var(--surface);margin-top:24px}.fact{padding:16px 18px;border-right:1px solid var(--rule)}.fact:last-child{border:0}.fact b{display:block;font-size:19px;font-weight:600;line-height:1.25}.fact span{font-size:13px;color:var(--ink3)}
.panel{background:var(--surface);border:1px solid var(--rule);padding:18px 20px}svg{display:block;width:100%;height:auto;font-family:Plex,sans-serif}
.node{fill:var(--surface);stroke:var(--ink);stroke-width:1.3}.node.key{stroke:var(--accent);stroke-width:2.4}.node.store{fill:#f1f1ec}.node.later{stroke:var(--strong);stroke-dasharray:5 4}
.t{font-size:15px;font-weight:600;fill:var(--ink)}.s{font-size:13px;fill:var(--ink3)}.lb{font-size:14px;font-weight:600;fill:var(--ink2)}.keyt{fill:var(--accent)}.m{font:500 14px PlexMono,monospace;fill:var(--ink)}.bl{font:500 11.5px PlexMono,monospace;letter-spacing:.05em;fill:var(--ink3)}
.ln{fill:none;stroke:var(--ink2);stroke-width:1.5}.ln.key{stroke:var(--accent);stroke-width:2.4}.ar{fill:var(--ink2)}.life{stroke:var(--strong);stroke-width:1}.band{fill:#f7f7f4;stroke:none}
.legend{display:flex;gap:26px;flex-wrap:wrap;font-size:13px;color:var(--ink2);margin-top:12px}.legend i{display:inline-block;width:30px;vertical-align:middle;margin-right:8px;border-top:2.4px solid var(--accent)}.legend i.d{border-top:2px dashed var(--ink3)}
.steps{display:grid;grid-template-columns:190px minmax(0,1fr);background:var(--surface);border:1px solid var(--rule)}.steps>div{padding:13px 18px;border-bottom:1px solid var(--rule);min-width:0}.steps>div:nth-last-child(-n+2){border-bottom:0}.steps .k{font-weight:600}.steps .k small{display:block;font-weight:400;font-size:12.5px;color:var(--ink3);line-height:1.35;margin-top:2px}
.mono,pre{font:13.5px/1.6 PlexMono,monospace}.mono{overflow-wrap:anywhere}.time{color:var(--accent);font-weight:500;border-bottom:2px solid var(--accent)}.msg{color:var(--green);font-weight:500;border-bottom:2px solid var(--green)}.val{color:var(--amber);font-weight:500;border-bottom:2px solid var(--amber)}.site{color:var(--violet);font-weight:500;border-bottom:2px dotted var(--violet)}.dim{color:var(--ink3)}
.key-row{display:flex;gap:20px;flex-wrap:wrap;font-size:13px;margin:0 0 12px;color:var(--ink2)}
.grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}figure.code{margin:0;background:var(--surface);border:1px solid var(--rule);break-inside:avoid;min-width:0}figure.code figcaption{display:flex;justify-content:space-between;gap:10px;padding:9px 14px;border-bottom:1px solid var(--rule);font-weight:600;font-size:13.5px}.st{font:500 11.5px PlexMono,monospace;padding:2px 7px;white-space:nowrap}.st.req{color:var(--accent);background:#eaf0ff}.st.ok{color:var(--green);background:#e5f3ea}.st.bad{color:var(--red);background:#fbeae8}.st.gen{color:var(--amber);background:#faf0dd}pre{margin:0;padding:12px 14px;white-space:pre-wrap;overflow-wrap:anywhere}
.span2{grid-column:1/-1}table{width:100%;border-collapse:collapse;background:var(--surface);border:1px solid var(--rule)}th{font:500 11.5px PlexMono,monospace;letter-spacing:.05em;text-transform:uppercase;color:var(--ink3);text-align:left}th,td{padding:9px 14px;border-bottom:1px solid var(--rule);vertical-align:top;font-size:14px}tr:last-child td{border-bottom:0}td code,p code,li code{font:13px PlexMono,monospace;background:#f1f1ec;padding:1px 4px}
h3{font-size:15px;font-weight:600;margin:0 0 8px}.note{background:var(--surface);border:1px solid var(--rule);border-left:3px solid var(--amber);padding:12px 16px;margin-top:16px;font-size:14px;color:var(--ink2);break-inside:avoid}footer{border-top:1px solid var(--rule);margin-top:30px;padding-top:14px;display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap;font-size:13px;color:var(--ink3)}
@media screen and (max-width:820px){.wrap{padding:0 16px 40px}h1{font-size:28px}.facts,.grid2,.steps{grid-template-columns:minmax(0,1fr)}.fact{border-right:0;border-bottom:1px solid var(--rule)}svg{min-width:760px}.panel{overflow-x:auto}.steps>div{border-bottom:0}table{display:block;overflow-x:auto}}
@page{size:A4 landscape;margin:11mm 12mm 14mm}@media print{body{background:#fff;font-size:12.5px}.wrap{max-width:none;padding:0}header{padding-top:0}section{padding-top:18px;break-inside:auto}h2{break-after:avoid}.panel,.steps,table{break-inside:avoid}.pb{break-before:page}.panel{padding:10px 12px}.panel svg.tall{max-height:141mm;width:auto;margin:0 auto}pre{font-size:11.5px;line-height:1.42;padding:9px 12px}figure.code figcaption{padding:6px 12px}.grid2{gap:10px}}
</style></head><body><div class="wrap">
<header><p class="eyebrow">SMS Alarm Gateway · Technical reference · Site DJP</p><h1>How a message reaches the modem</h1>
<p class="lead">The gateway never talks to the modem directly. It sends an HTTPS request with a JSON body to the RUT240 router's REST API, and the router and its modem send the SMS.</p>
<div class="facts"><div class="fact"><b>HTTPS, TLS 1.3</b><span>HTTP/1.1 on port 443</span></div><div class="fact"><b>REST + JSON</b><span>UTF-8, one POST per phone number</span></div><div class="fact"><b>Bearer token</b><span>From /api/login, valid 299 seconds</span></div><div class="fact"><b>3 parameters</b><span>number, message, modem</span></div></div></header>

<section><h2><small>01</small>The path</h2><p>Only the blue link is the gateway's protocol. After the router accepts the request, the gateway has no view of what happens next.</p>
<div class="panel">%%MAP%%<div class="legend"><span><i></i>Gateway protocol, captured from this router on 4 Nov 2026</span><span><i class="d"></i>Handled by the router and network, not visible to the gateway</span></div></div></section>

<section class="pb"><h2><small>02</small>From alarm line to payload</h2><p>A real alarm line from <code>al261104.alh</code>, turned into the JSON body with the current SMS template. Matching colors show where each value comes from.</p>
<div class="key-row"><span><span class="time">time</span></span><span><span class="site">site</span></span><span><span class="msg">message</span></span><span><span class="val">value</span></span></div>
<div class="steps">
<div class="k">1. Alarm line<small>Fields separated by |, numbered from 0</small></div><div class="mono"><span class="dim">005|</span><span class="time">04/11/2026|09:47:49.420</span><span class="dim">|rT2|</span><span class="msg">T2 Lo Alarm DC lama</span><span class="dim">|1|1|</span><span class="val">16.000000</span><span class="dim">|1|0|a|4|1|||||support||support|DESKTOP-HM33682|16.000000|</span><span class="time">-420</span><span class="dim">|0|49:0:0:4|||</span></div>
<div class="k">2. Values used<small>Fields 1, 2, 22, 4 and 7</small></div><div>Time <span class="time">09:47:49.420</span> at offset <span class="time">-420</span> (UTC+7) · Message <span class="msg">T2 Lo Alarm DC lama</span> · Value <span class="val">16.000000</span>, shortened to <span class="val">16</span> · Site <span class="site">DJP</span> from Settings</div>
<div class="k">3. SMS template<small>Settings, Alerts</small></div><div class="mono"><span class="time">{time}</span> (<span class="site">{site}</span>)<br><span class="msg">{message}</span> &gt; Alarm<br>Value: <span class="val">{value}</span></div>
<div class="k">4. SMS text<small>60 characters; the time keeps minutes only</small></div><div class="mono"><span class="time">04/11/2026 09:47</span> (<span class="site">DJP</span>)<br><span class="msg">T2 Lo Alarm DC lama</span> &gt; Alarm<br>Value: <span class="val">16</span></div>
<div class="k">5. JSON body<small>125 bytes; line breaks become \\n. Number is an example</small></div><div class="mono">{"data":{"number":"+6281234567890","message":"<span class="time">04/11/2026 09:47</span> (<span class="site">DJP</span>)\\n<span class="msg">T2 Lo Alarm DC lama</span> &gt; Alarm\\nValue: <span class="val">16</span>","modem":"1-1"}}</div>
</div></section>

<section class="pb"><h2><small>03</small>The conversation</h2><p>The gateway reuses one token until the router rejects it, then logs in again and repeats the request once.</p><div class="panel">%%SEQ%%</div></section>

<section class="pb"><h2><small>04</small>Requests and responses</h2><p>Secrets are masked. Request bytes were built by the gateway's own HTTP client, without sending an SMS. Responses marked <b>captured</b> came from this router.</p>
<div class="grid2">
%%C1%%%%C2%%%%C3%%%%C4%%%%C5%%%%C6%%
</div></section>

<section class="pb"><h2><small>05</small>Parameters</h2><p>Everything the router receives for one SMS.</p>
<table><thead><tr><th>Parameter</th><th>Location</th><th>Type</th><th>Value</th><th>Source</th></tr></thead><tbody>
<tr><td><code>Authorization</code></td><td>Header</td><td>Text</td><td><code>Bearer &lt;token&gt;</code></td><td><code>data.token</code> from <code>/api/login</code></td></tr>
<tr><td><code>Content-Type</code></td><td>Header</td><td>Text</td><td><code>application/json</code></td><td>Set by the HTTP client</td></tr>
<tr><td><code>data.number</code></td><td>JSON body</td><td>String</td><td>International format: <code>+6281234567890</code></td><td>Contact, converted from <code>08…</code> or <code>62…</code> when saved</td></tr>
<tr><td><code>data.message</code></td><td>JSON body</td><td>String</td><td>UTF-8 text, line breaks as <code>\\n</code>. Templates are limited to 300 characters on the Settings page</td><td>Filled SMS template</td></tr>
<tr><td><code>data.modem</code></td><td>JSON body</td><td>String</td><td><code>1-1</code>, this router's internal modem</td><td>Settings, Modem ID</td></tr>
</tbody></table>
<div class="grid2" style="margin-top:22px"><div><h3>Router response fields used</h3><table><thead><tr><th>Field</th><th>Meaning to the gateway</th></tr></thead><tbody>
<tr><td><code>success</code></td><td><code>true</code>: the message is marked sent. <code>false</code>: it counts as a failed attempt</td></tr>
<tr><td><code>data.token</code></td><td>Login token, reused for later requests</td></tr>
<tr><td><code>errors[].error</code></td><td>Reason, stored on the Messages page</td></tr>
<tr><td><code>netstate</code></td><td>Starts with <code>Registered</code>: the modem can send SMS. Otherwise <code>/healthz</code> returns 503</td></tr>
</tbody></table></div>
<div><h3>When sending fails</h3><table><thead><tr><th>Result</th><th>What the gateway does</th></tr></thead><tbody>
<tr><td>401</td><td>Logs in again and repeats the request once</td></tr>
<tr><td><code>success: false</code></td><td>Saves the router's reason and retries later</td></tr>
<tr><td>No answer in 15 s, or no connection</td><td>Saves <code>Router not reachable</code> and retries later. A timeout doesn't prove the SMS wasn't sent, so a retry can send it twice</td></tr>
<tr><td>Retry schedule</td><td>After 30 s, 1, 2, 5 and 10 min. The 6th failure marks it <code>failed</code>; retry it by hand on Messages</td></tr>
</tbody></table></div></div></section>

<section><h2><small>06</small>Good to know</h2><div class="grid2"><div><h3>Security</h3><table><tbody>
<tr><td>Encrypted</td><td>Password, token, phone number and text all travel inside TLS</td></tr>
<tr><td>Certificate</td><td>Not verified by default, because the router's certificate is self-signed (<code>rut_verify_tls = false</code>). The gateway can't prove it's talking to the real router, so keep this link on a trusted network</td></tr>
</tbody></table></div>
<div><h3>"Sent" means accepted by the router</h3><table><tbody>
<tr><td>Status</td><td><code>sent</code> means the router returned <code>success: true</code>. The gateway receives no delivery receipt from the phone</td></tr>
<tr><td>SMS size (GSM standard)</td><td>Plain text fits 160 characters in one SMS, 153 per part when longer. A character outside the GSM alphabet can reduce that to 70 and 67. The router does this encoding; it wasn't measured here</td></tr>
</tbody></table></div></div>
<div class="note"><b>Not captured:</b> the successful send response shown in section 4 comes from the gateway's test data, to avoid sending an extra SMS. The live sends on 4 Nov returned HTTP 200 and were marked sent, and both arrived on the test phone. The steps inside the router are also not visible, and are described from the GSM standard.</div>
</section>
<section class="pb"><h2><small>07</small>Inbox: reading the SIM</h2><p><b>Messages → Inbox</b> uses three more calls, with the same token. Received SMS are read live from the router, never stored in the gateway, and never acted on: the gateway stays one-way.</p>
<table><thead><tr><th>Call</th><th>When</th><th>Data</th></tr></thead><tbody>
<tr><td><code>GET /api/messages/status</code></td><td>The page opens</td><td>List of <code>id</code>, <code>sender</code>, <code>message</code>, <code>modem_id</code>, <code>status</code>, <code>date</code></td></tr>
<tr><td><code>GET /api/messages/storage/status</code></td><td>The page opens</td><td><code>used</code> and <code>total</code> SIM slots. The page warns at 80% full, because the router may delete old messages to make room</td></tr>
<tr><td><code>POST /api/messages/actions/remove_messages</code></td><td>Delete or Delete all, after a confirmation</td><td><code>{"data":{"modem_id":"1-1","sms_id":[1,0]}}</code>. It can't be undone</td></tr>
</tbody></table>
<h3 style="margin-top:22px">SIM credit</h3><p><b>Settings → SIM credit</b> sends the fixed code from <code>balance_ussd</code> with <code>POST /api/modems/1-1/actions/send_ussd</code> and the body <code>{"data":{"ussd":"*888#"}}</code>. The operator's reply comes back in <code>data.response</code>, and can take up to a minute.</p></section>
<footer><span>© 2026 PT Cube Teknologi Indonesia. All rights reserved.</span><span>Router firmware RUT2_R_00.07.06.15 · Modem EC25-EC · Captured 4 Nov 2026</span></footer>
</div></body></html>"""
C1 = code("Log in: request", ("req","REQUEST"), 'POST /api/login HTTP/1.1\nHost: 192.168.1.1\nContent-Type: application/json\nContent-Length: 37\n\n{"username":"USER","password":"PASS"}')
C2 = code("Log in: response", ("ok","200 · CAPTURED"), '{\n  "success": true,\n  "data": {\n    "username": "***",\n    "token": "***",\n    "expires": 299\n  }\n}')
C3 = code("Send SMS: request", ("req","REQUEST"), 'POST /api/messages/actions/send HTTP/1.1\nHost: 192.168.1.1\nAuthorization: Bearer ***\nContent-Type: application/json\nContent-Length: 125\n\n{"data":{\n  "number": "+6281234567890",\n  "message": "04/11/2026 09:47 (DJP)\\nT2 Lo Alarm DC lama &gt; Alarm\\nValue: 16",\n  "modem": "1-1"\n}}\n\nShown with spaces for reading; the real body is one line.')
C4 = code("Send SMS: response", ("gen","200 · TEST DATA"), '{\n  "success": true,\n  "data": { "sms_used": 1 }\n}\n\nThe gateway only reads "success".')
C5 = code("Modem status: GET /api/modems/status", ("ok","200 · CAPTURED, SHORTENED"), '{ "data": [ {\n  "id": "1-1", "name": "Internal modem", "model": "EC25-EC",\n  "pinstate": "Inserted", "simstate": "Inserted",\n  "netstate": "Registered, home", "state": "Connected",\n  "oper": "Telkomsel", "conntype": "4G (LTE)", "band": "LTE B1",\n  "signal": -87, "rsrp": -118, "sinr": 0\n} ] }')
C6 = code("Errors", ("bad","401 · CAPTURED"), 'Expired or invalid token:\n{"success":false,"errors":[{"source":"Authorization",\n "code":123,"error":"Expired bearer token"}]}\n\nWrong username or password:\n{"success":false,"errors":[{"source":"Authorization",\n "code":120,"error":"Login failed"}]}')
out = HTML.replace("%%FACES%%", faces).replace("%%MAP%%", MAP).replace("%%SEQ%%", SEQ.replace('<svg ', '<svg class="tall" ',1))
for k, v in (("C1",C1),("C2",C2),("C3",C3),("C4",C4),("C5",C5),("C6",C6)): out = out.replace(f"%%{k}%%", v)
Path(sys.argv[1]).write_text(out, encoding="utf-8"); print("wrote", sys.argv[1], len(out))
