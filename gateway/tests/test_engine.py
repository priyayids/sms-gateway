from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import engine
from app.alarm_file import AlarmEvent
from app.models import Contact, Group, Incident, Message, Rule
from app.settings import settings

T0 = datetime(2026, 10, 30, 6, 0, tzinfo=timezone.utc)
RAISED = AlarmEvent(tag="rT2", message="T2 Hi Alarm DC lama", value="28", raised_at=T0, active=True,
                    ack_pending=True, normalized_at=None)


@pytest.fixture
def setup(s):
    ops = Group(name="Ops", members=[Contact(name="Ana", phone="+6281111111111"),
                                     Contact(name="Budi", phone="+6282222222222")])
    boss = Group(name="Boss", members=[Contact(name="Chief", phone="+6283333333333")])
    rule = Rule(tag="rT2", message=None, groups=[ops])
    s.add_all([ops, boss, rule])
    s.commit()
    return rule


@pytest.fixture
def repeat_on(monkeypatch):
    monkeypatch.setattr(settings, "repeat_enabled", True)
    monkeypatch.setattr(settings, "repeat_interval_min", 10)
    monkeypatch.setattr(settings, "repeat_max", 2)


def outbox(s):
    return s.scalars(select(Message).order_by(Message.id)).all()


def test_normalize_phone():
    assert engine.normalize_phone("0812-3456 7890") == "+6281234567890"
    assert engine.normalize_phone("6281234567890") == "+6281234567890"
    with pytest.raises(ValueError):
        engine.normalize_phone("12ab")


def test_raise_queues_sms_once(s, setup):
    engine.process_events(s, [RAISED], T0)
    engine.process_events(s, [RAISED], T0)  # same line read again
    s.commit()
    inc = s.scalar(select(Incident))
    msgs = outbox(s)
    assert inc.state == "open" and s.query(Incident).count() == 1
    assert [m.phone for m in msgs] == ["+6281111111111", "+6282222222222"]
    assert msgs[0].body == "30/10/2026 13:00 (DJP)\nT2 Hi Alarm DC lama > Alarm\nValue: 28"  # no reply instruction
    assert inc.next_action_at is None  # repeat is off by default


def test_unrouted_alarm_not_texted(s, setup):
    engine.process_events(s, [replace(RAISED, tag="other")], T0)
    s.commit()
    assert s.scalar(select(Incident)).state == "unrouted" and outbox(s) == []


def test_message_specific_rule_wins(s, setup):
    special = Rule(tag="rT2", message="T2 Hi Alarm DC lama", groups=[s.scalar(select(Group).where(Group.name == "Boss"))])
    s.add(special)
    s.commit()
    engine.process_events(s, [RAISED], T0)
    assert [m.phone for m in outbox(s)] == ["+6283333333333"]


def test_flood_sends_summary_with_alarm_log_time(s, setup):
    events = [replace(RAISED, message=f"alarm {i}", raised_at=T0 + timedelta(minutes=i)) for i in range(12)]
    engine.process_events(s, events, T0 + timedelta(hours=2))  # the gateway read them two hours later
    s.commit()
    msgs = outbox(s)
    assert len(msgs) == 2  # one summary per phone, not 24 SMS
    assert "12 alarms raised" in msgs[0].body and len(msgs[0].body) <= engine.SUMMARY_MAX
    assert msgs[0].body.startswith("30/10/2026 13:00 (DJP)")  # earliest raise time from the log, not the clock
    assert s.query(Incident).filter_by(state="open").count() == 12


def test_mconex_ack_line_is_ignored(s, setup):
    engine.process_events(s, [RAISED], T0)
    t1, t2 = T0 + timedelta(minutes=2), T0 + timedelta(minutes=5)
    engine.process_events(s, [replace(RAISED, ack_pending=False)], t1)
    inc = s.scalar(select(Incident))
    assert inc.state == "open" and len(outbox(s)) == 2
    # the SMS carries the normalize time from the log, even when the gateway reads it an hour later
    engine.process_events(s, [replace(RAISED, ack_pending=False, active=False, normalized_at=t2)], t2 + timedelta(hours=1))
    s.commit()
    assert inc.state == "closed" and inc.normalized_at == t2
    assert outbox(s)[-1].body == "30/10/2026 13:05 (DJP)\nT2 Hi Alarm DC lama > Normalise\nValue: 28"


