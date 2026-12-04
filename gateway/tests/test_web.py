from datetime import datetime, timedelta, timezone
from io import BytesIO

import json
import os
import re

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select

from app.main import app
from app.models import Incident, Message, User
from app.settings import settings
from app.web import hasher


@pytest.fixture
def client(s):
    s.add(User(username="admin", role="superadmin", password_hash=hasher.hash("password123")))
    s.commit()
    with TestClient(app) as c:
        yield c


def login(c):
    r = c.post("/login", data={"username": "admin", "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"


def test_pages_need_login(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    r = client.post("/login", data={"username": "admin", "password": "nope"}, follow_redirects=False)
    assert "Wrong" in r.headers["location"] or "Wrong" in client.get(r.headers["location"]).text


def test_admin_flow(client, s):
    login(client)
    for path in ("/", "/incidents", "/alarm-groups/summary", "/alarm-groups", "/people", "/messages", "/settings"):
        assert client.get(path).status_code == 200, path
    client.post("/groups", data={"name": "Ops"})
    client.post("/contacts", data={"name": "Ana", "phone": "0811-1111-1111"})
    assert "+6281111111111" in client.get("/people").text
    assert "already exists" in client.post("/contacts", data={"name": "Dup", "phone": "+6281111111111"}).text
    assert "invalid phone" in client.post("/contacts", data={"name": "Bad", "phone": "abc"}).text
    client.post("/groups/1/members", data={"contact_id": 1})
    from app.models import Group, Rule
    s.add(Rule(tag="rT2", groups=[s.get(Group, 1)]))
    s.commit()
    page = client.get("/alarm-groups/summary").text
    assert "rT2" in page and ">Ops<" in page and "Any message of this tag" in page
    client.post("/settings/test-sms", data={"phone": "08111111111", "text": "hi"})
    assert s.query(Message).filter_by(status="queued").count() == 1
    from app.settings import settings
    page = client.get("/settings").text
    assert "inbound-sms" not in page and "ACK" not in page  # one-way gateway: nothing to configure for replies
    assert not settings.rut_password or settings.rut_password not in page
    assert client.get("/incidents/999", follow_redirects=False).status_code == 303


def test_replies_and_web_ack_are_gone(client, s):
    assert client.post("/api/inbound-sms", data={"number": "+62811", "text": "ACK 1"}).status_code == 404
    login(client)
    s.add(Incident(tag="t", message="m", raised_at=datetime.now(timezone.utc), state="open"))
    s.commit()
    assert client.post("/incidents/1/ack").status_code == 404
    for path in ("/", "/incidents", "/incidents/1"):
        assert "Acknowledge" not in client.get(path).text, path
    assert "Escalat" not in client.get("/alarm-groups").text and "Escalat" not in client.get("/alarm-groups/summary").text


def test_healthz_reports_not_ok_without_watcher(client):
    r = client.get("/healthz")
    assert r.status_code == 503 and r.json()["ok"] is False


ROUTER = {"sim": "Inserted", "state": "Connected", "netstate": "Registered, home", "registered": True, "operator": "Telkomsel",
          "network": "4G (LTE)", "signal_dbm": -87, "rsrp_dbm": -123}


def test_healthz_follows_network_registration(client, monkeypatch):
    from app.web import health
    monkeypatch.setitem(health, "alarm_dir_ok", True)
    monkeypatch.setitem(health, "watcher_at", datetime.now(timezone.utc))
    monkeypatch.setitem(health, "router", ROUTER)
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["router"]["signal_dbm"] == -87
    login(client)
    page = client.get("/").text
    assert "Registered, home" in page and "-87 dBm" in page and "-123 dBm" in page and "Attention needed" not in page
    v = client.get("/api/changes").json()["v"]
    monkeypatch.setitem(health, "router", {**ROUTER, "signal_dbm": -90, "rsrp_dbm": "N/A", "network": "2G (GSM)"})
    assert client.get("/api/changes").json()["v"] == v  # signal noise must not re-render the pages
    assert "N/A dBm" not in client.get("/").text

    monkeypatch.setitem(health, "router", {**ROUTER, "state": "Disconnected", "netstate": "Searching", "registered": False})
    r = client.get("/healthz")
    assert r.status_code == 503 and r.json()["ok"] is False
    assert client.get("/api/changes").json()["v"] != v
    page = client.get("/").text
    assert "Searching" in page and "Attention needed" in page and "until the SIM registers" in page


TAGL = """// 20.00 - Application Tags
#3|rT2|0|2| |Temp Sensor Server Room 2|1|0| |
#Parameters
<[0]>|1|1|0|0|0|0.000000|0.000000|0.000000| |0| |
#Alarm
<[0]>|3|1|1|0.000000|0.000000| | | | | |2|2|0|1|0|T2 Hi Alarm DC lama|a|27.000000|4|0|1|0|T2 Lo Alarm DC lama|a|17.000000|
#History
<[0]>|1|1|1|0.000000|
#116|bPAC3ComAlr|0|0| | |1|0| |
#Alarm
<[0]>|3|0|1|0.000000|0.000000| | | | | |1|4|0|1|0|PAC 2.1.2 compressors are OFF DC lama|a|0.000000|
#1|rT1|0|2| |no alarms|1|0| |
#Alarm
"""


def test_import_project_alarms_and_assign_groups(client, s, tmp_path, monkeypatch):
    from app.models import Group, Rule
    from app.settings import settings
    (tmp_path / "Database").mkdir()
    (tmp_path / "Database" / "tagl.txt").write_bytes(TAGL.replace("\n", "\r\n").encode("utf-16"))  # MConex: UTF-16 + BOM
    monkeypatch.setattr(settings, "project_path", str(tmp_path))
    login(client)
    client.post("/groups", data={"name": "Ops"})
    assert "3 new, 0 updated, 0 existing" in client.post("/rules/import").text
    assert "0 new, 0 updated, 3 existing kept" in client.post("/rules/import").text
    rules = {r.message: r for r in s.scalars(select(Rule)).all()}
    assert rules["T2 Lo Alarm DC lama"].tag == "rT2" and rules["T2 Lo Alarm DC lama"].description == "Temp Sensor Server Room 2"
    assert "No group (3)" in client.get("/alarm-groups/summary").text
    lo, pac = rules["T2 Lo Alarm DC lama"].id, rules["PAC 2.1.2 compressors are OFF DC lama"].id
    ops = s.scalar(select(Group)).id
    # filtered view: only the PAC row was shown, so the T2 rows must stay untouched
    client.post("/alarm-groups", data={"shown": [pac], "cell": [f"{pac}:{ops}"], "q": "PAC"})
    client.post("/alarm-groups", data={"shown": [lo, pac], "cell": [f"{lo}:{ops}", f"{pac}:{ops}"]})
    client.post("/alarm-groups", data={"shown": [pac], "cell": []})
    s.expire_all()
    assert [g.name for g in s.get(Rule, lo).groups] == ["Ops"] and s.get(Rule, pac).groups == []
    assert "PAC 2.1.2" in client.get("/alarm-groups?q=pac").text and "T2 Lo" not in client.get("/alarm-groups?q=pac").text


def test_rules_is_a_read_only_summary(client, s):
    from app.models import Contact, Group, Rule
    login(client)
    ops = Group(name="Ops", members=[Contact(name="Ana", phone="+6281111111111"), Contact(name="Off", phone="+6282222222222", active=False)])
    hi = Rule(tag="rT2", message="T2 Hi", description="Server room", alarm_type=2, groups=[ops])
    s.add_all([hi, Rule(tag="rT3", message="T3 Lo", alarm_type=4), Rule(tag="rT4", message="old", in_project=False, groups=[ops])])
    s.flush()
    inc = Incident(rule_id=hi.id, tag="rT2", message="T2 Hi", raised_at=datetime(2026, 11, 26, 8, tzinfo=timezone.utc), state="closed")
    s.add(inc)
    s.flush()
    s.add_all([Message(incident_id=inc.id, phone="+6281111111111", body="x", status="sent"),
               Message(incident_id=inc.id, phone="+6281111111111", body="x", status="failed")])
    s.commit()
    page = client.get("/alarm-groups/summary").text
    row = page[page.index("T2 Hi"):].split("</tr>")[0]
    assert "Server room" in row and ">Hi<" in row and "26 Nov 2026, 15:00" in row and "badge closed" in row
    assert [x.strip() for x in re.findall(r'<td class="num">([^<]*)</td>', row)] == ["1", "1", "1"]  # 1 active recipient, 1 incident, 1 SMS sent
    assert "T3 Lo" not in page and "not in project" in page  # default tab: alarms that have a group
    assert "T3 Lo" in client.get("/alarm-groups/summary?show=none").text and "T2 Hi" not in client.get("/alarm-groups/summary?show=none").text
    assert "T3 Lo" not in client.get("/alarm-groups/summary?show=all&q=rT2").text
    assert 'method="post"' not in page.split("<main", 1)[1]  # nothing to save or edit here
    assert client.post("/rules", data={"tag": "x"}).status_code in (404, 405)
    assert 'href="/rules"' not in page and 'aria-current="page">Summary' in page and 'aria-current="page">Alarm groups' in page
    assert client.post(f"/rules/{hi.id}/delete").status_code in (404, 405)


def test_settings_saved_to_config_file(client, monkeypatch):
    import json
    from app import settings as cfg
    monkeypatch.setattr(cfg.settings, "site_name", cfg.settings.site_name)  # restore after the test
    login(client)
    form = {"site_name": "PLANT9", "site_tz": "Asia/Jakarta", "web_port": "8001",
            "alarm_start_at": "end", "rut_url": "https://192.168.1.1", "rut_modem": "1-1", "send_on_normal": "on",
            "repeat_interval_min": "10", "repeat_max": "3",
            "alarm_sms": cfg.settings.alarm_sms, "normal_sms": cfg.settings.normal_sms}
    assert "Settings saved" in client.post("/settings", data=form).text
    assert cfg.settings.site_name == "PLANT9" and not cfg.settings.rut_verify_tls
    assert cfg.settings.flood_threshold == 10 and "flood_threshold" not in client.get("/settings").text  # hidden, not reset
    saved = json.loads(cfg.CONFIG_FILE.read_text())
    assert saved["site_name"] == "PLANT9"
    assert "Not saved" in client.post("/settings", data={**form, "site_tz": "Mars/Base"}).text
    assert "Settings saved" in client.post("/settings", data={**form, "alarm_sms": "no id needed"}).text
    assert cfg.settings.alarm_sms == "no id needed"
    assert "unknown placeholder" in client.post("/settings", data={**form, "alarm_sms": "{id} {oops}"}).text
    assert cfg.settings.repeat_enabled is False  # off unless ticked
    assert "Settings saved" in client.post("/settings", data={**form, "repeat_enabled": "on", "repeat_interval_min": "30"}).text
    assert cfg.settings.repeat_enabled is True and cfg.settings.repeat_interval_min == 30
    for bad in ({"repeat_interval_min": "31"}, {"repeat_interval_min": "0"}, {"repeat_max": "0"}, {"repeat_max": "21"}):
        assert "Not saved" in client.post("/settings", data={**form, **bad}).text, bad
    assert cfg.settings.repeat_interval_min == 30
    client.post("/settings", data=form)  # back to off for the other tests
    assert cfg.settings.site_tz == "Asia/Jakarta"


def test_first_run_creates_default_admin_and_password_can_change(s):
    with TestClient(app) as c:
        assert {(u.username, u.role) for u in s.query(User)} == {("admin", "admin"), ("superadmin", "superadmin")}
        c.post("/login", data={"username": "admin", "password": "admin123"})
        assert "default password" in c.get("/").text and 'href="/settings"' not in c.get("/").text
        for path in ("/", "/incidents", "/alarm-groups"):  # nothing else opens until the default is changed
            r = c.get(path, follow_redirects=False)
            assert r.status_code == 303 and r.headers["location"].startswith("/account?"), path
        assert c.post("/contacts", data={"name": "X", "phone": "08111111111"}, follow_redirects=False).headers["location"].startswith("/account?")
        assert "Change password" in c.get("/account").text
        assert "wrong" in c.post("/account/password", data={"current": "nope", "new": "x" * 8, "new2": "x" * 8}).text
        assert "other than the default" in c.post("/account/password", data={"current": "admin123", "new": "admin123", "new2": "admin123"}).text
        assert "Password changed" in c.post("/account/password", data={"current": "admin123", "new": "s3cure-pass", "new2": "s3cure-pass"}).text
        assert "default password" not in c.get("/").text and c.get("/incidents", follow_redirects=False).status_code == 200
        c.post("/logout")
        assert "Wrong" in c.post("/login", data={"username": "admin", "password": "admin123"}).text
        r = c.post("/login", data={"username": "admin", "password": "s3cure-pass"}, follow_redirects=False)
        assert r.headers["location"] == "/"


def test_settings_are_for_the_superadmin_only(s):
    s.add(User(username="op", role="admin", password_hash=hasher.hash("password123")))
    s.commit()
    with TestClient(app) as c:
        c.post("/login", data={"username": "op", "password": "password123"})
        for method, path in (("get", "/settings"), ("post", "/settings"), ("get", "/settings/browse"),
                             ("post", "/settings/sim-credit"), ("post", "/settings/test-sms"), ("post", "/settings/import-legacy")):
            r = getattr(c, method)(path, follow_redirects=False)
            assert r.status_code == 303 and "superadmin" in r.headers["location"], path
        assert "superadmin only" in c.get("/settings").text
        assert c.get("/alarm-groups").status_code == 200
        c.post("/logout")
        c.post("/login", data={"username": "superadmin", "password": "superadmin123"})  # created at startup
        assert c.get("/settings", follow_redirects=False).headers["location"].startswith("/account?")  # default must go first
        c.post("/account/password", data={"current": "superadmin123", "new": "s3cure-pass", "new2": "s3cure-pass"})
        assert c.get("/settings").status_code == 200 and 'href="/settings"' in c.get("/").text


def test_existing_database_gets_a_superadmin(s):
    s.add(User(username="admin", password_hash=hasher.hash("password123")))  # a database from before roles
    s.commit()
    with TestClient(app):
        assert {(u.username, u.role) for u in s.query(User)} == {("admin", "admin"), ("superadmin", "superadmin")}


def test_alarm_and_normal_send_sms(s):
    from app import engine as eng
    from app.alarm_file import AlarmEvent
    from app.models import Contact, Group, Rule
    from app.workers import utcnow
    grp = Group(name="Test", members=[Contact(name="Me", phone="+6285156433860")])
    s.add_all([grp, Rule(tag="rT2", groups=[grp]), Rule(tag="rT2", message="T2 Hi Alarm DC lama")])
    s.commit()
    raised = utcnow()

    def feed(active, value):
        ev = AlarmEvent(tag="rT2", message="T2 Hi Alarm DC lama", value=value, raised_at=raised, active=active,
                        ack_pending=True, normalized_at=None if active else utcnow())
        eng.process_events(s, [ev], utcnow())
        s.commit()

    feed(True, "28")
    inc = s.query(Incident).one()
    assert inc.state == "open"
    out = s.query(Message).all()
    assert len(out) == 1 and out[0].phone == "+6285156433860" and "ACK" not in out[0].body and inc.value == "28"
    feed(False, "25")
    s.expire_all()
    assert s.get(Incident, inc.id).state == "closed"
    out = s.query(Message).order_by(Message.id).all()
    assert len(out) == 2 and out[1].body.endswith("Normalise\nValue: 25")  # alarm + back-to-normal
    assert eng.normal_text(s.get(Incident, inc.id), out[1].created_at, "25.100000").count("25.1") == 1
    assert eng.fill("{value}", s.get(Incident, inc.id), out[1].created_at, "25.100000") == "25.1"
    assert eng.fill("{value}", s.get(Incident, inc.id), out[1].created_at) == "28"  # raise value by default


def test_demo_login_prefill(client, monkeypatch):
    from app.settings import settings
    assert 'value="demo"' not in client.get("/login").text  # off by default (production)
    monkeypatch.setattr(settings, "demo_login", "demo:demo12345")
    page = client.get("/login").text
    assert 'value="demo"' in page and 'value="demo12345"' in page


def test_changes_fingerprint_moves_when_sms_status_changes(client, s):
    login(client)
    assert "/api/changes" in client.get("/messages").text and "/api/changes" not in client.get("/settings").text
    v0 = client.get("/api/changes").json()["v"]
    client.post("/settings/test-sms", data={"phone": "085156433860", "text": "hi"})
    v1 = client.get("/api/changes").json()["v"]
    m = s.query(Message).one()
    m.status = "sent"  # what the sender does
    s.commit()
    v2 = client.get("/api/changes").json()["v"]
    assert v0 != v1 != v2
    assert client.get("/api/changes").json()["v"] == v2  # stable while nothing changes


def test_reimport_keeps_existing_settings(client, s, tmp_path, monkeypatch):
    """Legacy import dropped the alarms table, so every group tick was lost. Re-import must only sync."""
    from app.models import Group, Rule
    from app.settings import settings
    tagl = tmp_path / "Database" / "tagl.txt"
    tagl.parent.mkdir()
    tagl.write_bytes(TAGL.encode("utf-16"))
    monkeypatch.setattr(settings, "project_path", str(tmp_path))
    login(client)
    client.post("/groups", data={"name": "Ops"})
    client.post("/groups", data={"name": "Boss"})
    client.post("/rules/import")
    ops, boss = s.scalars(select(Group).order_by(Group.id)).all()
    hi = s.scalar(select(Rule).where(Rule.message == "T2 Hi Alarm DC lama"))
    pac = s.scalar(select(Rule).where(Rule.tag == "bPAC3ComAlr"))
    hi.groups = [ops]
    pac.groups = [ops, boss]
    s.commit()

    # the MConex project changes: a new alarm on rT2, the PAC alarm removed, a description edited
    tagl.write_bytes(TAGL.replace("|2|2|0|1|0|T2 Hi", "|3|2|0|1|0|T2 Hi")
                     .replace("|a|17.000000|", "|a|17.000000|8|0|1|0|T2 LoLo Alarm DC lama|a|10.000000|")
                     .replace("Temp Sensor Server Room 2", "Server Room 2 temperature")
                     .replace("<[0]>|3|0|1|0.000000|0.000000| | | | | |1|4|0|1|0|PAC 2.1.2 compressors are OFF DC lama|a|0.000000|\n", "")
                     .encode("utf-16"))
    text = client.post("/rules/import").text
    assert "1 new, 2 updated, 2 existing kept" in text and "1 no longer in the project" in text, text[text.find("alert"):][:400]
    s.expire_all()
    hi = s.get(Rule, hi.id)
    assert [g.name for g in hi.groups] == ["Ops"] and hi.enabled  # untouched
    assert hi.description == "Server Room 2 temperature"  # synced from the project
    assert sorted(g.name for g in s.get(Rule, pac.id).groups) == ["Boss", "Ops"]  # kept, only flagged
    assert s.scalar(select(Rule).where(Rule.message == "T2 LoLo Alarm DC lama")).groups == []
    page = client.get("/alarm-groups").text
    assert "not in project" in page and "1 alarm is no longer in the MConex project" in page
    pac_id, hi_id = pac.id, hi.id
    assert "test-alarm" not in client.get("/settings").text
    assert "Deleted 1 alarms" in client.post("/rules/delete-gone").text
    s.expire_all()
    assert s.get(Rule, pac_id) is None and s.get(Rule, hi_id) is not None

    # an empty tagl.txt (half-written, SMB glitch) must not flag every alarm as gone
    tagl.write_bytes("".encode("utf-16"))
    assert "No alarms found" in client.post("/rules/import").text
    s.expire_all()
    assert s.scalar(select(Rule).where(Rule.in_project.is_(False))) is None


def test_only_superadmin_deletes_gone_alarms(client, s):
    from app.models import Rule
    s.add(User(username="ops", role="admin", password_hash=hasher.hash("password123")))
    s.add(Rule(tag="rT2", message="gone", in_project=False))
    s.commit()
    client.post("/login", data={"username": "ops", "password": "password123"})
    client.post("/rules/delete-gone")
    assert "Delete them" not in client.get("/alarm-groups").text
    s.expire_all()
    assert s.scalar(select(Rule).where(Rule.message == "gone")) is not None


def test_reworded_message_updates_the_alarm_instead_of_adding_one(client, s, tmp_path, monkeypatch):
    from app.models import Group, Rule
    from app.settings import settings
    tagl = tmp_path / "Database" / "tagl.txt"
    tagl.parent.mkdir()
    tagl.write_bytes(TAGL.encode("utf-16"))
    monkeypatch.setattr(settings, "project_path", str(tmp_path))
    login(client)
    client.post("/groups", data={"name": "Ops"})
    client.post("/rules/import")
    hi = s.scalar(select(Rule).where(Rule.message == "T2 Hi Alarm DC lama"))
    assert hi.alarm_type == 2
    hi.groups = [s.scalar(select(Group))]
    s.commit()
    tagl.write_bytes(TAGL.replace("T2 Hi Alarm DC lama", "T2 High temperature").encode("utf-16"))
    text = client.post("/rules/import").text
    assert "0 new, 1 updated" in text and "no longer in the project" not in text
    s.expire_all()
    hi = s.get(Rule, hi.id)
    assert hi.message == "T2 High temperature" and hi.in_project and [g.name for g in hi.groups] == ["Ops"]
    assert s.query(Rule).count() == 3


WIB = timezone(timedelta(hours=7))


def _report_data(s):
    from app.models import Contact, Group, Rule
    grp = Group(name="Ops", members=[Contact(name="Ana", phone="+6281111111111")])
    rule = Rule(tag="rT2", description="Server <room> & co", groups=[grp])
    late = Incident(tag="rT2", message="=HYPERLINK(1)", value="28.000000", state="closed", rule=rule,
                    raised_at=datetime(2026, 10, 30, 23, 30, tzinfo=WIB), normalized_at=datetime(2026, 10, 30, 23, 40, tzinfo=WIB))
    next_day = Incident(tag="rH2", message="H2 Lo", value="", state="open", raised_at=datetime(2026, 10, 31, 0, 30, tzinfo=WIB))
    s.add_all([late, next_day])
    s.flush()
    s.add_all([Message(incident_id=late.id, phone="+6281111111111", body="T2 <Hi> & more\nValue: 28", status="sent",
                       sent_at=late.raised_at),
               Message(incident_id=late.id, phone="+6282222222222", body="≥ not in Helvetica", status="failed", error="no <SIM>")])
    s.commit()
    return late, next_day


def _alh(tag, raised, ack_pending, active, norm="", ack="", msg=None, typ=2):
    d, t = raised.split()
    nd, nt = norm.split() if norm else ("", "")
    ad, at = ack.split() if ack else ("", "")
    return (f"005|{d}|{t}|{tag}|{msg or tag + ' Hi'}|{ack_pending}|{active}|28.000000|1|0|a|{typ}|1|{nd}|{nt}|{ad}|{at}|"
            f"support| |support|PC|28.000000|-420|0|1:0:0:{typ}| ||")


@pytest.fixture
def alarm_files(tmp_path, monkeypatch):
    """30 Oct: rT2 normalized then acked, bDoor still active, =EVIL normalized only (acked on 31 Oct), rT2 again acked only.
    31 Oct: rH2 Lo active. 1 Nov: an ack for bDoor (two days later, so never read for 30 Oct)."""
    from app.settings import settings
    def write(day, *lines):
        (tmp_path / f"al{day}.alh").write_bytes(("﻿Alarm Summary\n" + "".join(x + "\n" for x in lines)).encode("utf-16-le"))
    write("261030", _alh("rT2", "30/10/2026 08:00:00.000", 1, 1),
          _alh("rT2", "30/10/2026 08:00:00.000", 1, 0, norm="30/10/2026 08:05:00.000"),
          _alh("rT2", "30/10/2026 08:00:00.000", 0, 0, norm="30/10/2026 08:05:00.000", ack="30/10/2026 08:09:00.000"),
          _alh("bDoor", "30/10/2026 09:00:00.000", 1, 1, msg="Door open"),
          _alh("aEvil", "30/10/2026 23:30:00.000", 1, 1, msg="=HYPERLINK(1)"),
          _alh("aEvil", "30/10/2026 23:30:00.000", 1, 0, msg="=HYPERLINK(1)", norm="30/10/2026 23:40:00.000"),
          _alh("rT2", "30/10/2026 12:00:00.000", 1, 1), _alh("rT2", "30/10/2026 12:00:00.000", 0, 1, ack="30/10/2026 12:01:00.000"))
    write("261031", _alh("aEvil", "30/10/2026 23:30:00.000", 0, 0, msg="=HYPERLINK(1)", norm="30/10/2026 23:40:00.000",
                         ack="31/10/2026 07:00:00.000"),
          _alh("rH2", "31/10/2026 00:30:00.000", 1, 1, msg="H2 Lo", typ=4))
    write("261101", _alh("bDoor", "30/10/2026 09:00:00.000", 0, 1, msg="Door open", ack="01/11/2026 10:00:00.000"))
    monkeypatch.setattr(settings, "alarm_dir", str(tmp_path))
    return tmp_path


def _rows(page):
    body = page[page.index("<tbody"):page.index("</table>")]
    return [r for r in body.split("<tr")[1:]]


def test_incidents_compile_the_alarm_files(client, alarm_files):
    login(client)
    page = client.get("/incidents?from=2026-10-30&to=2026-10-30").text
    rows = _rows(page)
    assert len(rows) == 4 and "rH2" not in page  # rH2 became active on the 31st
    times = [re.findall(r'<td class="time">([^<]*)</td>', r) for r in rows]  # active, normalized, acknowledged; blank = not yet
    assert times == [["30 Oct 2026, 23:30:00", "30 Oct 2026, 23:40:00", "31 Oct 2026, 07:00:00"],  # ack from the next day's file
                     ["30 Oct 2026, 12:00:00", "", "30 Oct 2026, 12:01:00"],  # acknowledged, still active
                     ["30 Oct 2026, 09:00:00", "", ""],  # its ack is two days later: not read
                     ["30 Oct 2026, 08:00:00", "30 Oct 2026, 08:05:00", "30 Oct 2026, 08:09:00"]]
    assert "=HYPERLINK(1)" in rows[0] and "bDoor" in rows[2]
    assert ">All<" not in page and "Status" not in page and ">Type<" not in page and "Active, acknowledged" not in page
    assert 'value="2026-10-30"' in page and "from=2026-10-30" in page  # kept in the sort links and Excel link
    assert client.get("/incidents?from=&to=").status_code == 200  # the form sends empty fields; default is today


def test_incidents_sort_by_column(client, alarm_files):
    login(client)
    base = "/incidents?from=2026-10-30&to=2026-10-31"
    def tags(q):
        return [r.split('class="tag">')[1].split("<")[0] for r in _rows(client.get(base + q).text) if 'class="tag">' in r]
    assert tags("&sort=active&dir=asc") == ["rT2", "bDoor", "rT2", "aEvil", "rH2"]
    assert tags("&sort=message&dir=asc")[:2] == ["aEvil", "bDoor"]  # "=HYPERLINK(1)", "Door open"
    norm = tags("&sort=normalized&dir=desc")
    assert norm[:2] == ["aEvil", "rT2"] and set(norm[2:]) == {"bDoor", "rT2", "rH2"}  # not normalized yet: last, either way
    assert tags("&sort=normalized&dir=asc")[:2] == ["rT2", "aEvil"]


def test_incidents_grouped_by_tag(client, alarm_files):
    login(client)
    page = client.get("/incidents?from=2026-10-30&to=2026-10-31&sort=tag&dir=asc").text
    heads = [h.split("<b>")[1].split("</b>")[0] for h in page.split('class="tag-toggle"')[1:]]
    assert heads == ["aEvil", "bDoor", "rH2", "rT2"]
    t2 = page[page.index("<b>rT2</b>"):]
    assert "2 alarms" in t2[:t2.index("</button>")] and "Expand all" in page and "of 4 tags" in page
    assert page.count('class="tag-rows" hidden') == 4  # collapsed until clicked
    page = client.get("/incidents?from=2026-10-30&to=2026-10-31&sort=tag&dir=desc").text
    assert [h.split("<b>")[1].split("</b>")[0] for h in page.split('class="tag-toggle"')[1:]] == ["rT2", "rH2", "bDoor", "aEvil"]


def test_incidents_warn_about_missing_files(client, alarm_files, tmp_path):
    from app.settings import settings
    login(client)
    assert "No alarm file for 2 days" in client.get("/incidents?from=2026-10-28&to=2026-10-30").text
    settings.alarm_dir = str(tmp_path / "nowhere")
    assert "Alarm folder not found" in client.get("/incidents").text


def _xlsx_rows(client, query=""):
    r = client.get("/incidents/export" + query)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert "attachment" in r.headers["content-disposition"] and ".xlsx" in r.headers["content-disposition"]
    sheet = load_workbook(BytesIO(r.content)).active
    return list(sheet.iter_rows())


def test_excel_export(client, alarm_files):
    assert client.get("/incidents/export", follow_redirects=False).status_code == 303  # needs login
    login(client)
    rows = _xlsx_rows(client, "?from=2026-10-30&to=2026-10-30")
    assert [c.value for c in rows[0]] == ["No.", "Tag", "Alarm message", "Active time", "Normalized time", "Acknowledged time"]
    assert len(rows) == 5
    row = rows[1]  # newest first, like the page
    assert row[2].value == "=HYPERLINK(1)" and row[2].data_type == "s"  # text from the log never runs as a formula
    assert [c.value for c in row[3:]] == [datetime(2026, 10, 30, 23, 30), datetime(2026, 10, 30, 23, 40), datetime(2026, 10, 31, 7, 0)]
    assert row[3].number_format == "dd/mm/yyyy hh:mm:ss"
    assert [c.value for c in rows[3][3:]] == [datetime(2026, 10, 30, 9, 0), None, None]  # blank until it happens
    assert [r[1].value for r in _xlsx_rows(client, "?from=2026-10-30&to=2026-10-31&sort=tag&dir=asc")[1:]] == [
        "aEvil", "bDoor", "rH2", "rT2", "rT2"]  # follows the page's sort


def _wait_for_export(client, job_id):
    import time
    for _ in range(200):
        s = client.get(f"/incidents/export/{job_id}/status").json()
        if s["state"] != "running":
            return s
        time.sleep(0.05)
    raise AssertionError("export never finished")


def test_background_export_with_progress(client, alarm_files):
    login(client)
    r = client.post("/incidents/export/start", data={"from": "2026-10-30", "to": "2026-10-31", "sort": "tag", "dir": "asc"})
    assert r.status_code == 200 and r.json()["state"] == "running"
    job = r.json()["id"]
    s = _wait_for_export(client, job)
    assert (s["state"], s["percent"], s["step"]) == ("done", 100, "Done")
    r = client.get(f"/incidents/export/{job}/download")
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats") and "incidents-" in r.headers["content-disposition"]
    rows = list(load_workbook(BytesIO(r.content)).active.iter_rows(values_only=True))
    assert [x[1] for x in rows[1:]] == ["aEvil", "bDoor", "rH2", "rT2", "rT2"]
    assert [x[3] for x in rows[-2:]] == [datetime(2026, 10, 30, 12), datetime(2026, 10, 30, 8)]  # newest first inside a tag
    again = client.get(f"/incidents/export/{job}/download", follow_redirects=False)  # fetched once, then freed
    assert again.status_code == 303 and "no+longer" in again.headers["location"].replace("%20", "+")
    assert client.get("/incidents/export/nope/status").status_code == 404


def test_export_jobs_belong_to_their_user_and_can_be_cancelled():
    from app import export_jobs
    import threading
    gate = threading.Event()
    def work(job):
        gate.wait(5)
        job.report(50, "half")  # raises once Cancel was pressed
        return b"x"
    job = export_jobs.start("ana", "f.xlsx", work)
    assert export_jobs.get(job.id, "budi") is None and export_jobs.get(job.id, "ana") is job
    job.cancel = True
    gate.set()
    for _ in range(100):
        if job.state != "running":
            break
        threading.Event().wait(0.02)
    assert job.state == "cancelled" and export_jobs.take(job.id, "ana") is None


def test_export_covers_a_year_while_the_page_shows_a_month(client, tmp_path, monkeypatch):
    from app.settings import settings
    for day, tag in (("251201", "first"), ("260115", "january"), ("261130", "last")):
        d = f"{day[4:]}/{day[2:4]}/20{day[:2]}"
        (tmp_path / f"al{day}.alh").write_text(f"Alarm Summary\n{_alh(tag, d + ' 08:00:00.000', 1, 1)}\n", encoding="utf-8-sig")
    monkeypatch.setattr(settings, "alarm_dir", str(tmp_path))
    login(client)
    page = client.get("/incidents?from=2025-12-01&to=2026-11-30").text
    assert ">first<" in page and ">january<" not in page and ">last<" not in page  # the table: first 31 days
    assert "covers all 365 days" in page
    rows = _xlsx_rows(client, "?from=2025-12-01&to=2026-11-30")
    assert sorted(r[1].value for r in rows[1:]) == ["first", "january", "last"]
    assert "covers the first 366 days" in client.get("/incidents?from=2025-01-01&to=2026-11-30").text


def test_excel_is_not_limited_to_the_page(client, tmp_path, monkeypatch):
    from app.settings import settings
    lines = [_alh(f"t{i:03}", f"30/10/2026 08:{i // 60:02}:{i % 60:02}.000", 1, 1) for i in range(305)]
    (tmp_path / "al261030.alh").write_text("Alarm Summary\n" + "\n".join(lines) + "\n", encoding="utf-8-sig")
    monkeypatch.setattr(settings, "alarm_dir", str(tmp_path))
    login(client)
    page = client.get("/incidents?from=2026-10-30").text
    assert "1–200 of 305 alarms" in page and 'class="tabs"' not in page  # 200 a page, no lone "All" tab
    assert "1–200 of 305 tags" in client.get("/incidents?from=2026-10-30&sort=tag&dir=asc").text
    assert len(_xlsx_rows(client, "?from=2026-10-30&to=2026-10-30")) == 306


def test_incident_pdf(client, s):
    late, next_day = _report_data(s)
    assert client.get(f"/incidents/{late.id}/report.pdf", follow_redirects=False).status_code == 303  # needs login
    login(client)
    for inc in (late, next_day):  # with and without SMS history, rule, normalize time; markup in texts must not break it
        r = client.get(f"/incidents/{inc.id}/report.pdf")
        assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
        assert f"incident-{inc.id}.pdf" in r.headers["content-disposition"]
    assert f"/incidents/{late.id}/report.pdf" in client.get(f"/incidents/{late.id}").text
    assert client.get("/incidents/999/report.pdf", follow_redirects=False).status_code == 303


def _mock_inbox(messages, used=3, total=40):
    from app.settings import settings
    url = settings.rut_url
    respx.post(f"{url}/api/login").mock(return_value=httpx.Response(200, json={"success": True, "data": {"token": "t"}}))
    respx.get(f"{url}/api/messages/status").mock(return_value=httpx.Response(200, json={"success": True, "data": messages}))
    respx.get(f"{url}/api/messages/storage/status").mock(return_value=httpx.Response(200, json={"success": True, "data": [
        {"modem_id": "other", "used": 99, "total": 99}, {"modem_id": "1-1", "used": used, "total": total}]}))


def _sms(id, date, text="hello", sender="+628111", modem="1-1"):
    return {"id": id, "sender": sender, "message": text, "modem_id": modem, "status": "read", "date": date}


def test_inbox_needs_login(client):
    assert client.get("/messages/inbox", follow_redirects=False).headers["location"] == "/login"


@respx.mock
def test_inbox_shows_router_messages_newest_first_read_only(client, s):
    _mock_inbox([_sms("0", "Tue Nov  3 23:00:00 2026", "older one"), _sms("1", "Wed Nov  4 01:49:04 2026", "newer one"),
                 _sms("2", "not a date", "odd date"), _sms("3", "Wed Nov  4 09:00:00 2026", "other modem", modem="2-1")])
    login(client)
    page = client.get("/messages/inbox").text
    assert page.index("newer one") < page.index("older one") < page.index("odd date") and "other modem" not in page
    assert "Wed Nov  4 01:49:04 2026" in page and "+628111" in page and "3 of 40" in page and "Router time" in page
    assert 'aria-current="page">Inbox' in page and "nearly full" not in page
    assert s.query(Message).count() == 0 and s.query(Incident).count() == 0  # never stored or processed
    assert ">Inbox<" in client.get("/messages").text


@respx.mock
def test_inbox_escapes_text_from_anyone(client):
    _mock_inbox([_sms("1", "Wed Nov  4 01:49:04 2026", "<script>alert(1)</script>", sender="<b>x</b>")])
    login(client)
    page = client.get("/messages/inbox").text
    assert "<script>alert(1)" not in page and "&lt;script&gt;alert(1)" in page and "<b>x</b>" not in page


@respx.mock
def test_inbox_empty_and_nearly_full(client):
    _mock_inbox([], used=0)
    login(client)
    assert "No received messages" in client.get("/messages/inbox").text
    _mock_inbox([], used=32)
    assert "nearly full" in client.get("/messages/inbox").text


@respx.mock
@pytest.mark.parametrize("failure", [httpx.ConnectError("down"), httpx.Response(200, text="not json")])
def test_inbox_router_problem_shows_error(client, failure):
    from app.settings import settings
    login(client)
    route = respx.post(f"{settings.rut_url}/api/login")
    route.mock(side_effect=failure) if isinstance(failure, Exception) else route.mock(return_value=failure)
    r = client.get("/messages/inbox")
    assert r.status_code == 200 and "read the router inbox" in r.text


def test_messages_date_filter_uses_shown_time_and_local_days(client, s):
    late = datetime(2026, 10, 30, 23, 30, tzinfo=WIB)
    s.add_all([
        Message(phone="+1", body="sent late on the 30th", status="sent", sent_at=late, created_at=late - timedelta(days=3)),
        Message(phone="+2", body="sent early on the 31st", status="sent", sent_at=late + timedelta(hours=1), created_at=late),
        Message(phone="+3", body="failed on the 30th", status="failed", created_at=late),
    ])
    s.commit()
    login(client)
    page = client.get("/messages?from=2026-10-30&to=2026-10-30").text
    assert "sent late on the 30th" in page and "failed on the 30th" in page and "sent early on the 31st" not in page
    assert 'value="2026-10-30"' in page and "status=sent&amp;from=2026-10-30" in page  # tabs keep the dates
    assert "/messages/inbox?from=2026-10-30&amp;to=2026-10-30" in page
    page = client.get("/messages?status=sent&from=2026-10-30&to=2026-10-30").text
    assert "sent late on the 30th" in page and "failed on the 30th" not in page
    assert 'name="status" value="sent"' in page
    assert ">Sent<span class=\"n\">1<" in page  # the tab counts follow the dates
    assert client.get("/messages?from=&to=").status_code == 200  # the form sends empty fields


def test_tables_are_numbered_and_paged(client, s):
    import re
    s.add_all([Message(phone="+1", body=f"sms {i}", status="sent") for i in range(1, 306)])
    s.commit()
    login(client)
    first = client.get("/messages").text
    assert "1–25 of 305" in first and "sms 305" in first and "sms 280" not in first
    assert re.findall(r'<td class="no">(\d+)</td>', first)[:2] == ["1", "2"]
    assert 'aria-current="page">1<' in first and ">13</a>" in first and "…" in first  # first, nearby, …, last
    third = client.get("/messages?page=3&status=sent").text
    assert "51–75 of 305" in third and re.findall(r'<td class="no">(\d+)</td>', third)[0] == "51"
    assert "status=sent" in third.split('aria-label="Next page"')[0].rsplit("href=", 1)[1]  # pager keeps the filter
    assert "301–305 of 305" in client.get("/messages?page=999").text  # past the end: last page
    assert "1–25 of 305" in client.get("/messages?page=abc").text
    for path in ("/incidents", "/people", "/alarm-groups", "/"):
        assert client.get(path).status_code == 200, path


@respx.mock
def test_inbox_date_filter_uses_router_time(client):
    _mock_inbox([_sms("0", "Tue Nov  3 23:59:59 2026", "on the third"), _sms("1", "Wed Nov  4 00:00:00 2026", "on the fourth"),
                 _sms("2", "not a date", "odd date")])
    login(client)
    page = client.get("/messages/inbox?from=2026-11-04&to=2026-11-04").text
    assert "on the fourth" in page and "on the third" not in page and 'value="2026-11-04"' in page
    assert "odd date" in page  # can't be placed on a day, so it isn't hidden
    assert "from=2026-11-04" in page[page.index('href="/messages?'):]  # back to the other tabs with the same dates
    page = client.get("/messages/inbox?to=2026-11-03").text
    assert "on the third" in page and "on the fourth" not in page
    assert "3 of 40" in page  # storage is the whole SIM, whatever the dates
    assert client.get("/messages/inbox?from=&to=").status_code == 200


@respx.mock
def test_inbox_no_match_in_dates_says_so(client):
    _mock_inbox([_sms("1", "Wed Nov  4 00:00:00 2026", "on the fourth")])
    login(client)
    assert "No messages in these dates" in client.get("/messages/inbox?from=2026-01-01&to=2026-01-02").text


A = _sms("1", "Wed Nov  4 01:49:04 2026", "first")
B = _sms("0", "Wed Nov  4 01:23:28 2026", "second")


def _key(m):
    return f"{m['id']}|{m['date']}|{m['sender']}"


def _mock_delete(*inbox_reads, removed=None):
    """Each list is what the router's inbox holds at that read."""
    from app.settings import settings
    url = settings.rut_url
    respx.post(f"{url}/api/login").mock(return_value=httpx.Response(200, json={"success": True, "data": {"token": "t"}}))
    reads = list(inbox_reads)

    def next_read(_request):  # the last state stays, for the page reload after the redirect
        return httpx.Response(200, json={"success": True, "data": reads.pop(0) if len(reads) > 1 else reads[0]})

    respx.get(f"{url}/api/messages/status").mock(side_effect=next_read)
    respx.get(f"{url}/api/messages/storage/status").mock(return_value=httpx.Response(200, json={"success": True, "data": [
        {"modem_id": "1-1", "used": 3, "total": 40}]}))
    return respx.post(f"{url}/api/messages/actions/remove_messages").mock(
        return_value=removed or httpx.Response(200, json={"success": True, "data": {}}))


def test_inbox_delete_needs_login(client):
    assert client.post("/messages/inbox/delete", data={"key": "x"}, follow_redirects=False).headers["location"] == "/login"


@respx.mock
def test_inbox_page_asks_for_confirmation_and_all_covers_the_whole_sim(client):
    _mock_delete([A, B])
    login(client)
    page = client.get("/messages/inbox?from=2026-11-04&to=2026-11-04").text
    assert "Delete this message from the SIM?" in page and "Delete all 2 messages from the SIM?" in page
    assert page.count('action="/messages/inbox/delete"') == 3  # one per row + Delete all
    assert 'name="from" value="2026-11-04"' in page[page.index('action="/messages/inbox/delete"'):]  # returns to the same view


@respx.mock
def test_delete_all_is_offered_for_messages_outside_the_dates(client):
    _mock_delete([A, B])
    login(client)
    page = client.get("/messages/inbox?from=2026-01-01&to=2026-01-02").text
    assert "No messages in these dates" in page and "Delete all 2 messages" in page and "including any outside these dates" in page


@respx.mock
def test_inbox_no_delete_buttons_when_empty(client):
    _mock_delete([])
    login(client)
    assert 'action="/messages/inbox/delete"' not in client.get("/messages/inbox").text


@respx.mock
def test_delete_one_sends_only_that_id_and_reports_it(client):
    remove = _mock_delete([A, B], [B])
    login(client)
    r = client.post("/messages/inbox/delete", data={"key": _key(A), "from": "2026-11-04", "to": ""}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/messages/inbox?from=2026-11-04&to=&msg=Deleted%201")
    assert json.loads(remove.calls[0].request.content) == {"data": {"modem_id": "1-1", "sms_id": [1]}}


@respx.mock
def test_delete_all_skips_a_message_that_arrived_after_the_page_loaded(client):
    new = _sms("2", "Wed Nov  4 12:00:00 2026", "just arrived")
    remove = _mock_delete([new, A, B], [new])
    login(client)
    r = client.post("/messages/inbox/delete", data={"key": [_key(A), _key(B)]})
    assert json.loads(remove.calls[0].request.content)["data"]["sms_id"] == [1, 0]
    assert "Deleted 2" in r.text


@respx.mock
def test_delete_skips_a_slot_reused_by_another_message(client):
    reused = _sms("1", "Wed Nov  4 12:00:00 2026", "different message, same slot")
    remove = _mock_delete([reused])
    login(client)
    assert "Nothing deleted" in client.post("/messages/inbox/delete", data={"key": _key(A)}).text
    assert not remove.called


@respx.mock
def test_delete_router_refusal_is_reported(client):
    _mock_delete([A], removed=httpx.Response(422, json={"success": False, "errors": [{"error": "no way"}]}))
    login(client)
    assert "no way" in client.post("/messages/inbox/delete", data={"key": _key(A)}).text


@respx.mock
def test_delete_reports_when_the_router_kept_the_message(client):
    _mock_delete([A], [A])
    login(client)
    assert "still on the SIM" in client.post("/messages/inbox/delete", data={"key": _key(A)}).text


@respx.mock
def test_inbox_warning_says_old_messages_may_go(client):
    _mock_inbox([], used=32)
    login(client)
    assert "The router may delete old messages to make room." in client.get("/messages/inbox").text


def test_footer_has_only_the_copyright(client):
    login(client)
    page = client.get("/incidents").text
    assert "PT Cube Teknologi Indonesia" in page[page.index('class="footer"'):] and "SMS alarm gateway" not in page


def test_setup_and_database_settings_are_gone(client):
    assert client.get("/setup", follow_redirects=False).status_code == 404
    assert client.post("/setup/db").status_code == 404
    login(client)
    page = client.get("/settings").text
    assert "PostgreSQL" not in page and "db_host" not in page and "db_password" not in page


# Folder picker on the Settings page

@pytest.fixture
def folders(tmp_path):
    (tmp_path / "Zeta").mkdir()
    (tmp_path / "alpha").mkdir()
    (tmp_path / "DJP" / "Database").mkdir(parents=True)
    (tmp_path / "DJP" / "Database" / "tagl.txt").write_text("x")
    (tmp_path / "secret.txt").write_text("x")
    return tmp_path


def test_browse_needs_login(client, folders):
    r = client.get("/settings/browse", params={"path": str(folders)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_browse_lists_folders_only_and_marks_projects(client, folders):
    login(client)
    data = client.get("/settings/browse", params={"path": str(folders)}).json()
    assert data["error"] is None and data["path"] == str(folders) and data["parent"] == str(folders.parent)
    assert data["project"] is False
    assert [(f["name"], f["project"]) for f in data["folders"]] == [("alpha", False), ("DJP", True), ("Zeta", False)]
    assert data["folders"][1]["path"] == str(folders / "DJP")
    assert client.get("/settings/browse", params={"path": str(folders / "DJP")}).json()["project"] is True


@pytest.mark.parametrize("path", ["relative/folder", "/no/such/folder", "bad\0path"])
def test_browse_explains_a_folder_it_cannot_open(client, path):
    login(client)
    data = client.get("/settings/browse", params={"path": path}).json()
    assert data["error"] and data["folders"] == [] and data["project"] is False
    assert data["parent"] == ""  # Up leads back to the top level


def test_browse_blocked_folder(client, folders, monkeypatch):
    login(client)
    def denied(_):
        raise PermissionError(13, "Access is denied")
    monkeypatch.setattr("app.web.os.scandir", denied)
    assert "Access is denied" in client.get("/settings/browse", params={"path": str(folders)}).json()["error"]


def test_browse_top_level(client, monkeypatch):
    login(client)
    if os.name != "nt":
        root = client.get("/settings/browse").json()  # the file system root
        assert root["path"] == "/" and root["parent"] is None
    monkeypatch.setattr("app.web.WINDOWS", True)
    monkeypatch.setattr("app.web.os.path.exists", lambda p: p in ("C:\\", "D:\\"))
    drives = client.get("/settings/browse").json()
    assert [f["path"] for f in drives["folders"]] == ["C:\\", "D:\\"]
    assert drives["path"] == "" and drives["parent"] is None


def test_settings_page_has_browse(client):
    login(client)
    assert 'id="browse-open"' in client.get("/settings").text


# SIM credit button (USSD through the router)

ROUTER_URL = "https://router.test"


@pytest.fixture
def router_url(monkeypatch):
    monkeypatch.setattr(settings, "rut_url", ROUTER_URL)
    monkeypatch.setattr(settings, "rut_modem", "1-1")
    respx.post(f"{ROUTER_URL}/api/login").mock(return_value=httpx.Response(200, json={"success": True, "data": {"token": "t"}}))


def test_sim_credit_needs_login(client):
    assert client.post("/settings/sim-credit", follow_redirects=False).headers["location"] == "/login"


@respx.mock
def test_sim_credit_shows_the_operator_reply(client, router_url, monkeypatch):
    route = respx.post(f"{ROUTER_URL}/api/modems/1-1/actions/send_ussd").mock(return_value=httpx.Response(
        200, json={"success": True, "data": {"response": "Sisa pulsa\r\nRp 12.500 <b>"}}))
    login(client)
    page = client.post("/settings/sim-credit").text
    assert json.loads(route.calls[0].request.content) == {"data": {"ussd": "*888#"}}
    assert "Sisa pulsa Rp 12.500 &lt;b&gt;" in page and "<b>" not in page.split("Sisa pulsa")[1][:30]
    monkeypatch.setattr(settings, "balance_ussd", "*123#")
    client.post("/settings/sim-credit", data={"ussd": "*999*1#"})  # the code comes from settings, never the request
    assert json.loads(route.calls[1].request.content) == {"data": {"ussd": "*123#"}}


@respx.mock
def test_sim_credit_explains_a_timeout(client, router_url):
    respx.post(f"{ROUTER_URL}/api/modems/1-1/actions/send_ussd").mock(side_effect=httpx.ReadTimeout("timed out"))
    login(client)
    r = client.post("/settings/sim-credit", follow_redirects=False)
    assert r.status_code == 303 and "err=1" in r.headers["location"] and "timed%20out" in r.headers["location"]


@respx.mock
def test_sim_credit_empty_reply(client, router_url):
    respx.post(f"{ROUTER_URL}/api/modems/1-1/actions/send_ussd").mock(return_value=httpx.Response(200, json={"success": True, "data": {}}))
    login(client)
    r = client.post("/settings/sim-credit", follow_redirects=False)
    assert "err=1" in r.headers["location"] and "no%20reply" in r.headers["location"]


def test_settings_page_has_credit_button(client):
    login(client)
    page = client.get("/settings").text
    assert 'action="/settings/sim-credit"' in page and "*888#" in page


GAMMU_DUMP = r"""-- phpMyAdmin SQL Dump
SET time_zone = "+00:00";
CREATE TABLE IF NOT EXISTS `sentitems` (`ID` int(10) unsigned NOT NULL DEFAULT '0');
INSERT INTO `sentitems` (`UpdatedInDB`, `InsertIntoDB`, `SendingDateTime`, `DeliveryDateTime`, `Text`, `DestinationNumber`, `TextDecoded`, `ID`, `Status`) VALUES
('2015-10-24 01:00:05', '2015-10-24 01:00:00', '2015-10-24 01:00:05', NULL, '00', '081111111111', 'UPS 1 is FAULTY > Alarm\nTo Ack Reply "ACK 12"', 7, 'DeliveryOK'),
('2015-10-24 02:00:00', '2015-10-24 02:00:00', '2015-10-24 02:00:00', NULL, '00', '+6282222222222', 'It''s down;
next line (x)', 8, 'SendingError');
INSERT INTO `sentitems` (`InsertIntoDB`, `SendingDateTime`, `DestinationNumber`, `TextDecoded`, `ID`, `Status`) VALUES
('2016-02-01 00:00:00', '2016-02-01 00:00:52', '085333', 'DJP System Check Ok', 9, 'SendingOK');
"""


def test_old_system_sms_import(client, s):
    from app.legacy_import import rows
    assert [r["TextDecoded"] for r in rows(GAMMU_DUMP)][1] == "It's down;\nnext line (x)"  # a ; or ( inside an SMS doesn't end it
    login(client)
    s.add(Message(phone="+6281111111111", body="today's gateway SMS", status="sent", sent_at=datetime(2026, 11, 26, tzinfo=timezone.utc)))
    s.commit()
    up = lambda body: client.post("/settings/import-legacy", files={"file": ("sentitems.sql", body.encode(), "application/sql")})
    assert "Imported 3 old SMS" in up(GAMMU_DUMP).text
    assert "Imported 0 old SMS, 3 were already there" in up(GAMMU_DUMP).text  # the same file twice adds nothing
    assert "Not imported" in up("hello").text and s.query(Message).count() == 4
    old = {m.legacy_id: m for m in s.query(Message).filter(Message.legacy_id.isnot(None))}
    assert old[7].status == "sent" and old[7].phone == "+6281111111111" and old[7].sent_at == datetime(2015, 10, 24, 1, 0, 5, tzinfo=timezone.utc)
    assert old[8].status == "failed" and old[8].error == "Old system: SendingError" and old[8].sent_at is None
    page = client.get("/messages").text
    assert page.index("today&#39;s gateway SMS") < page.index("UPS 1 is FAULTY")  # newest first by time, not by id
    assert "old system" in page and "24 Oct 2015, 08:00" in page  # stored in UTC, shown in WIB
    failed = client.get("/messages?status=failed").text
    assert "It&#39;s down" in failed and "Retry" not in failed
    assert "can&#39;t be sent again" in client.post(f"/messages/{old[8].id}/retry").text and s.get(Message, old[8].id).status == "failed"
    assert client.get("/healthz").json()["failed"] == 0  # old failures don't count as today's problems
    october = client.get("/messages?from=2015-10-01&to=2015-10-31").text
    assert "1–2 of 2" in october and "System Check" not in october  # a month's total, from the filter
    assert "UPS 1" not in client.get("/").text  # Overview's recent SMS are the gateway's own


def test_messages_export_follows_the_tab_and_dates(client, s):
    login(client)
    s.add_all([Message(phone="+1", body="=cmd|' /C calc'!A0", status="sent", sent_at=datetime(2026, 11, 2, tzinfo=timezone.utc)),
               Message(phone="+2", body="later", status="failed", created_at=datetime(2026, 11, 20, tzinfo=timezone.utc)),
               Message(phone="+3", body="old", status="sent", legacy_id=5, sent_at=datetime(2015, 10, 1, tzinfo=timezone.utc))])
    s.commit()
    page = client.get("/messages?status=sent").text
    assert "/messages/export?status=sent" in page and "Export Excel" in page
    def sheet(q):
        r = client.get("/messages/export" + q)
        assert r.status_code == 200 and "messages-" in r.headers["content-disposition"]
        return [[c.value for c in row] for row in load_workbook(BytesIO(r.content)).active.iter_rows()]
    rows = sheet("")
    assert rows[0][:5] == ["ID", "Time", "Number", "Message", "Status"] and len(rows) == 4
    assert [r[4] for r in sheet("?status=failed")[1:]] == ["failed"]
    assert [r[3] for r in sheet("?from=2026-11-01&to=2026-11-10")[1:]] == ["=cmd|' /C calc'!A0"]  # kept as text, not a formula
    assert {r[8] for r in rows[1:]} == {"gateway", "old system"}
    wb = load_workbook(BytesIO(client.get("/messages/export").content)).active
    assert all(wb.cell(i, 4).data_type == "s" for i in range(2, 5))


@respx.mock
def test_inbox_export(client):
    _mock_inbox([_sms("0", "Tue Nov  3 23:00:00 2026", "=1+1"), _sms("1", "Wed Nov  4 01:49:04 2026", "newer one")])
    login(client)
    assert "/messages/inbox/export" in client.get("/messages/inbox").text
    r = client.get("/messages/inbox/export?from=2026-11-04&to=2026-11-04")
    rows = [[c.value for c in row] for row in load_workbook(BytesIO(r.content)).active.iter_rows()]
    assert rows == [["Router time", "From", "Message", "Status"], ["Wed Nov  4 01:49:04 2026", "+628111", "newer one", "read"]]
    rows = [[c.value for c in row] for row in load_workbook(BytesIO(client.get("/messages/inbox/export").content)).active.iter_rows()]
    assert "=1+1" in [r[2] for r in rows]


def test_alarm_summary_export(client, s):
    from app.models import Contact, Group, Rule
    login(client)
    ops = Group(name="Ops", members=[Contact(name="Ana", phone="+6281111111111")])
    hi = Rule(tag="rT2", message="=T2 Hi", description="Server room", alarm_type=2, groups=[ops])
    s.add_all([hi, Rule(tag="rT3", message="T3 Lo", alarm_type=4)])
    s.flush()
    s.add(Incident(rule_id=hi.id, tag="rT2", message="=T2 Hi", raised_at=datetime(2026, 11, 26, 8, tzinfo=timezone.utc), state="open"))
    s.commit()
    assert "/alarm-groups/summary/export?show=none" in client.get("/alarm-groups/summary?show=none").text
    def sheet(q):
        r = client.get("/alarm-groups/summary/export" + q)
        assert r.status_code == 200 and "alarm-summary-" in r.headers["content-disposition"]
        return [[c.value for c in row] for row in load_workbook(BytesIO(r.content)).active.iter_rows()]
    rows = sheet("")
    assert rows[0] == ["Tag", "Alarm message", "Description", "Type", "Groups", "Recipients", "Incidents", "SMS sent", "Last alarm", "Status"]
    assert rows[1] == ["rT2", "=T2 Hi", "Server room", "Hi", "Ops", 1, 1, 0, datetime(2026, 11, 26, 15, 0), "active"]  # WIB, text not a formula
    assert [r[0] for r in sheet("?show=all")[1:]] == ["rT2", "rT3"] and sheet("?show=none")[1][9] == "no group"
    assert sheet("?show=all&q=rT3")[1:] == [["rT3", "T3 Lo", None, "Lo", None, 0, 0, 0, None, "no group"]]  # empty cells


def test_notified_counts_real_messages(client, s):
    """Overview's active alarms show how many SMS each one got."""
    late, next_day = _report_data(s)  # next_day is open
    quiet = Incident(tag="rQ", message="Q Hi", state="open", raised_at=next_day.raised_at)
    s.add(quiet)
    s.add_all([Message(incident_id=next_day.id, phone="+6283333333333", body="x", status=st) for st in ("sent", "queued", "failed")])
    s.commit()
    login(client)
    page = client.get("/").text
    row = page[page.index(f"/incidents/{next_day.id}\""):]
    row = row[:row.index("</tr>")]
    assert "1 sent" in row and "1 queued" in row and "1 failed" in row and "× sent" not in row
    row = page[page.index(f"/incidents/{quiet.id}\""):]
    assert "no SMS" in row[:row.index("</tr>")]


def test_states_show_as_active_and_normal(client, s):
    late, next_day = _report_data(s)  # closed, and open without a rule
    unrouted = Incident(tag="rX", message="X Hi", state="unrouted", raised_at=next_day.raised_at)
    s.add(unrouted)
    s.commit()
    login(client)
    assert ">Normal</span>" in client.get(f"/incidents/{late.id}").text
    assert ">Active</span>" in client.get(f"/incidents/{next_day.id}").text
    assert ">Active (no SMS)</span>" in client.get(f"/incidents/{unrouted.id}").text


def test_overview_active_alarms_are_all_not_normalized(client, s):
    """Texted or not, every alarm still waiting for normal is listed and counted; the separate no-SMS box is gone."""
    late, next_day = _report_data(s)  # closed, and open
    unrouted = Incident(tag="rX", message="X Hi", state="unrouted", raised_at=next_day.raised_at)
    s.add(unrouted)
    s.commit()
    login(client)
    page = client.get("/").text
    assert f"/incidents/{next_day.id}\"" in page and f"/incidents/{unrouted.id}\"" in page and f"/incidents/{late.id}\"" not in page
    stat = page[page.index("Active alarms</span>"):]
    assert re.search(r'class="value[^"]*">2</span>', stat[:stat.index("</a>")]) and "not normalized yet" in stat
    assert "Active (no SMS)</span><span" not in page and "no group, nobody texted" not in page


def test_rename_contact_and_group(client, s):
    from app.models import Contact, Group
    c, g, other = Contact(name="Ana", phone="+6281111111111"), Group(name="Ops"), Group(name="Taken")
    s.add_all([c, g, other])
    s.commit()
    login(client)
    client.post(f"/contacts/{c.id}/rename", data={"name": " Ana B "})
    client.post(f"/groups/{g.id}/rename", data={"name": "Ops night"})
    r = client.post(f"/groups/{g.id}/rename", data={"name": "Taken"}, follow_redirects=False)
    assert "already+exists" in r.headers["location"] or "already%20exists" in r.headers["location"]
    s.expire_all()
    assert s.get(Contact, c.id).name == "Ana B" and s.get(Group, g.id).name == "Ops night"


def test_reorder_groups_sets_alarm_group_columns(client, s):
    """Groups keep the order set on Contacts; Alarm groups shows them left to right in that order."""
    from app.models import Contact, Group, Rule
    login(client)
    for name in ("Zulu", "Alpha", "Mike"):  # new groups go to the bottom, not alphabetical
        client.post("/groups", data={"name": name})
    order = lambda: [g.name for g in s.scalars(select(Group).order_by(Group.position, Group.name))]
    assert order() == ["Zulu", "Alpha", "Mike"]
    zulu, alpha, mike = (s.scalar(select(Group).where(Group.name == n)) for n in ("Zulu", "Alpha", "Mike"))
    client.post(f"/groups/{mike.id}/move", data={"direction": "up"})
    client.post(f"/groups/{zulu.id}/move", data={"direction": "up"})  # already first: nothing happens
    client.post(f"/groups/{zulu.id}/move", data={"direction": "down"})
    s.expire_all()
    assert order() == ["Mike", "Zulu", "Alpha"]

    c, r = Contact(name="Ana", phone="+6281111111111"), Rule(tag="T1", message="Hi")
    c.groups, r.groups = [s.get(Group, alpha.id), s.get(Group, mike.id)], [s.get(Group, alpha.id), s.get(Group, mike.id)]
    s.add_all([c, r])
    s.commit()
    s.expire_all()
    assert [g.name for g in s.get(Contact, c.id).groups] == ["Mike", "Alpha"]
    assert [g.name for g in s.get(Rule, r.id).groups] == ["Mike", "Alpha"]
    page = client.get("/alarm-groups").text
    head = page[page.find("Alarm message"):page.find("</thead>")]
    assert head.find("Mike") < head.find("Zulu") < head.find("Alpha")
    people = client.get("/people").text
    assert people.find("<h2>Mike") < people.find("<h2>Zulu") < people.find("<h2>Alpha")


def test_groups_without_order_stay_alphabetical(client, s):
    """Databases from before ordering existed have every group at position 0: keep showing them by name."""
    from app.models import Group
    s.add_all([Group(name="B"), Group(name="A")])
    s.commit()
    login(client)
    b = s.scalar(select(Group).where(Group.name == "B"))
    page = client.get("/people").text
    assert page.find("<h2>A") < page.find("<h2>B")
    client.post(f"/groups/{b.id}/move", data={"direction": "up"})
    page = client.get("/people").text
    assert page.find("<h2>B") < page.find("<h2>A")
