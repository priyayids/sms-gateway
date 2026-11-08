"""Background loops run as threads inside the web process: watcher, tick, sender."""

import logging
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import engine
from app.alarm_file import end_offset, file_name, read_new
from app.db import SessionLocal
from app.models import FileOffset, Message
from app.rut240 import RouterError, Rut240
from app.settings import settings

log = logging.getLogger(__name__)

BACKOFF_S = [30, 60, 120, 300, 600, 1800]
health: dict = {}  # read by /healthz and the dashboard


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def watch_once(s: Session, alarm_dir: Path, today: date, now: datetime, first_run: bool) -> int:
    """Read new lines of yesterday's (finish it after midnight) and today's alarm file. Returns event count."""
    count = 0
    for day in (today - timedelta(days=1), today):
        path = alarm_dir / file_name(day)
        if not path.exists():
            continue
        row = s.get(FileOffset, path.name)
        if row is None:
            if day < today:
                continue  # never watched yesterday's file; don't replay its history
            start = end_offset(path) if first_run and settings.alarm_start_at == "end" else 0
            row = FileOffset(file_name=path.name, byte_offset=start)
            s.add(row)
        events, row.byte_offset = read_new(path, row.byte_offset)
        engine.process_events(s, events, now)
        count += len(events)
    s.commit()  # events and offset together: a crash re-reads, dedup prevents double SMS
    return count


def send_once(s: Session, router, now: datetime, limit: int = 20) -> int:
    msgs = s.scalars(
        select(Message)
        .where(Message.status == "queued", Message.next_attempt_at <= now)
        .order_by(Message.id).limit(limit)
    ).all()
    s.commit()  # never wait for the router with the database locked: the watcher must keep recording alarms
    for m in msgs:
        try:
            router.send(m.phone, m.body)
            m.status, m.sent_at, m.error = "sent", now, None
            log.info("SMS #%d sent to %s (incident %s)", m.id, m.phone, m.incident_id or "-")
        except RouterError as e:
            m.attempts += 1
            m.error = str(e)[:500]
            if m.attempts >= settings.max_send_attempts:
                m.status = "failed"
                log.error("SMS #%d to %s FAILED after %d attempts: %s", m.id, m.phone, m.attempts, e)
            else:
                m.next_attempt_at = now + timedelta(seconds=BACKOFF_S[min(m.attempts, len(BACKOFF_S)) - 1])
            log.warning("send to %s failed (%d): %s", m.phone, m.attempts, e)
        s.commit()  # per message, so a crash can't resend a whole batch
    return len(msgs)


class Workers:
    def __init__(self):
        self.stop = threading.Event()
        self.wake = threading.Event()  # set when a message is queued, so the sender doesn't wait for its interval
        self.reload_router()
        self._first_watch = True

    def reload_router(self):
        """(Re)build the router client from settings; called again after Settings are saved."""
        self.router = Rut240(settings.rut_url, settings.rut_user, settings.rut_password,
                             settings.rut_modem, settings.rut_verify_tls)
        self._last_router_check = datetime.min.replace(tzinfo=timezone.utc)

    def _watch(self):
        alarm_dir = settings.alarm_path
        health["alarm_dir_ok"] = alarm_dir.is_dir()
        with SessionLocal() as s:
            n = watch_once(s, alarm_dir, datetime.now(settings.tz).date(), utcnow(), self._first_watch)
        self._first_watch = False
        health["watcher_at"] = utcnow()
        if n:
            log.info("processed %d alarm lines", n)
            self.wake.set()

    def _tick(self):
        with SessionLocal() as s:
            engine.tick(s, utcnow())
            s.commit()
        self.wake.set()  # repeats may have been queued

    def _send(self):
        with SessionLocal() as s:
            send_once(s, self.router, utcnow())
        if utcnow() - self._last_router_check > timedelta(minutes=1):
            self._last_router_check = utcnow()
            try:
                health["router"], health["router_error"] = self.router.status(), None
            except RouterError as e:
                health["router"], health["router_error"] = None, str(e)

    def _loop(self, name, interval, fn, wake=None):
        while True:
            try:
                fn()
                health.pop(f"{name}_error", None)
            except Exception as e:  # keep the loop alive; surface the error on the health page
                log.exception("%s failed", name)
                health[f"{name}_error"] = str(e)
            if wake:
                wake.wait(interval)
                wake.clear()
            else:
                self.stop.wait(interval)
            if self.stop.is_set():
                return

    def start(self):
        for name, interval, fn, wake in (("watcher", settings.watch_interval_s, self._watch, None),
                                         ("tick", settings.tick_interval_s, self._tick, None),
                                         ("sender", settings.send_interval_s, self._send, self.wake)):
            threading.Thread(target=self._loop, args=(name, interval, fn, wake), name=name, daemon=True).start()

    def shutdown(self):
        self.stop.set()
        self.wake.set()