def test_no_repeat_by_default(s, setup):
    engine.process_events(s, [RAISED], T0)
    engine.tick(s, T0 + timedelta(hours=2))
    assert len(outbox(s)) == 2


def test_repeat_until_max_with_alarm_log_time(s, setup, repeat_on):
    engine.process_events(s, [RAISED], T0)
    inc = s.scalar(select(Incident))
    assert inc.next_action_at == T0 + timedelta(minutes=10)
    for minute in (5, 10, 15, 20, 30, 40, 60):
        engine.tick(s, T0 + timedelta(minutes=minute))
    s.commit()
    msgs = outbox(s)
    assert inc.repeats_sent == 2 and inc.next_action_at is None
    assert len(msgs) == 2 + 2 * 2  # first SMS and 2 repeats, to 2 phones
    assert msgs[-1].created_at and msgs[-1].body.startswith("30/10/2026 13:00 (DJP)")  # still the raise time


def test_repeat_stops_when_normal(s, setup, repeat_on):
    engine.process_events(s, [RAISED], T0)
    t1 = T0 + timedelta(minutes=5)
    engine.process_events(s, [replace(RAISED, active=False, normalized_at=t1)], t1)
    engine.tick(s, T0 + timedelta(hours=1))
    assert s.scalar(select(Incident)).next_action_at is None
    assert len(outbox(s)) == 4  # 2 alarm + 2 normal, no repeat


def test_switching_repeat_off_stops_it(s, setup, repeat_on, monkeypatch):
    engine.process_events(s, [RAISED], T0)
    monkeypatch.setattr(settings, "repeat_enabled", False)
    engine.tick(s, T0 + timedelta(minutes=10))
    assert s.scalar(select(Incident)).next_action_at is None and len(outbox(s)) == 2


def test_switching_repeat_on_leaves_older_alarms_alone(s, setup, monkeypatch):
    engine.process_events(s, [RAISED], T0)
    monkeypatch.setattr(settings, "repeat_enabled", True)
    engine.tick(s, T0 + timedelta(hours=5))
    assert len(outbox(s)) == 2  # no burst of SMS for alarms raised before it was switched on


def test_repeat_of_many_alarms_is_one_summary(s, setup, repeat_on):
    engine.process_events(s, [replace(RAISED, message=f"alarm {i}") for i in range(12)], T0)
    engine.tick(s, T0 + timedelta(minutes=10))
    s.commit()
    assert len(outbox(s)) == 4  # a summary per phone at raise and at the repeat, not 24 SMS
    assert all(i.repeats_sent == 1 for i in s.scalars(select(Incident)))


def test_rule_without_groups_does_not_shadow_tag_rule(s, setup):
    # an imported rule for the exact message, not assigned to any group yet
    s.add(Rule(tag="rT2", message="T2 Hi Alarm DC lama"))
    s.commit()
    engine.process_events(s, [RAISED], T0)
    inc = s.scalar(select(Incident))
    assert inc.rule_id == setup.id and len(outbox(s)) == 2
    lonely = replace(RAISED, tag="rX", message="nobody")
    s.add(Rule(tag="rX", message="nobody"))
    engine.process_events(s, [lonely], T0)
    assert s.scalar(select(Incident).where(Incident.tag == "rX")).state == "unrouted"


def test_sms_templates(s, setup, monkeypatch):
    monkeypatch.setattr(settings, "alarm_sms", "{tag} {message} = {value} | #{id} | {site} {time}")
    engine.process_events(s, [RAISED], T0)
    inc = s.scalar(select(Incident))
    assert outbox(s)[0].body == f"rT2 T2 Hi Alarm DC lama = 28 | #{inc.id} | DJP 30/10/2026 13:00"
    engine.check_template(settings.normal_sms)
    for bad in ("{nope}", "{message[10]}", "{id:x}", "{message.upper}", "broken {"):
        with pytest.raises(ValueError):
            engine.check_template(bad)


def test_normal_sms_uses_value_at_normalize(s, setup, monkeypatch):
    monkeypatch.setattr(settings, "normal_sms", "{message} back to normal at {value}")
    engine.process_events(s, [RAISED], T0)  # raised at 28
    engine.process_events(s, [replace(RAISED, active=False, value="25.100000", normalized_at=T0)], T0)
    assert outbox(s)[-1].body == "T2 Hi Alarm DC lama back to normal at 25.1"
