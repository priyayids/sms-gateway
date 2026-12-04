"""Compile MConex alarm history files into one row per alarm occurrence, for the Incidents page.

An alarm writes a line when it becomes active, another when it normalizes and another when it is
acknowledged (either order, and the ack may never come). Every line repeats the original raise
date and time, so (tag, message, raise time) identifies one occurrence across lines and files.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path

from app.alarm_file import AlarmEvent, file_name, read_new

ALARM_TYPES = {1: "HiHi", 2: "Hi", 4: "Lo", 8: "LoLo", 16: "Rate", 32: "Dev+", 64: "Dev-"}


@dataclass
class AlarmRow:
    tag: str
    message: str
    alarm_type: int | None
    active_at: datetime
    normalized_at: datetime | None = None
    acked_at: datetime | None = None
    normalized: bool = False  # a line said so, even if it carried no time
    acked: bool = False

    @property
    def status(self) -> str:
        """active, acked (still active), normalized (not acked) or closed (normalized and acked)."""
        if self.normalized:
            return "closed" if self.acked else "normalized"
        return "acked" if self.acked else "active"


def compile_events(events: list[AlarmEvent]) -> list[AlarmRow]:
    rows: dict[tuple, AlarmRow] = {}
    for e in events:
        row = rows.setdefault((e.tag, e.message, e.raised_at), AlarmRow(e.tag, e.message, e.alarm_type, e.raised_at))
        if not e.active:
            row.normalized = True
            row.normalized_at = row.normalized_at or e.normalized_at
        if not e.ack_pending:
            row.acked = True
            row.acked_at = row.acked_at or e.acked_at
        if row.alarm_type is None:
            row.alarm_type = e.alarm_type
    return list(rows.values())


def load(folder: Path, first: date, last: date, tz: tzinfo,
         progress: Callable[[int, int], None] | None = None) -> tuple[list[AlarmRow], list[date]]:
    """Alarms that became active from `first` to `last` (site days, inclusive).

    The day after `last` is read too, so an alarm that normalized or was acknowledged after midnight is complete.
    Returns the rows and the days in the range that have no file. `progress(files done, files)` is called per day.
    """
    events, missing = [], []
    days = (last - first).days + 2  # the range plus the day after
    for n in range(days):
        day = first + timedelta(days=n)
        path = folder / file_name(day)
        if path.is_file():
            events += read_new(path, 0)[0]
        elif day <= last:
            missing.append(day)
        if progress:
            progress(n + 1, days)
    return [r for r in compile_events(events) if first <= r.active_at.astimezone(tz).date() <= last], missing
