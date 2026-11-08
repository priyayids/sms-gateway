"""Local preview of the DJP theme with made-up data. Fake router, workers off: it can't send an SMS or read AVEVA."""
import json, os, shutil, sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "work"
shutil.rmtree(WORK, ignore_errors=True)
(WORK / "project" / "Database").mkdir(parents=True)
(WORK / "project" / "Alarm").mkdir()
(WORK / "project" / "Database" / "tagl.txt").write_text("")
(WORK / "config.json").write_text(json.dumps({
    "site_name": "DJP", "project_path": str(WORK / "project"), "rut_url": "https://192.168.1.1", "rut_user": "smsgw",
    "rut_password": "mockup", "session_secret": "mockup-only", "demo_login": ""}))
os.environ.update(SMSGW_HOME=str(WORK), RUN_WORKERS="false")
sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app import db, web  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Contact, Group, Incident, Message, Rule, User  # noqa: E402
from app.rut240 import Rut240  # noqa: E402
from app.workers import health, utcnow  # noqa: E402

assert Path(web.__file__).is_relative_to(ROOT), "must run the copy, not the project"
PASSWORD = "mockup-preview"
GOOD_ROUTER = {"sim": "Inserted", "state": "Connected", "netstate": "Registered, home", "registered": True,
               "operator": "Telkomsel", "network": "4G (LTE)", "signal_dbm": -71, "rsrp_dbm": -98}


def refuse(self, *a, **k):
    raise AssertionError("the mockup must never call a router")


Rut240._call = refuse
now = utcnow()
Rut240.inbox = lambda self: {"used": 3, "total": 50, "messages": [
    {"key": f"{i}|d|s", "id": i, "date": (now - timedelta(hours=h)).astimezone(web.settings.tz).strftime("%Y-%m-%d %H:%M:%S"), "sender": s, "message": m, "status": st}
    for i, h, s, m, st in [(3, 2, "+6281200000011", "Diterima, teknisi menuju ruang server.", "read"),
                           (2, 26, "TELKOMSEL", "Sisa pulsa Anda Rp 48.500. Aktif s.d. 30-12-2026.", "read"),
                           (1, 75, "+6281200000012", "Mohon info status suhu DC lama.", "read")]]}


