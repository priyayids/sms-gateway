import os
import string
from collections.abc import Callable
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from pathlib import Path
from urllib.parse import quote, urlencode

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import alarm_history, engine, export_jobs, legacy_import, reports
from app import settings as cfg
from app.mconex_project import read_alarm_defs, tag_file
from app.db import SessionLocal
from app.models import STATE_LABELS, Contact, Group, Incident, Message, Rule, User
from app.rut240 import RouterError, Rut240, sms_time
from app.settings import CONFIG_FILE, settings
from app.workers import health, utcnow

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
hasher = PasswordHasher()
router = APIRouter()
WINDOWS = os.name == "nt"


def _local(ts, fmt="%d %b %Y, %H:%M:%S"):
    return ts.astimezone(settings.tz).strftime(fmt) if ts else ""


def _ago(ts) -> str:
    if not ts:
        return ""
    sec = int((utcnow() - ts).total_seconds())
    if sec < 60:
        return "just now"
    for size, unit in ((86400, "d"), (3600, "h"), (60, "min")):
        if sec >= size:
            return f"{sec // size} {unit} ago"


templates.env.filters.update(local=_local, ago=_ago, state_label=lambda st: STATE_LABELS.get(st, st))
templates.env.globals.update(settings=settings, year=datetime.now().year)


def db():
    with SessionLocal() as s:
        yield s


def user(request: Request) -> str:
    name = request.session.get("user")
    if not name:
        raise HTTPException(303, headers={"Location": "/login"})
    if request.session.get("default_pw") and not request.url.path.startswith("/account"):  # a published password on the LAN
        raise HTTPException(303, headers={"Location": "/account?" + urlencode({"msg": "Choose your own password before going on"})})
    return name


def superadmin(request: Request, u: str = Depends(user)) -> str:
    if request.session.get("role") != "superadmin":
        raise HTTPException(303, headers={"Location": "/?" + urlencode({"msg": "Settings are for the superadmin only", "err": 1})})
    return u


def back(url: str, msg: str = "", error: bool = False) -> RedirectResponse:
    url, hash_, frag = url.partition("#")  # the query must come before a #fragment
    q = (("&" if "?" in url else "?") + f"msg={quote(msg)}" + ("&err=1" if error else "")) if msg else ""
    return RedirectResponse(url + q + hash_ + frag, status_code=303)


def page(request: Request, name: str, **ctx):
    qp = request.query_params
    return templates.TemplateResponse(
        request, name, {"msg": qp.get("msg", ""), "err": qp.get("err") == "1", "path": request.url.path, **ctx})


def counts(s: Session, col, *where) -> dict[str, int]:
    return dict(s.execute(select(col, func.count()).where(*where).group_by(col)).all())


def wake_sender(request: Request) -> None:
    if getattr(request.app.state, "workers", None):
        request.app.state.workers.wake.set()


# ---- auth ----

@router.get("/login")
def login_form(request: Request):
    demo_user, _, demo_password = settings.demo_login.partition(":")
    return page(request, "login.html", demo_user=demo_user, demo_password=demo_password)


@router.post("/login")
def login(request: Request, username: str = Form(), password: str = Form(), s: Session = Depends(db)):
    u = s.scalar(select(User).where(User.username == username))
    try:
        ok = u is not None and hasher.verify(u.password_hash, password)
    except VerificationError:
        ok = False
    if not ok:
        return back("/login", "Wrong username or password", error=True)
    request.session["user"] = username
    request.session["role"] = u.role
    request.session["default_pw"] = password == DEFAULTS.get(username)  # nag until it's changed
    return back("/")


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return back("/login")


# ---- first run ----

DEFAULTS = {"admin": "admin123", "superadmin": "superadmin123"}  # username: first password


def ensure_default_admin() -> None:
    """An empty database gets the default logins, and an older one its superadmin; the console warns until each password is changed."""
    with SessionLocal() as s:
        if not s.scalar(select(func.count()).select_from(User)):
            s.add(User(username="admin", password_hash=hasher.hash(DEFAULTS["admin"])))
        if not s.scalar(select(func.count()).where(User.role == "superadmin")):
            s.add(User(username="superadmin", role="superadmin", password_hash=hasher.hash(DEFAULTS["superadmin"])))
        s.commit()


# ---- health (no login) ----

def health_data(s: Session) -> dict:
    lag = (utcnow() - health["watcher_at"]).total_seconds() if "watcher_at" in health else None
    data = {
        "alarm_dir_ok": health.get("alarm_dir_ok"),
        "watcher_lag_s": round(lag, 1) if lag is not None else None,
        "router": health.get("router"),
        "errors": {k: v for k, v in health.items() if k.endswith("_error") and v},
        "queued": s.scalar(select(func.count()).where(Message.status == "queued")),
        "failed": s.scalar(select(func.count()).where(Message.status == "failed", Message.legacy_id.is_(None))),
    }
    router = data["router"]  # None until the first check; a failed check shows up in errors
    data["ok"] = (bool(data["alarm_dir_ok"]) and lag is not None and lag < 60 and not data["errors"]
                  and (router is None or router["registered"]))
    return data


