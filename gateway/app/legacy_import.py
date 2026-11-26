"""Import the 2012 gateway's sent SMS: a phpMyAdmin/mysqldump export of Gammu's `sentitems` table.

Rows become Messages with legacy_id = Gammu ID, so importing the same file again adds nothing twice.
"""

import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import engine
from app.models import Message
from app.settings import settings

HEADER = re.compile(r"INSERT INTO `sentitems` \(([^)]*)\) VALUES", re.I)
# a quoted string is one token, so a ( ) or ; inside an SMS never counts
TOKEN = re.compile(r"'((?:[^'\\]|\\.|'')*)'|(NULL)|(-?\d+(?:\.\d+)?)|(\()|(\))|(;)", re.S)
UNESCAPE = {"n": "\n", "r": "\r", "t": "\t", "0": "\0", "Z": "\x1a"}
FAILED = {"SendingError", "DeliveryFailed", "Error"}  # Gammu's other statuses all mean the SMS left the modem


def _unquote(s: str) -> str:
    return re.sub(r"\\(.)", lambda m: UNESCAPE.get(m.group(1), m.group(1)), s.replace("''", "'"))


def rows(text: str):
    """Yield each row of every `sentitems` INSERT as {column: value}."""
    for header in HEADER.finditer(text):
        cols = [c.strip(" `") for c in header.group(1).split(",")]
        row, inside = [], False
        for m in TOKEN.finditer(text, header.end()):
            quoted, null, num, open_, close, end = m.groups()
            if end and not inside:
                break
            if open_:
                row, inside = [], True
            elif close and inside:
                inside = False
                yield dict(zip(cols, row))
            elif inside:
                row.append(_unquote(quoted) if quoted is not None else None if null else num)


def _time(value: str | None, tz) -> datetime | None:
    if not value or value.startswith("0000"):
        return None
    return datetime.fromisoformat(value).replace(tzinfo=tz)


def _phone(number: str) -> str:
    try:
        return engine.normalize_phone(number)
    except ValueError:
        return number  # keep what the old system stored rather than drop the SMS


def import_sentitems(s: Session, text: str) -> tuple[int, int, int]:
    """Add the dump's SMS that aren't imported yet. Returns (added, already there, skipped for having no date)."""
    # phpMyAdmin dumps TIMESTAMP columns in the session zone it sets; without that line they're server-local
    tz = timezone.utc if re.search(r"SET time_zone = \"\+00:00\"", text) else settings.tz
    data = [r for r in rows(text) if r.get("ID") and r.get("DestinationNumber") is not None]
    if not data:
        raise ValueError("no SMS found: this isn't an export of Gammu's sentitems table")
    have = set(s.scalars(select(Message.legacy_id).where(Message.legacy_id.is_not(None))))
    added = existing = undated = 0
    for r in data:
        legacy_id = int(r["ID"])
        if legacy_id in have:
            existing += 1
            continue
        have.add(legacy_id)
        sent_at = _time(r.get("SendingDateTime"), tz)
        failed = r.get("Status") in FAILED
        created_at = _time(r.get("InsertIntoDB"), tz) or sent_at
        if created_at is None:
            undated += 1
            continue  # no date at all: it couldn't be filtered or counted per month
        s.add(Message(legacy_id=legacy_id, phone=_phone(r["DestinationNumber"]), body=r.get("TextDecoded") or r.get("Text") or "",
                      status="failed" if failed else "sent", attempts=1,
                      error=f"Old system: {r.get('Status')}" if failed else None,
                      created_at=created_at, sent_at=None if failed else sent_at))
        added += 1
    return added, existing, undated