def seed():
    db.init_db()
    with db.SessionLocal() as s:
        s.add(User(username="admin", password_hash=web.hasher.hash(PASSWORD)))
        people = [Contact(name=n, phone=f"+62812000000{i:02d}", active=a) for i, (n, a) in enumerate(
            [("Operator Shift A", True), ("Operator Shift B", True), ("Teknisi HVAC", True), ("Teknisi Listrik", True),
             ("Supervisor Fasilitas", True), ("Manajer Data Center", True), ("Cadangan (nonaktif)", False)], 11)]
        s.add_all(people)
        groups = [Group(name="Operator", description="Ruang kontrol, 24 jam", members=people[:2]),
                  Group(name="Teknisi", description="HVAC dan listrik", members=people[2:4]),
                  Group(name="Manajemen", description="Eskalasi", members=people[4:6])]
        s.add_all(groups)
        rows = [("rT1", "T1 Hi Alarm DC baru", "Suhu DC baru", [0, 1]), ("rT2", "T2 Hi Alarm DC lama", "Suhu DC lama", [0, 1, 2]),
                ("rT2", "T2 Lo Alarm DC lama", "Suhu DC lama", [0]), ("rH1", "RH1 Hi Alarm DC baru", "Kelembapan DC baru", [0, 1]),
                ("rH2", "RH2 Hi Alarm DC lama", "Kelembapan DC lama", [0]), ("rLeak1", "Water Leak Ruang UPS", "Sensor air", [0, 1, 2]),
                ("rUps1", "UPS On Battery", "UPS utama", [0, 1, 2]), ("rUps2", "UPS Low Battery", "UPS utama", [0, 1, 2]),
                ("rAc1", "AC Presisi 1 Fault", "Unit AC 1", [1]), ("rAc2", "AC Presisi 2 Fault", "Unit AC 2", [1]),
                ("rFire", "Fire Panel Alarm", "Panel kebakaran", [0, 1, 2]), ("rDoor1", "Pintu Ruang Server Terbuka", "Akses pintu", [])]
        rules = {}
        for tag, msg, desc, g in rows:
            rules[msg] = Rule(tag=tag, message=msg, description=desc, enabled=True, in_project=True, groups=[groups[i] for i in g])
        s.add_all(rules.values())
        s.flush()
        n = utcnow()
        incidents = [("T2 Hi Alarm DC lama", "28.4", 18, None, "open"), ("Water Leak Ruang UPS", "1", 47, None, "open"), ("RH1 Hi Alarm DC baru", "71.2", 130, None, "open"),
                     ("UPS On Battery", "1", 300, 288, "closed"), ("T1 Hi Alarm DC baru", "27.8", 900, 860, "closed"), ("AC Presisi 1 Fault", "1", 1500, 1380, "closed"),
                     ("T2 Lo Alarm DC lama", "17.6", 2900, 2850, "closed"), ("Pintu Ruang Server Terbuka", "1", 75, None, "unrouted"), ("Pintu Ruang Server Terbuka", "1", 3100, 3090, "unrouted")]
        made = []
        for msg, val, ago, norm, state in incidents:
            r = rules[msg]
            i = Incident(rule_id=r.id, tag=r.tag, message=msg, value=val, raised_at=n - timedelta(minutes=ago), state=state,
                         normalized_at=n - timedelta(minutes=norm) if norm else None, last_notified_at=n - timedelta(minutes=ago))
            s.add(i)
            made.append((i, r, ago, norm))
        s.flush()
        msgs = []
        for i, r, ago, norm in made:
            for g in r.groups:
                for phone in g.phones():
                    when = n - timedelta(minutes=ago) + timedelta(seconds=4)
                    t = when.astimezone(web.settings.tz).strftime("%d/%m/%Y %H:%M:%S")
                    msgs.append(Message(incident_id=i.id, phone=phone, status="sent", attempts=1, created_at=when, sent_at=when,
                                  body=f"{t} (DJP)\n{i.message} > Alarm\nValue: {i.value}"))
                    if norm:
                        w2 = n - timedelta(minutes=norm)
                        t2 = w2.astimezone(web.settings.tz).strftime("%d/%m/%Y %H:%M:%S")
                        msgs.append(Message(incident_id=i.id, phone=phone, status="sent", attempts=1, created_at=w2, sent_at=w2,
                                      body=f"{t2} (DJP)\n{i.message} > Normalise\nValue: {i.value}"))
        first = made[0][0]
        msgs.append(Message(incident_id=first.id, phone="+6281200000015", status="failed", attempts=6, created_at=n - timedelta(minutes=17),
                      error="Router not reachable: read operation timed out", body=f"(DJP)\n{first.message} > Alarm\nValue: {first.value}"))
        msgs.append(Message(incident_id=made[1][0].id, phone="+6281200000016", status="queued", attempts=1, created_at=n - timedelta(minutes=1),
                      next_attempt_at=n + timedelta(minutes=1), body=f"(DJP)\n{made[1][0].message} > Alarm\nValue: {made[1][0].value}"))
        s.add_all(sorted(msgs, key=lambda m: m.created_at))
        s.commit()


@app.middleware("http")
async def keep_health_fresh(request, call_next):
    if not getattr(app.state, "degraded", False):
        health.update(alarm_dir_ok=True, watcher_at=utcnow(), router=GOOD_ROUTER)
        health.pop("router_error", None)
    else:
        health.update(alarm_dir_ok=True, watcher_at=utcnow(), router=None, router_error="Router not reachable: connection timed out")
    return await call_next(request)


@app.get("/__mock/state")
def set_state(degraded: int = 0):
    app.state.degraded = bool(degraded)
    return {"degraded": app.state.degraded}


seed()
uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning", log_config=None)
