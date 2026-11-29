from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx

from app import engine
from app.models import Message
from app.rut240 import RouterError, Rut240
from app.workers import send_once, watch_once
from conftest import SAMPLES

URL = "https://192.168.1.1"
NOW = datetime(2026, 10, 30, 6, 0, tzinfo=timezone.utc)


@respx.mock
def test_send_logs_in_and_relogins_on_401():
    login = respx.post(f"{URL}/api/login").mock(
        return_value=httpx.Response(200, json={"success": True, "data": {"token": "t1"}}))
    send = respx.post(f"{URL}/api/messages/actions/send").mock(side_effect=[
        httpx.Response(200, json={"success": True, "data": {"sms_used": 1}}),
        httpx.Response(401, json={"success": False}),
        httpx.Response(200, json={"success": True, "data": {"sms_used": 1}}),
    ])
    r = Rut240(URL, "u", "p")
    r.send("+6281111111111", "hi")
    r.send("+6281111111111", "hi again")
    assert login.call_count == 2 and send.call_count == 3
    assert send.calls[0].request.headers["Authorization"] == "Bearer t1"
    assert b'"modem":"1-1"' in send.calls[0].request.content


@respx.mock
def test_router_errors():
    respx.post(f"{URL}/api/login").mock(return_value=httpx.Response(200, json={"success": False, "errors": ["x"]}))
    with pytest.raises(RouterError):
        Rut240(URL, "u", "bad").send("+62811", "hi")
    respx.post(f"{URL}/api/login").mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(RouterError):
        Rut240(URL, "u", "p").send("+62811", "hi")
    respx.post(f"{URL}/api/login").mock(return_value=httpx.Response(502, text="<html>Bad Gateway</html>"))
    with pytest.raises(RouterError, match="unreadable"):  # not JSON: must back off, not jam the queue
        Rut240(URL, "u", "p").send("+62811", "hi")
    respx.post(f"{URL}/api/login").mock(return_value=httpx.Response(200, json={"success": True, "data": {"token": "t"}}))
    respx.post(f"{URL}/api/messages/actions/send").mock(return_value=httpx.Response(200, text="busy"))
    with pytest.raises(RouterError, match="unreadable"):
        Rut240(URL, "u", "p").send("+62811", "hi")


# field values as the RUT240 reported them on 2026-11-04, while down and while up
DOWN = {"id": "1-1", "pinstate": "Inserted", "state": "Disconnected", "netstate": "Searching", "oper": "N/A",
        "conntype": "4G (LTE)", "signal": -85, "rsrp": -118}
UP = {"id": "1-1", "pinstate": "Inserted", "state": "Connected", "netstate": "Registered, home", "oper": "Telkomsel",
      "conntype": "4G (LTE)", "signal": -87, "rsrp": -123}


@respx.mock
@pytest.mark.parametrize("modem, registered", [
    (DOWN, False), (UP, True), ({**UP, "netstate": "Registered, roaming"}, True), ({**UP, "netstate": "Not registered"}, False),
    ({**UP, "state": "Disconnected"}, True),  # no data connection, but SMS only needs registration
    ({"id": "1-1"}, False)])
def test_status_reports_registration_and_signal(modem, registered):
    respx.post(f"{URL}/api/login").mock(return_value=httpx.Response(200, json={"success": True, "data": {"token": "t"}}))
    respx.get(f"{URL}/api/modems/status").mock(return_value=httpx.Response(200, json={"success": True, "data": [modem]}))
    status = Rut240(URL, "u", "p").status()
    assert status["registered"] is registered
    assert status["signal_dbm"] == modem.get("signal") and status["rsrp_dbm"] == modem.get("rsrp")


class FakeRouter:
    def __init__(self, fail=0):
        self.fail, self.sent = fail, []

    def send(self, number, text):
        if self.fail:
            self.fail -= 1
            raise RouterError("modem not registered")
        self.sent.append((number, text))


def test_sender_retries_with_backoff(s):
    engine.queue(s, ["+6281111111111"], "hello", NOW)
    s.commit()
    router = FakeRouter(fail=1)
    assert send_once(s, router, NOW) == 1
    m = s.query(Message).one()
    assert (m.status, m.attempts, m.next_attempt_at) == ("queued", 1, NOW + timedelta(seconds=30))
    assert send_once(s, router, NOW + timedelta(seconds=10)) == 0  # not due yet
    send_once(s, router, NOW + timedelta(seconds=30))
    assert m.status == "sent" and router.sent == [("+6281111111111", "hello")]


def test_sender_gives_up(s):
    engine.queue(s, ["+6281111111111"], "hello", NOW)
    s.commit()
    router, t = FakeRouter(fail=99), NOW
    for _ in range(6):
        send_once(s, router, t)
        t += timedelta(hours=1)
    assert s.query(Message).one().status == "failed"


def test_simulate_lines_round_trip(s, tmp_path, monkeypatch):
    from app import cli
    from app.alarm_file import read_new
    from app.models import Group, Rule

    monkeypatch.setattr(cli.settings, "alarm_dir", str(tmp_path))
    s.add(Rule(tag="rT2", groups=[Group(name="g")]))
    s.commit()
    today = datetime.now(cli.settings.tz).date()
    assert cli.main(["simulate", "rT2", "T2 Hi"]) == 0
    watch_once(s, tmp_path, today, NOW, first_run=False)
    assert cli.main(["simulate", "rT2", "T2 Hi", "normal"]) == 0
    events, _ = read_new(next(tmp_path.iterdir()), 0)
    assert [e.kind for e in events] == ["raised", "normalized"]
    assert len({e.raised_at for e in events}) == 1  # normal reuses the raise time
    watch_once(s, tmp_path, today, NOW, first_run=False)
    from app.models import Incident
    assert s.query(Incident).one().state == "closed"


def test_watcher_skips_history_on_first_start_then_follows(s, tmp_path):
    src = (SAMPLES / "al261030_linux_utf8.alh").read_bytes().split(b"\n")
    f = tmp_path / "al261030.alh"
    f.write_bytes(b"\n".join(src[:10]) + b"\n")
    today = datetime(2026, 10, 30).date()
    assert watch_once(s, tmp_path, today, NOW, first_run=True) == 0  # history skipped
    f.write_bytes(b"\n".join(src[:12]) + b"\n")
    assert watch_once(s, tmp_path, today, NOW, first_run=False) == 2
    assert watch_once(s, tmp_path, today, NOW, first_run=False) == 0


def test_sender_does_not_lock_the_database_while_waiting_for_the_router(s):
    """A slow router must not stop the watcher from writing new alarms."""
    from app.db import SessionLocal
    engine.queue(s, ["+62811"], "hi", NOW)
    s.commit()
    wrote = []

    class SlowRouter:
        def send(self, number, text_):
            with SessionLocal() as other:  # waits out the busy timeout, then fails, if the sender still holds the lock
                other.add(Message(phone="+62822", body="written during send", status="queued", next_attempt_at=NOW))
                other.commit()
            wrote.append(True)

    with SessionLocal() as sender:  # the app's real session type, with its real locking
        assert send_once(sender, SlowRouter(), NOW) == 1
    assert wrote == [True]
    s.expire_all()
    assert s.query(Message).filter_by(status="sent").count() == 1 and s.query(Message).count() == 2