@router.get("/healthz")
def healthz(s: Session = Depends(db)):
    data = health_data(s)
    return JSONResponse(data, status_code=200 if data["ok"] else 503)


@router.get("/api/changes")
def changes(u: str = Depends(user), s: Session = Depends(db)):
    """Cheap fingerprint of what the monitoring pages show; the browser re-renders when it changes."""
    m = s.execute(select(func.max(Message.id), func.coalesce(func.sum(Message.attempts), 0))).one()
    i = s.execute(select(func.max(Incident.id), func.coalesce(func.sum(Incident.repeats_sent), 0))).one()
    h = health_data(s)
    return {"v": repr((tuple(m), sorted(counts(s, Message.status).items()), tuple(i),
                       sorted(counts(s, Incident.state).items()), h["ok"], h["router"] and h["router"]["registered"], sorted(h["errors"])))}


# ---- pages ----

def sms_counts(s: Session, incidents) -> dict[tuple[int, str], int]:
    """Messages per (incident id, status) for these incidents."""
    ids = [i.id for i in incidents]
    return {(i, st): n for i, st, n in s.execute(
        select(Message.incident_id, Message.status, func.count())
        .where(Message.incident_id.in_(ids)).group_by(Message.incident_id, Message.status))} if ids else {}


@router.get("/")
def dashboard(request: Request, u: str = Depends(user), s: Session = Depends(db)):
    # every alarm not normalized yet, whether or not a group was texted for it
    open_ = s.scalars(select(Incident).where(Incident.state.in_(("open", "unrouted"))).order_by(Incident.id.desc())).all()
    recent = s.scalars(select(Message).where(Message.legacy_id.is_(None)).order_by(Message.id.desc()).limit(8)).all()
    day_start = utcnow().astimezone(settings.tz).replace(hour=0, minute=0, second=0, microsecond=0)
    sent_today = s.scalar(select(func.count()).where(Message.status == "sent", Message.sent_at >= day_start))
    return page(request, "dashboard.html", user=u, incidents=open_, sms=sms_counts(s, open_), messages=recent,
                sent_today=sent_today, health=health_data(s))


PAGE_SIZE = 25
INCIDENT_PAGE_SIZE = 200  # Incidents: alarms per page, or tags per page when grouped by tag


def paginate(s: Session, query, request: Request, size: int = PAGE_SIZE):
    """One page of a query's rows (?page=N), plus what the pager and the No. column need."""
    total = s.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    pager = _pager(total, request, size)
    return s.scalars(query.limit(size).offset(pager.start)).all(), pager


def paginate_list(items: list, request: Request, size: int = PAGE_SIZE):
    """Like paginate, for rows already in memory."""
    pager = _pager(len(items), request, size)
    return items[pager.start:pager.start + size], pager


