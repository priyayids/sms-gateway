"""What SQLite has to be told: time zones, foreign keys, safe concurrent writers."""

import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import StatementError

from app.db import SessionLocal, engine
from app.models import Contact, FileOffset, Group, Incident, Message, Rule
from app.settings import DB_FILE

WIB = timezone(timedelta(hours=7))
T = datetime(2026, 11, 4, 9, 47, 49, 420000, tzinfo=WIB)


def _incident(raised_at=T, **kw):
    return Incident(tag="rT2", message="m", raised_at=raised_at, state="open", **kw)


def test_database_is_one_file_in_the_home_folder():
    assert DB_FILE.name == "smsgw.db" and DB_FILE.exists()


def test_times_come_back_as_the_same_instant_in_utc(s):
    s.add(_incident())
    s.commit()
    s.expire_all()
    got = s.scalar(select(Incident)).raised_at
    assert got == T and got.utcoffset() == timedelta(0)
    stored = s.execute(text("SELECT raised_at FROM incidents")).scalar()
    assert stored.startswith("2026-11-04 02:47:49.420000")  # always UTC on disk, so text order is time order


def test_times_compare_correctly_across_zones(s):
    s.add(_incident())
    s.commit()
    assert s.scalar(select(Incident).where(Incident.raised_at == T.astimezone(timezone.utc)))  # the dedup key
    assert s.scalar(select(Incident).where(Incident.raised_at >= T - timedelta(seconds=1)))
    assert not s.scalar(select(Incident).where(Incident.raised_at > T))


def test_a_time_without_a_zone_is_refused(s):
    s.add(_incident(raised_at=datetime(2026, 11, 4, 9, 47)))
    with pytest.raises(StatementError):
        s.commit()
    s.rollback()


def test_created_at_defaults_to_now_in_utc(s):
    before = datetime.now(timezone.utc)
    m = Message(phone="+1", body="x", status="queued")
    s.add(m)
    offset = FileOffset(file_name="a.alh", byte_offset=0)
    s.add(offset)
    s.commit()
    s.expire_all()
    assert before <= m.created_at <= datetime.now(timezone.utc) and offset.updated_at.utcoffset() == timedelta(0)


def test_foreign_keys_are_enforced_and_deletes_cascade(s):
    contact = Contact(name="Ana", phone="+6281111111111")
    group = Group(name="Ops", members=[contact])
    rule = Rule(tag="rT2", groups=[group])
    inc = _incident(rule=rule)
    s.add_all([rule, inc])
    s.flush()
    s.add(Message(incident_id=inc.id, phone="+1", body="x", status="sent"))
    s.commit()
    links = lambda t: s.execute(text(f"SELECT count(*) FROM {t}")).scalar()  # noqa: E731
    assert links("group_members") == 1 and links("rule_groups") == 1
    s.execute(text("DELETE FROM contacts"))
    assert links("group_members") == 0
    s.execute(text("DELETE FROM rules"))
    assert links("rule_groups") == 0
    assert s.execute(text("SELECT rule_id FROM incidents")).scalar() is None  # the incident keeps its data
    s.execute(text("DELETE FROM incidents"))
    assert s.execute(text("SELECT incident_id FROM messages")).scalar() is None
    with pytest.raises(Exception, match="FOREIGN KEY"):
        s.execute(text("INSERT INTO messages (incident_id, phone, body, status, attempts, created_at) VALUES (999, '+1', 'x', 'sent', 0, '2026-01-01 00:00:00')"))
    s.rollback()


def test_settings_of_every_connection():
    with engine.connect() as c:
        assert c.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert c.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert c.execute(text("PRAGMA synchronous")).scalar() == 2  # FULL: a "sent" must survive a power cut
        assert c.execute(text("PRAGMA busy_timeout")).scalar() >= 30000


def test_many_threads_reading_then_writing_never_hit_a_lock(s):
    """Read-then-write is what the watcher, sender and web pages all do. Plain SQLite fails this with 'database is locked'."""
    s.add(FileOffset(file_name="counter", byte_offset=0))
    s.commit()
    errors = []
    threads_n, rounds = 8, 25

    def work():
        try:
            for _ in range(rounds):
                with SessionLocal() as session:
                    row = session.get(FileOffset, "counter")
                    row.byte_offset += 1
                    session.commit()
        except Exception as e:
            errors.append(repr(e))

    threads = [threading.Thread(target=work) for _ in range(threads_n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    s.expire_all()
    assert s.get(FileOffset, "counter").byte_offset == threads_n * rounds  # and no update was lost
