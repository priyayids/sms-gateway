"""Read MConex alarm history files (alYYMMDD.alh).

One line per alarm state change, 28 '|'-separated fields (format 005, see docs/PROJECT.md §3.5).
Windows writes UTF-16 LE, IoT View on Linux writes UTF-8; both start with a BOM.
"""

from dataclasses import dataclass
from functools import lru_cache
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

UTF16_BOM = b"\xff\xfe"


@dataclass(frozen=True)
class AlarmEvent:
    tag: str
    message: str
    value: str
    raised_at: datetime
    active: bool  # False = normalized
    ack_pending: bool  # False = acknowledged in MConex; the gateway ignores those lines
    normalized_at: datetime | None
    acked_at: datetime | None = None
    alarm_type: int | None = None  # field 11: 1 HiHi, 2 Hi, 4 Lo, 8 LoLo, 16 Rate, 32 Dev+, 64 Dev-

    @property
    def kind(self) -> str:
        if not self.active:
            return "normalized"
        if not self.ack_pending:
            return "acked"
        return "raised"


def file_name(day: date) -> str:
    return f"al{day:%y%m%d}.alh"


def _ts(d: str, t: str, tz: timezone) -> datetime | None:
    d, t = d.strip(), t.strip()
    if not d or not t:
        return None
    if len(d) == 10 and d[2] == d[5] == "/" and len(t) >= 8 and t[2] == t[5] == ":":  # dd/mm/yyyy HH:MM:SS[.fff]: slice, ~5x faster
        frac = t[9:] if len(t) > 9 and t[8] == "." else ""
        if frac.isdigit() or not frac:
            return datetime(int(d[6:]), int(d[3:5]), int(d[:2]), int(t[:2]), int(t[3:5]), int(t[6:8]),
                            int(frac[:6].ljust(6, "0")) if frac else 0, tzinfo=tz)
    fmt = "%d/%m/%Y %H:%M:%S.%f" if "." in t else "%d/%m/%Y %H:%M:%S"
    return datetime.strptime(f"{d} {t}", fmt).replace(tzinfo=tz)


@lru_cache(maxsize=64)
def _tz(bias: int) -> timezone:
    return timezone(timedelta(minutes=-bias))


def parse_line(line: str) -> AlarmEvent | None:
    f = line.rstrip("\r\n").split("|")
    if len(f) < 23 or not f[0].strip().isdigit():
        return None  # header ("Alarm Summary"), blank or foreign line
    try:
        bias = int(f[22])  # Windows-style bias in minutes: UTC = local + bias
    except ValueError:
        bias = 0
    tz = _tz(bias)
    try:
        raised = _ts(f[1], f[2], tz)
        if raised is None:
            return None
        return AlarmEvent(
            tag=f[3].strip(),
            message=f[4].strip(),
            value=f[7].strip(),
            raised_at=raised,
            ack_pending=f[5].strip() == "1",
            active=f[6].strip() == "1",
            normalized_at=_ts(f[13], f[14], tz),
            acked_at=_ts(f[15], f[16], tz),
            alarm_type=int(f[11]) if f[11].strip().isdigit() else None,
        )
    except ValueError:
        return None


def read_new(path: Path, offset: int) -> tuple[list[AlarmEvent], int]:
    """Parse complete lines after `offset`; return events and the new offset.

    A half-written last line is left for the next call. If the file shrank, start over.
    """
    with path.open("rb") as fh:
        head = fh.read(2)
        utf16 = head == UTF16_BOM
        if path.stat().st_size < offset:
            offset = 0
        fh.seek(offset)
        data = fh.read()
    nl = b"\n\x00" if utf16 else b"\n"
    end = data.rfind(nl)
    while utf16 and end > 0 and (offset + end) % 2:  # keep UTF-16 code-unit alignment
        end = data.rfind(nl, 0, end)
    if end < 0:
        return [], offset
    chunk = data[: end + len(nl)]
    if utf16:
        text = chunk.decode("utf-16-le", errors="replace")
    else:
        text = chunk.decode("utf-8", errors="replace")
    text = text.lstrip("﻿")
    events = [e for e in map(parse_line, text.splitlines()) if e]
    return events, offset + len(chunk)


def end_offset(path: Path) -> int:
    """Offset just after the last complete line (used to skip history on first start)."""
    _, off = read_new(path, 0)
    return off