def _pager(total: int, request: Request, size: int) -> SimpleNamespace:
    pages = max(1, -(-total // size))
    try:
        n = min(max(int(request.query_params.get("page", 1)), 1), pages)
    except ValueError:
        n = 1
    links, prev = [], 0
    for i in range(1, pages + 1):
        if i in (1, pages) or abs(i - n) <= 2:  # first, last, and two either side of the current page
            if i - prev > 1:
                links.append(None)  # shown as "…"
            links.append(i)
            prev = i
    return SimpleNamespace(page=n, pages=pages, total=total, start=(n - 1) * size, size=size, links=links)


def _page_url(request: Request, n: int) -> str:
    return str(request.url.remove_query_params(["msg", "err"]).include_query_params(page=n))


templates.env.globals.update(page_url=_page_url)


def _day(text: str, days: int = 0) -> datetime | None:
    """Midnight of a YYYY-MM-DD day, without a time zone; None for an empty or invalid field."""
    try:
        return datetime.strptime(text, "%Y-%m-%d") + timedelta(days=days)
    except ValueError:
        return None


def _between(col, date_from: str, date_to: str) -> list:
    """SQL conditions for whole days in the site's time zone; the To day is included."""
    start, end = _day(date_from), _day(date_to, days=1)
    return (([col >= start.replace(tzinfo=settings.tz)] if start else [])
            + ([col < end.replace(tzinfo=settings.tz)] if end else []))


INCIDENT_SORTS = {  # ?sort= -> key; the default direction is newest / A first
    "active": (lambda r: r.active_at, "desc"),
    "normalized": (lambda r: r.normalized_at, "desc"),
    "tag": (lambda r: r.tag.lower(), "asc"),  # inside a tag: newest first, as the accordion shows it
    "message": (lambda r: (r.message.lower(), r.tag.lower()), "asc"),
}
MAX_DAYS = 31  # every page view reads these files: keep a long range from stalling the console
EXPORT_MAX_DAYS = 366  # the export runs in the background with a progress bar


def _range(date_from: str, date_to: str, max_days: int) -> tuple[date, date, bool]:
    """The days to read: default today; From alone runs to today; at most `max_days` (then clamped=True)."""
    today = utcnow().astimezone(settings.tz).date()
    first, last = (d.date() if d else None for d in (_day(date_from), _day(date_to)))
    first = first or last or today
    last = last or (today if date_from else first)
    if last < first:
        first, last = last, first
    clamped = (last - first).days >= max_days
    return first, (first + timedelta(days=max_days - 1) if clamped else last), clamped


def _alarm_history(date_from: str, date_to: str, sort: str, direction: str, max_days: int = MAX_DAYS,
                   progress: Callable[[int, int], None] | None = None) -> SimpleNamespace:
    """Incidents straight from the MConex .alh files: one row per alarm occurrence, sorted."""
    first, last, clamped = _range(date_from, date_to, max_days)
    rows, missing = alarm_history.load(settings.alarm_path, first, last, settings.tz, progress)
    sort = sort if sort in INCIDENT_SORTS else "active"
    key, default_dir = INCIDENT_SORTS[sort]
    direction = direction if direction in ("asc", "desc") else default_dir
    newest = sorted(rows, key=lambda r: r.active_at, reverse=True)  # tie-break and order inside a tag
    known = [r for r in newest if key(r) is not None]
    rows = sorted(known, key=key, reverse=direction == "desc") + [r for r in newest if key(r) is None]  # not normalized yet: last
    return SimpleNamespace(rows=rows, first=first, last=last, missing=missing, clamped=clamped, sort=sort, dir=direction)


@router.get("/incidents")
def incidents(request: Request, sort: str = "", dir: str = "", date_from: str = Query("", alias="from"),
              date_to: str = Query("", alias="to"), u: str = Depends(user)):
    h = _alarm_history(date_from, date_to, sort, dir)
    groups = None
    if h.sort == "tag":  # accordion: one block per tag, paged by tag
        by_tag: dict[str, list] = {}
        for r in h.rows:
            by_tag.setdefault(r.tag, []).append(r)
        groups, pager = paginate_list([(tag, sorted(rs, key=lambda r: r.active_at, reverse=True)) for tag, rs in by_tag.items()],
                                      request, size=INCIDENT_PAGE_SIZE)
        rows = None
    else:
        rows, pager = paginate_list(h.rows, request, size=INCIDENT_PAGE_SIZE)
    export_first, export_last, export_clamped = _range(date_from, date_to, EXPORT_MAX_DAYS)
    return page(request, "incidents.html", user=u, h=h, rows=rows, groups=groups, pager=pager, date_from=date_from,
                date_to=date_to, folder_found=settings.alarm_path.is_dir(), export_days=(export_last - export_first).days + 1,
                export_clamped=export_clamped, export_max_days=EXPORT_MAX_DAYS)


def _export_name() -> str:
    return f"incidents-{utcnow().astimezone(settings.tz):%Y%m%d}.xlsx"


@router.get("/incidents/export")  # before /incidents/{iid}; direct download, used without JavaScript and by the smoke tests
def export_incidents(sort: str = "", dir: str = "", date_from: str = Query("", alias="from"),
                     date_to: str = Query("", alias="to"), u: str = Depends(user)):
    h = _alarm_history(date_from, date_to, sort, dir, max_days=EXPORT_MAX_DAYS)
    return _xlsx_response(reports.incidents_xlsx(h.rows), "incidents")


@router.post("/incidents/export/start")
def start_incident_export(sort: str = Form(""), dir: str = Form(""), date_from: str = Form("", alias="from"),
                          date_to: str = Form("", alias="to"), u: str = Depends(user)):
    """Start the export in the background; the page polls /status and fetches /download when it is done."""
    def work(job: export_jobs.Job) -> bytes:
        # progress: reading files 0-40 %, sorting 40-42 %, writing the Excel file 42-100 %
        h = _alarm_history(date_from, date_to, sort, dir, max_days=EXPORT_MAX_DAYS,
                           progress=lambda n, of: job.report(40 * n / of, f"Reading alarm files: day {n} of {of}"))
        total = len(h.rows)
        job.report(42, f"Writing Excel: 0 of {total:,} alarms")
        return reports.incidents_xlsx(h.rows, progress=lambda n: job.report(42 + 58 * n / max(total, 1),
                                                                           f"Writing Excel: {n:,} of {total:,} alarms"))
    try:
        job = export_jobs.start(u, _export_name(), work)
    except RuntimeError as e:
        return JSONResponse({"error": str(e)}, status_code=429)
    return job.public()


@router.get("/incidents/export/{job_id}/status")
def incident_export_status(job_id: str, u: str = Depends(user)):
    job = export_jobs.get(job_id, u)
    return job.public() if job else JSONResponse({"error": "This export is no longer available. Start it again."}, status_code=404)


@router.post("/incidents/export/{job_id}/cancel")
def cancel_incident_export(job_id: str, u: str = Depends(user)):
    if job := export_jobs.get(job_id, u):
        job.cancel = True
    return {"ok": True}


@router.get("/incidents/export/{job_id}/download")
def download_incident_export(job_id: str, u: str = Depends(user)):
    job = export_jobs.take(job_id, u)
    if job is None:
        return back("/incidents", "This export is no longer available. Start it again.", error=True)
    return Response(job.data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{job.filename}"'})


@router.get("/incidents/{iid}")
def incident_detail(iid: int, request: Request, u: str = Depends(user), s: Session = Depends(db)):
    inc = s.get(Incident, iid)
    if inc is None:
        return back("/incidents", f"Incident #{iid} not found", error=True)
    msgs = s.scalars(select(Message).where(Message.incident_id == iid).order_by(Message.id)).all()
    return page(request, "incident.html", user=u, i=inc, messages=msgs)


@router.get("/incidents/{iid}/report.pdf")
def incident_report(iid: int, u: str = Depends(user), s: Session = Depends(db)):
    inc = s.get(Incident, iid)
    if inc is None:
        return back("/incidents", f"Incident #{iid} not found", error=True)
    msgs = s.scalars(select(Message).where(Message.incident_id == iid).order_by(Message.id)).all()
    return Response(reports.incident_pdf(inc, msgs, utcnow()), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="incident-{iid}.pdf"'})


ALARM_TYPES = alarm_history.ALARM_TYPES  # tagl.txt codes, same as field 11 of the .alh file


def _rule_search(q: str) -> list:
    like = f"%{q}%"
    return [Rule.tag.ilike(like) | Rule.message.ilike(like) | Rule.description.ilike(like)] if q else []


SUMMARY_FILTERS = {"routed": lambda: [Rule.groups.any()], "none": lambda: [~Rule.groups.any()], "all": lambda: []}


def _rule_status(r: Rule, recipients: int) -> str:
    if r.in_project is False:
        return "not in project"
    if not r.enabled:
        return "disabled"
    if not r.groups:
        return "no group"
    return "active" if recipients else "no active contact"


def _summary_rows(s: Session, rules: list[Rule]) -> list[dict]:
    """Per rule: what the Summary tab and its Excel export show."""
    ids = [r.id for r in rules]
    incidents = {rid: (n, last) for rid, n, last in s.execute(
        select(Incident.rule_id, func.count(), func.max(Incident.raised_at)).where(Incident.rule_id.in_(ids)).group_by(Incident.rule_id))}
    sent = dict(s.execute(select(Incident.rule_id, func.count()).join(Message, Message.incident_id == Incident.id)
                          .where(Incident.rule_id.in_(ids), Message.status == "sent").group_by(Incident.rule_id)).all())
    out = []
    for r in rules:
        n_inc, last = incidents.get(r.id, (0, None))
        recipients = len(engine.rule_phones(r))
        out.append({"rule": r, "type": ALARM_TYPES.get(r.alarm_type, "") if r.alarm_type else ("All" if not r.message else ""),
                    "recipients": recipients, "incidents": n_inc, "sent": sent.get(r.id, 0), "last": last,
                    "status": _rule_status(r, recipients)})
    return out


def _summary_query(show: str, q: str):
    return select(Rule).where(*_rule_search(q), *SUMMARY_FILTERS[show]()).order_by(Rule.tag, Rule.message)


@router.get("/alarm-groups/summary")
def alarm_summary(request: Request, show: str = "routed", q: str = "", u: str = Depends(user), s: Session = Depends(db)):
    """Read-only summary of who is texted for which alarm; assignments are edited in Assign groups."""
    show = show if show in SUMMARY_FILTERS else "routed"
    tabs = {k: s.scalar(select(func.count()).select_from(Rule).where(*_rule_search(q), *w())) for k, w in SUMMARY_FILTERS.items()}
    rules, pager = paginate(s, _summary_query(show, q), request)
    return page(request, "alarm_summary.html", user=u, rows=_summary_rows(s, rules), pager=pager, show=show, q=q, tabs=tabs)


@router.get("/alarm-groups/summary/export")
def export_alarm_summary(show: str = "routed", q: str = "", u: str = Depends(user), s: Session = Depends(db)):
    show = show if show in SUMMARY_FILTERS else "routed"
    return _xlsx_response(reports.summary_xlsx(_summary_rows(s, s.scalars(_summary_query(show, q)).all())), f"alarm-summary-{show}")


@router.post("/rules/import")
def import_rules(u: str = Depends(user), s: Session = Depends(db)):
    """Sync the alarm list with the MConex project (legacy "Alarm Group → Import", without its reset).

    New alarms are added with no groups. Existing rules keep their groups; only the description follows
    the project, and a reworded message (same tag and alarm type) updates the rule instead of adding one. Alarms no longer in the project are flagged, never deleted here.
    """
    if not settings.project_path:
        return back("/settings", "Set the MConex project folder first", error=True)
    try:
        defs = read_alarm_defs(Path(settings.project_path))
    except OSError as e:
        return back("/alarm-groups", f"Can't read {tag_file(Path(settings.project_path))}: {e.strerror or e}", error=True)
    if not defs:  # empty or half-written file, wrong folder: would flag every alarm as gone
        return back("/alarm-groups", f"No alarms found in {tag_file(Path(settings.project_path))}; nothing changed", error=True)
    by_key = {(d.tag, d.message): d for d in defs}
    by_type = {(d.tag, d.kind): d for d in defs if d.kind}
    tags = {d.tag for d in defs}
    added = updated = 0
    rules = s.scalars(select(Rule)).all()
    have = {(r.tag, r.message) for r in rules}
    for r in rules:
        d = by_key.get((r.tag, r.message))
        changed = False
        if d is None and r.message is not None and r.alarm_type:
            d = by_type.get((r.tag, r.alarm_type))
            if d and (d.tag, d.message) not in have:  # message reworded in the project: same alarm, keep its groups
                have.add((d.tag, d.message))
                r.message, changed = d.message, True
            else:
                d = None
        if d:
            r.alarm_type = d.kind
        r.in_project = d is not None if r.message is not None else r.tag in tags  # tag-wide rule: tag still exists
        if d and d.description and r.description != d.description:
            r.description, changed = d.description, True
        updated += changed
    for key, d in by_key.items():
        if key not in have:
            s.add(Rule(tag=d.tag, message=d.message, description=d.description, alarm_type=d.kind, in_project=True))
            added += 1
    s.commit()
    gone = sum(1 for r in rules if r.in_project is False)
    msg = f"Synced with the project: {added} new, {updated} updated, {len(by_key) - added} existing kept as they are"
    return back("/alarm-groups", msg + (f", {gone} no longer in the project (kept, marked below)" if gone else ""))


@router.post("/rules/delete-gone")
def delete_gone_rules(u: str = Depends(superadmin), s: Session = Depends(db)):
    gone = s.scalars(select(Rule).where(Rule.in_project.is_(False))).all()
    for r in gone:
        s.delete(r)
    s.commit()
    return back("/alarm-groups", f"Deleted {len(gone)} alarms that are no longer in the project")


@router.get("/alarm-groups")
def alarm_groups(request: Request, q: str = "", u: str = Depends(user), s: Session = Depends(db)):
    query = select(Rule).where(*_rule_search(q)).order_by(Rule.tag, Rule.message)
    gone = s.scalar(select(func.count()).select_from(Rule).where(Rule.in_project.is_(False)))
    rules, pager = paginate(s, query, request, size=50)
    return page(request, "alarm_groups.html", user=u, rules=rules, pager=pager, q=q, gone=gone,
                groups=_ordered_groups(s), project=settings.project_path)


@router.post("/alarm-groups")
async def save_alarm_groups(request: Request, u: str = Depends(user), s: Session = Depends(db)):
    form = await request.form()
    groups = {g.id: g for g in s.scalars(select(Group)).all()}
    shown = [int(x) for x in form.getlist("shown")]  # only rows that were on screen (a filter may hide others)
    cells = set(form.getlist("cell"))  # "rule_id:group_id" of every ticked Notify box
    for rule in s.scalars(select(Rule).where(Rule.id.in_(shown))).all():
        rule.groups = [g for gid, g in groups.items() if f"{rule.id}:{gid}" in cells]
    s.commit()
    q = form.get("q", "")
    return back("/alarm-groups" + (f"?q={quote(q)}" if q else ""), f"Saved {len(shown)} alarms")


def _ordered_groups(s: Session) -> list[Group]:
    """Groups in the order set on Contacts. Groups from before ordering existed all sit at 0 and fall back to name order."""
    return list(s.scalars(select(Group).order_by(Group.position, Group.name)))


@router.get("/people")
def people(request: Request, u: str = Depends(user), s: Session = Depends(db)):
    contacts, pager = paginate(s, select(Contact).order_by(Contact.name), request)
    return page(request, "people.html", user=u, contacts=contacts, pager=pager,
                everyone=s.scalars(select(Contact).order_by(Contact.name)).all(), groups=_ordered_groups(s))


@router.post("/contacts")
def create_contact(name: str = Form(), phone: str = Form(), u: str = Depends(user), s: Session = Depends(db)):
    try:
        s.add(Contact(name=name.strip(), phone=engine.normalize_phone(phone)))
        s.commit()
    except ValueError as e:
        return back("/people", str(e), error=True)
    except IntegrityError:
        return back("/people", "That phone number already exists", error=True)
    return back("/people", f"{name} added")


@router.post("/contacts/{cid}/rename")
def rename_contact(cid: int, name: str = Form(), u: str = Depends(user), s: Session = Depends(db)):
    if (c := s.get(Contact, cid)) and name.strip():
        c.name = name.strip()
        s.commit()
    return back("/people", "Contact renamed")


@router.post("/contacts/{cid}/toggle")
def toggle_contact(cid: int, u: str = Depends(user), s: Session = Depends(db)):
    if c := s.get(Contact, cid):
        c.active = not c.active
        s.commit()
    return back("/people")


@router.post("/contacts/{cid}/delete")
def delete_contact(cid: int, u: str = Depends(user), s: Session = Depends(db)):
    if c := s.get(Contact, cid):
        s.delete(c)
        s.commit()
    return back("/people", "Contact deleted")


@router.post("/groups")
def create_group(name: str = Form(), description: str = Form(""), u: str = Depends(user), s: Session = Depends(db)):
    try:
        last = s.scalar(select(func.max(Group.position)))
        s.add(Group(name=name.strip(), description=description.strip(), position=0 if last is None else last + 1))
        s.commit()
    except IntegrityError:
        return back("/people", "That group already exists", error=True)
    return back("/people", f"Group {name} created")


@router.post("/groups/{gid}/rename")
def rename_group(gid: int, name: str = Form(), u: str = Depends(user), s: Session = Depends(db)):
    if (g := s.get(Group, gid)) and name.strip():
        try:
            g.name = name.strip()
            s.commit()
        except IntegrityError:
            return back("/people", "That group already exists", error=True)
    return back("/people", "Group renamed")


@router.post("/groups/{gid}/move")
def move_group(gid: int, direction: str = Form(), u: str = Depends(user), s: Session = Depends(db)):
    groups = _ordered_groups(s)
    i = next((n for n, g in enumerate(groups) if g.id == gid), None)
    j = None if i is None else i + (-1 if direction == "up" else 1)
    if j is not None and 0 <= j < len(groups):
        groups[i], groups[j] = groups[j], groups[i]
        for n, g in enumerate(groups):  # renumber all: older groups may share position 0
            g.position = n
        s.commit()
    return back(f"/people#group-{gid}")  # land back on the group just moved


@router.post("/groups/{gid}/delete")
def delete_group(gid: int, u: str = Depends(user), s: Session = Depends(db)):
    if g := s.get(Group, gid):
        s.delete(g)
        s.commit()
    return back("/people", "Group deleted")


@router.post("/groups/{gid}/members")
def add_member(gid: int, contact_id: int = Form(), u: str = Depends(user), s: Session = Depends(db)):
    g, c = s.get(Group, gid), s.get(Contact, contact_id)
    if g and c and c not in g.members:
        g.members.append(c)
        s.commit()
    return back("/people")


@router.post("/groups/{gid}/members/{cid}/delete")
def remove_member(gid: int, cid: int, u: str = Depends(user), s: Session = Depends(db)):
    g, c = s.get(Group, gid), s.get(Contact, cid)
    if g and c in g.members:
        g.members.remove(c)
        s.commit()
    return back("/people")


MESSAGE_TIME = func.coalesce(Message.sent_at, Message.created_at)  # the time the list shows


def _messages_query(status: str, date_from: str, date_to: str):
    # by time, not id: SMS imported from the 2012 gateway get new ids but old dates
    q = select(Message).where(*_between(MESSAGE_TIME, date_from, date_to)).order_by(MESSAGE_TIME.desc(), Message.id.desc())
    return q.where(Message.status == status) if status else q


def _xlsx_response(data: bytes, name: str) -> Response:
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}-{utcnow().astimezone(settings.tz):%Y%m%d}.xlsx"'})


@router.get("/messages")
def messages(request: Request, status: str = "", date_from: str = Query("", alias="from"), date_to: str = Query("", alias="to"),
             u: str = Depends(user), s: Session = Depends(db)):
    dates = _between(MESSAGE_TIME, date_from, date_to)
    rows, pager = paginate(s, _messages_query(status, date_from, date_to), request)
    return page(request, "messages.html", user=u, messages=rows, pager=pager, status=status,
                statuses=counts(s, Message.status, *dates), date_from=date_from, date_to=date_to)


@router.get("/messages/export")
def export_messages(status: str = "", date_from: str = Query("", alias="from"), date_to: str = Query("", alias="to"),
                    u: str = Depends(user), s: Session = Depends(db)):
    return _xlsx_response(reports.messages_xlsx(s.scalars(_messages_query(status, date_from, date_to)).all()),
                          f"messages-{status or 'all'}")


def _router_client(request: Request) -> Rut240:
    workers = getattr(request.app.state, "workers", None)
    return workers.router if workers else Rut240(settings.rut_url, settings.rut_user, settings.rut_password,
                                                 settings.rut_modem, settings.rut_verify_tls)


def _inbox(request: Request, date_from: str, date_to: str) -> tuple[dict, str, list[str]]:
    """The router's inbox, its messages cut to the dates; plus the keys of every SMS on the SIM."""
    data, error = {}, ""
    try:
        data = _router_client(request).inbox()
    except (RouterError, ValueError) as e:  # ValueError: the router's answer wasn't JSON
        error = str(e)
    start, end = _day(date_from), _day(date_to, days=1)

    def in_dates(m: dict) -> bool:  # router time, as the page shows it; an unreadable date can't be ruled out
        t = sms_time(m)
        return t is None or ((not start or t >= start) and (not end or t < end))

    all_keys = [m["key"] for m in data.get("messages", [])]  # Delete all covers the whole SIM, not just these dates
    data["messages"] = [m for m in data.get("messages", []) if in_dates(m)]
    return data, error, all_keys


@router.get("/messages/inbox")
def messages_inbox(request: Request, date_from: str = Query("", alias="from"), date_to: str = Query("", alias="to"),
                   u: str = Depends(user), s: Session = Depends(db)):
    data, error, all_keys = _inbox(request, date_from, date_to)
    dates = _between(func.coalesce(Message.sent_at, Message.created_at), date_from, date_to)
    return page(request, "messages_inbox.html", user=u, statuses=counts(s, Message.status, *dates), status="", error=error,
                date_from=date_from, date_to=date_to, all_keys=all_keys, **data)


@router.get("/messages/inbox/export")
def export_inbox(request: Request, date_from: str = Query("", alias="from"), date_to: str = Query("", alias="to"),
                 u: str = Depends(user)):
    data, error, _ = _inbox(request, date_from, date_to)
    if error:
        return back("/messages/inbox", f"Can't export: {error}", error=True)
    return _xlsx_response(reports.inbox_xlsx(data.get("messages", [])), "inbox")


@router.post("/messages/inbox/delete")
def delete_inbox_messages(request: Request, key: list[str] = Form([]), date_from: str = Form("", alias="from"),
                          date_to: str = Form("", alias="to"), u: str = Depends(user)):
    """Delete only messages the page showed: a new SMS may have arrived, or taken over a freed slot."""
    url = "/messages/inbox"
    if date_from or date_to:
        url += "?" + urlencode({"from": date_from, "to": date_to})
    rut = _router_client(request)
    try:
        chosen = [m for m in rut.inbox()["messages"] if m["key"] in key]
        if not chosen:
            return back(url, "Nothing deleted: those messages are no longer on the SIM", error=True)
        rut.remove_messages([int(m["id"]) for m in chosen])
        left = {m["key"] for m in rut.inbox()["messages"]} & {m["key"] for m in chosen}
    except (RouterError, ValueError) as e:
        return back(url, f"Can't delete from the router: {e}", error=True)
    if left:
        return back(url, f"Deleted {len(chosen) - len(left)} of {len(chosen)}: the router kept {len(left)}, still on the SIM", error=True)
    return back(url, f"Deleted {len(chosen)} message{'s' if len(chosen) != 1 else ''} from the SIM")


@router.post("/messages/{mid}/retry")
def retry_message(mid: int, u: str = Depends(user), s: Session = Depends(db)):
    m = s.get(Message, mid)
    if m and m.legacy_id:
        return back("/messages", f"#{mid} is from the old system and can't be sent again", error=True)
    if m and m.status == "failed":
        m.status, m.attempts, m.next_attempt_at = "queued", 0, utcnow()
        s.commit()
    return back("/messages", f"#{mid} queued again")


SMS_SAMPLE = SimpleNamespace(tag="rT2", message="T2 Hi Alarm DC lama", value="28.000000", id=42)
SETTING_TEXT = ("site_name", "site_tz", "project_path", "alarm_dir", "alarm_start_at", "rut_url", "rut_user", "rut_modem")
SETTING_INT = ("web_port", "repeat_interval_min", "repeat_max")
SETTING_BOOL = ("send_on_normal", "rut_verify_tls", "repeat_enabled")


@router.get("/settings")
def settings_page(request: Request, u: str = Depends(superadmin), s: Session = Depends(db)):
    project = Path(settings.project_path) if settings.project_path else None
    checks = {
        "project": project is not None and tag_file(project).is_file(),
        "alarm_dir": settings.alarm_path.is_dir(),
    }
    previews = {}
    for k in ("alarm_sms", "normal_sms"):
        try:
            previews[k] = engine.fill(getattr(settings, k), SMS_SAMPLE, utcnow())
        except (KeyError, ValueError, IndexError):
            previews[k] = ""
    return page(request, "settings.html", user=u, checks=checks,
                config_file=CONFIG_FILE, previews=previews, sms_fields=engine.SMS_FIELDS)


@router.get("/settings/browse")
def browse_folders(path: str = "", u: str = Depends(superadmin)):
    """Folder picker: names of the server's folders only, never files. A browser dialog can't see them."""
    def item(name: str, full) -> dict:
        return {"name": name, "path": str(full), "project": os.path.isfile(tag_file(Path(full)))}

    if not path and WINDOWS:
        drives = [f"{c}:\\" for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")]
        return {"path": "", "parent": None, "project": False, "error": None,
                "folders": [{"name": d, "path": d, "project": False} for d in drives]}
    target, folders, error = Path(path or "/"), [], None
    try:
        if not target.is_absolute():
            raise ValueError("use a full path")
        with os.scandir(target) as entries:
            names = sorted((e.name for e in entries if e.is_dir()), key=str.casefold)
        folders = [item(n, target / n) for n in names]
    except OSError as e:
        error = f"Can't open this folder: {e.strerror or e}"
    except ValueError as e:
        error = f"Can't open this folder: {e}"
    if error:
        return {"path": path, "parent": "", "project": False, "error": error, "folders": []}
    top = target.parent == target
    return {"path": str(target), "parent": ("" if WINDOWS else None) if top else str(target.parent),
            "project": os.path.isfile(tag_file(target)), "error": None, "folders": folders}


@router.post("/settings")
async def save_settings(request: Request, u: str = Depends(superadmin)):
    form = await request.form()
    try:
        changes = {k: str(form.get(k, "")).strip() for k in SETTING_TEXT}
        changes |= {k: int(form.get(k) or 0) for k in SETTING_INT}
        changes |= {k: k in form for k in SETTING_BOOL}
        for k in ("alarm_sms", "normal_sms"):
            text = str(form.get(k, "")).replace("\r\n", "\n").strip()
            engine.check_template(text)
            changes[k] = text
        if not 1 <= changes["repeat_interval_min"] <= 30:
            raise ValueError("repeat interval must be 1 to 30 minutes")
        if not 1 <= changes["repeat_max"] <= 20:
            raise ValueError("maximum repeats must be 1 to 20")
        if form.get("rut_password"):
            changes["rut_password"] = form["rut_password"]
        port_changed = changes["web_port"] != settings.web_port
        cfg.save(changes)
    except Exception as e:
        return back("/settings", f"Not saved: {e}", error=True)
    if request.app.state.workers:
        request.app.state.workers.reload_router()
    return back("/settings", "Settings saved" + (". Restart the service to use the new web port." if port_changed else ""))


@router.post("/settings/sim-credit")
def sim_credit(request: Request, u: str = Depends(superadmin)):
    # a fixed code from settings, not user input: other USSD codes can spend credit or buy packages
    try:
        reply = " ".join(_router_client(request).ussd(settings.balance_ussd).split())
    except RouterError as e:
        return back("/settings", f"Couldn't check the credit: {e}", error=True)
    if not reply:
        return back("/settings", "Couldn't check the credit: no reply from the operator", error=True)
    return back("/settings", f"SIM credit ({settings.balance_ussd}): {reply}")


LEGACY_MAX_BYTES = 50 * 1024 * 1024


@router.post("/settings/import-legacy")
def import_legacy(file: UploadFile = File(), u: str = Depends(superadmin), s: Session = Depends(db)):
    """One-off import of the 2012 gateway's sent SMS (Gammu sentitems .sql export) into Messages."""
    raw = file.file.read(LEGACY_MAX_BYTES + 1)
    if len(raw) > LEGACY_MAX_BYTES:
        return back("/settings#import-legacy", "Not imported: the file is over 50 MB", error=True)
    try:
        added, existing, undated = legacy_import.import_sentitems(s, raw.decode("utf-8", errors="replace"))
    except ValueError as e:
        return back("/settings#import-legacy", f"Not imported: {e}", error=True)
    s.commit()
    msg = f"Imported {added} old SMS" + (f", {existing} were already there" if existing else "") + \
        (f", {undated} skipped for having no date" if undated else "")
    return back("/messages", msg)


@router.post("/settings/test-sms")
def test_sms(request: Request, phone: str = Form(), text: str = Form("Test from SMS gateway"), u: str = Depends(superadmin),
             s: Session = Depends(db)):
    try:
        engine.queue(s, [engine.normalize_phone(phone)], text, utcnow())
    except ValueError as e:
        return back("/settings", str(e), error=True)
    s.commit()
    wake_sender(request)
    return back("/messages", "Test SMS queued")


@router.get("/account")
def account(request: Request, u: str = Depends(user)):
    return page(request, "account.html", user=u)


@router.post("/account/password")
def change_password(request: Request, current: str = Form(), new: str = Form(), new2: str = Form(),
                    u: str = Depends(user), s: Session = Depends(db)):
    me = s.scalar(select(User).where(User.username == u))
    try:
        ok = me is not None and hasher.verify(me.password_hash, current)
    except VerificationError:
        ok = False
    if not ok:
        return back("/account", "Current password is wrong", error=True)
    if len(new) < 8 or new != new2:
        return back("/account", "New passwords differ or are shorter than 8 characters", error=True)
    if new == DEFAULTS.get(u):
        return back("/account", "Choose a password other than the default", error=True)
    me.password_hash = hasher.hash(new)
    s.commit()
    request.session["default_pw"] = False
    return back("/account", "Password changed")
