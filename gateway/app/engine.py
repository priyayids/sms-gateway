"""Incident state machine: alarm lines → incidents → queued SMS; repeat."""

import logging
import re
import string
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.alarm_file import AlarmEvent
from app.models import Incident, Message, Rule
from app.settings import settings

log = logging.getLogger(__name__)

SUMMARY_MAX = 300  # 2 SMS parts


def normalize_phone(raw: str) -> str:
    p = re.sub(r"[\s\-().]", "", raw)
    if p.startswith("08"):
        p = "+62" + p[1:]
    elif p.startswith("62"):
        p = "+" + p
    if not re.fullmatch(r"\+\d{8,15}", p):
        raise ValueError(f"invalid phone number: {raw!r}")
    return p


def _local(ts: datetime) -> str:
    return ts.astimezone(settings.tz).strftime("%d/%m/%Y %H:%M")


SMS_FIELDS = ("time", "site", "tag", "message", "value", "id")


def check_template(template: str) -> None:
    """Allow only plain {name} placeholders, so a template can't fail at runtime on some alarms."""
    for _, name, spec, conv in string.Formatter().parse(template):  # raises ValueError on a lone { or }
        if name is not None and (name not in SMS_FIELDS or spec or conv):
            raise ValueError(f"unknown placeholder {{{name}}}; use " + " ".join("{" + f + "}" for f in SMS_FIELDS))


def fill(template: str, inc, at: datetime, value: str | None = None) -> str:
    """Render an SMS template from Settings. `value` overrides the incident's (raise-time) value."""
    value = inc.value if value is None else value
    try:
        value = f"{float(value):g}"  # MConex logs 28.000000
    except (TypeError, ValueError):
        value = value or ""
    return template.format(time=_local(at), site=settings.site_name, tag=inc.tag, message=inc.message,
                           value=value, id=inc.id)


def alarm_text(inc: Incident) -> str:
    return fill(settings.alarm_sms, inc, inc.raised_at)


def normal_text(inc: Incident, at: datetime, value: str | None = None) -> str:
    return fill(settings.normal_sms, inc, at, value)  # value at normalization, not at raise


def summary_text(incs: list[Incident]) -> str:
    head = f"{_local(min(i.raised_at for i in incs))} ({settings.site_name})\n{len(incs)} alarms raised: "
    text = head + "; ".join(i.message for i in incs)
    return text if len(text) <= SUMMARY_MAX else text[: SUMMARY_MAX - 1] + "…"


def rule_phones(rule: Rule) -> list[str]:
    return list(dict.fromkeys(p for g in rule.groups for p in g.phones()))


def queue(s: Session, phones: list[str], body: str, now: datetime, incident: Incident | None = None) -> None:
    for phone in dict.fromkeys(phones):
        s.add(Message(incident_id=incident.id if incident else None, phone=phone,
                      body=body, status="queued", next_attempt_at=now))


def match_rule(s: Session, tag: str, message: str) -> Rule | None:
    rules = s.scalars(
        select(Rule).where(Rule.enabled, Rule.tag == tag, or_(Rule.message.is_(None), Rule.message == message))
    ).all()
    rules = [r for r in rules if r.groups]  # imported rules nobody was assigned to yet don't count
    # a rule for this exact message beats a tag-wide rule
    return next((r for r in rules if r.message == message), rules[0] if rules else None)


def schedule(inc: Incident) -> None:
    rule = inc.rule
    repeat = (inc.state == "open" and rule and rule.enabled and settings.repeat_enabled
              and inc.repeats_sent < settings.repeat_max and inc.last_notified_at)
    inc.next_action_at = inc.last_notified_at + timedelta(minutes=settings.repeat_interval_min) if repeat else None


def notify(s: Session, incs: list[Incident], now: datetime) -> None:
    """Text the alarms' groups: one SMS per alarm, or one summary per phone when too many come at once."""
    if len(incs) > settings.flood_threshold:
        log.warning("flood: %d alarms in one read, sending summaries", len(incs))
        by_phone: dict[str, list[Incident]] = {}
        for inc in incs:
            for p in rule_phones(inc.rule):
                by_phone.setdefault(p, []).append(inc)
        for phone, group in by_phone.items():
            queue(s, [phone], summary_text(group), now)
    else:
        for inc in incs:
            queue(s, rule_phones(inc.rule), alarm_text(inc), now, inc)
    for inc in incs:
        inc.last_notified_at = now


def process_events(s: Session, events: list[AlarmEvent], now: datetime) -> None:
    opened: list[Incident] = []
    for ev in events:
        inc = s.scalar(select(Incident).where(
            Incident.tag == ev.tag, Incident.message == ev.message, Incident.raised_at == ev.raised_at))
        if ev.kind == "raised":
            if inc:
                continue  # already seen (re-read line or MConex re-logged it)
            rule = match_rule(s, ev.tag, ev.message)
            inc = Incident(rule=rule, tag=ev.tag, message=ev.message, value=ev.value, raised_at=ev.raised_at,
                           state="open" if rule else "unrouted", created_at=now)
            s.add(inc)
            s.flush()  # need inc.id for the SMS text
            if rule:
                opened.append(inc)
                log.info("incident #%d opened: %s / %s (rule #%d)", inc.id, ev.tag, ev.message, rule.id)
            else:
                log.info("unrouted alarm %s / %s", ev.tag, ev.message)
        elif inc is None:
            continue  # normalize of an alarm raised before we started watching
        elif ev.kind == "normalized" and inc.state != "closed":
            if inc.state == "open" and settings.send_on_normal and inc.rule:
                queue(s, rule_phones(inc.rule), normal_text(inc, ev.normalized_at or now, ev.value or None), now, inc)
            inc.state, inc.normalized_at, inc.next_action_at = "closed", ev.normalized_at or now, None
            log.info("incident #%d closed (back to normal)", inc.id)

    notify(s, opened, now)
    for inc in opened:
        schedule(inc)


def tick(s: Session, now: datetime) -> None:
    due = s.scalars(
        select(Incident).where(Incident.state == "open", Incident.next_action_at <= now)
    ).all()
    repeat = [i for i in due if i.rule and i.rule.enabled and settings.repeat_enabled and i.repeats_sent < settings.repeat_max]
    notify(s, repeat, now)
    for inc in repeat:
        inc.repeats_sent += 1
    for inc in due:
        schedule(inc)
