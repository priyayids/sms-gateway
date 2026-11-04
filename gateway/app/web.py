import os
import string
from datetime import datetime, timedelta
from types import SimpleNamespace
from pathlib import Path
from urllib.parse import quote, urlencode

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import engine, reports
from app import settings as cfg
from app.alarm_file import AlarmEvent
from app.aveva_project import read_alarm_defs, tag_file
from app.db import SessionLocal
from app.models import Contact, Group, Incident, Message, Rule, User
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


templates.env.filters.update(local=_local, ago=_ago)
templates.env.globals.update(settings=settings, year=datetime.now().year)


def db():
    with SessionLocal() as s:
        yield s


def user(request: Request) -> str:
    name = request.session.get("user")
    if not name:
        raise HTTPException(303, headers={"Location": "/login"})
    return name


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
    request.session["default_pw"] = password == DEFAULT_PASSWORD  # nag until it's changed
    return back("/")


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return back("/login")


# ---- first run ----

DEFAULT_USER, DEFAULT_PASSWORD = "admin", "admin123"


def ensure_default_admin() -> None:
    """An empty database gets the default login; the console warns until its password is changed."""
    with SessionLocal() as s:
        if not s.scalar(select(func.count()).select_from(User)):
            s.add(User(username=DEFAULT_USER, password_hash=hasher.hash(DEFAULT_PASSWORD)))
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
        "failed": s.scalar(select(func.count()).where(Message.status == "failed")),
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

@router.get("/")
def dashboard(request: Request, u: str = Depends(user), s: Session = Depends(db)):
    open_ = s.scalars(select(Incident).where(Incident.state == "open").order_by(Incident.id.desc())).all()
    recent = s.scalars(select(Message).order_by(Message.id.desc()).limit(8)).all()
    day_start = utcnow().astimezone(settings.tz).replace(hour=0, minute=0, second=0, microsecond=0)
    sent_today = s.scalar(select(func.count()).where(Message.status == "sent", Message.sent_at >= day_start))
    return page(request, "dashboard.html", user=u, incidents=open_, messages=recent, states=counts(s, Incident.state),
                sent_today=sent_today, health=health_data(s))


ROWS_ON_PAGE = 300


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


@router.get("/incidents")
def incidents(request: Request, state: str = "", date_from: str = Query("", alias="from"), date_to: str = Query("", alias="to"),
              u: str = Depends(user), s: Session = Depends(db)):
    dates = _between(Incident.raised_at, date_from, date_to)
    q = select(Incident).where(*dates).order_by(Incident.id.desc()).limit(ROWS_ON_PAGE)
    if state:
        q = q.where(Incident.state == state)
    states = counts(s, Incident.state, *dates)
    return page(request, "incidents.html", user=u, incidents=s.scalars(q).all(), state=state, states=states,
                date_from=date_from, date_to=date_to, limit=ROWS_ON_PAGE,
                total=states.get(state, 0) if state else sum(states.values()))


@router.get("/incidents/export")  # before /incidents/{iid}
def export_incidents(state: str = "", date_from: str = Query("", alias="from"), date_to: str = Query("", alias="to"),
                     u: str = Depends(user), s: Session = Depends(db)):
    q = select(Incident).where(*_between(Incident.raised_at, date_from, date_to)).order_by(Incident.id.desc())
    if state:
        q = q.where(Incident.state == state)
    sms = {(i, st): n for i, st, n in s.execute(
        select(Message.incident_id, Message.status, func.count()).group_by(Message.incident_id, Message.status))}
    name = f"incidents-{utcnow().astimezone(settings.tz):%Y%m%d}.xlsx"
    return Response(reports.incidents_xlsx(s.scalars(q).all(), sms),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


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


@router.get("/rules")
def rules(request: Request, tag: str = "", message: str = "", u: str = Depends(user), s: Session = Depends(db)):
    all_rules = s.scalars(select(Rule).order_by(Rule.tag, Rule.message)).all()
    return page(request, "rules.html", user=u, rules=[r for r in all_rules if r.groups],
                unassigned=sum(1 for r in all_rules if not r.groups),
                groups=s.scalars(select(Group).order_by(Group.name)).all(), new_tag=tag, new_message=message)


@router.post("/rules/import")
def import_rules(u: str = Depends(user), s: Session = Depends(db)):
    """Sync the alarm list with the AVEVA project (legacy "Alarm Group → Import", without its reset).

    New alarms are added with no groups. Existing rules keep their groups; only the
    description follows the project. Alarms no longer in the project are flagged, never deleted here.
    """
    if not settings.project_path:
        return back("/settings", "Set the AVEVA project folder first", error=True)
    try:
        defs = read_alarm_defs(Path(settings.project_path))
    except OSError as e:
        return back("/alarm-groups", f"Can't read {tag_file(Path(settings.project_path))}: {e.strerror or e}", error=True)
    by_key = {(d.tag, d.message): d for d in defs}
    tags = {d.tag for d in defs}
    added = updated = 0
    rules = s.scalars(select(Rule)).all()
    for r in rules:
        d = by_key.get((r.tag, r.message))
        r.in_project = d is not None if r.message is not None else r.tag in tags  # tag-wide rule: tag still exists
        if d and d.description and r.description != d.description:
            r.description = d.description
            updated += 1
    have = {(r.tag, r.message) for r in rules}
    for key, d in by_key.items():
        if key not in have:
            s.add(Rule(tag=d.tag, message=d.message, description=d.description, in_project=True))
            added += 1
    s.commit()
    gone = sum(1 for r in rules if r.in_project is False)
    msg = f"Synced with the project: {added} new, {updated} updated, {len(by_key) - added} existing kept as they are"
    return back("/alarm-groups", msg + (f", {gone} no longer in the project (kept, marked below)" if gone else ""))


@router.post("/rules/delete-gone")
def delete_gone_rules(u: str = Depends(user), s: Session = Depends(db)):
    gone = s.scalars(select(Rule).where(Rule.in_project.is_(False))).all()
    for r in gone:
        s.delete(r)
    s.commit()
    return back("/alarm-groups", f"Deleted {len(gone)} alarms that are no longer in the project")


@router.get("/alarm-groups")
def alarm_groups(request: Request, q: str = "", u: str = Depends(user), s: Session = Depends(db)):
    query = select(Rule).order_by(Rule.tag, Rule.message)
    if q:
        like = f"%{q}%"
        query = query.where(Rule.tag.ilike(like) | Rule.message.ilike(like) | Rule.description.ilike(like))
    gone = s.scalar(select(func.count()).select_from(Rule).where(Rule.in_project.is_(False)))
    rules = s.scalars(query).all()
    return page(request, "alarm_groups.html", user=u, rules=rules, q=q, gone=gone,
                groups=s.scalars(select(Group).order_by(Group.name)).all(), project=settings.project_path)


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


def _save_rule(s: Session, rule: Rule, tag, message, description, group_ids):
    rule.tag, rule.message, rule.description = tag.strip(), message.strip() or None, description.strip()
    rule.groups = list(s.scalars(select(Group).where(Group.id.in_(group_ids))).all())


@router.post("/rules")
def create_rule(tag: str = Form(), message: str = Form(""), description: str = Form(""), group_ids: list[int] = Form([]),
                u: str = Depends(user), s: Session = Depends(db)):
    rule = Rule()
    _save_rule(s, rule, tag, message, description, group_ids)
    s.add(rule)
    s.commit()
    return back("/rules", f"Rule for {rule.tag} created")


@router.post("/rules/{rid}")
def update_rule(rid: int, tag: str = Form(), message: str = Form(""), description: str = Form(""),
                group_ids: list[int] = Form([]), enabled: bool = Form(False), u: str = Depends(user), s: Session = Depends(db)):
    rule = s.get(Rule, rid)
    if rule is None:
        return back("/rules", f"Rule #{rid} not found", error=True)
    _save_rule(s, rule, tag, message, description, group_ids)
    rule.enabled = enabled
    s.commit()
    return back("/rules", "Saved")


@router.post("/rules/{rid}/delete")
def delete_rule(rid: int, u: str = Depends(user), s: Session = Depends(db)):
    if rule := s.get(Rule, rid):
        s.delete(rule)
        s.commit()
    return back("/rules", "Rule deleted")


@router.get("/people")
def people(request: Request, u: str = Depends(user), s: Session = Depends(db)):
    return page(request, "people.html", user=u, contacts=s.scalars(select(Contact).order_by(Contact.name)).all(),
                groups=s.scalars(select(Group).order_by(Group.name)).all())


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
        s.add(Group(name=name.strip(), description=description.strip()))
        s.commit()
    except IntegrityError:
        return back("/people", "That group already exists", error=True)
    return back("/people", f"Group {name} created")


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


@router.get("/messages")
def messages(request: Request, status: str = "", date_from: str = Query("", alias="from"), date_to: str = Query("", alias="to"),
             u: str = Depends(user), s: Session = Depends(db)):
    dates = _between(func.coalesce(Message.sent_at, Message.created_at), date_from, date_to)  # the time the list shows
    q = select(Message).where(*dates).order_by(Message.id.desc()).limit(ROWS_ON_PAGE)
    if status:
        q = q.where(Message.status == status)
    statuses = counts(s, Message.status, *dates)
    return page(request, "messages.html", user=u, messages=s.scalars(q).all(), status=status, statuses=statuses,
                date_from=date_from, date_to=date_to, limit=ROWS_ON_PAGE,
                total=statuses.get(status, 0) if status else sum(statuses.values()))


def _router_client(request: Request) -> Rut240:
    workers = getattr(request.app.state, "workers", None)
    return workers.router if workers else Rut240(settings.rut_url, settings.rut_user, settings.rut_password,
                                                 settings.rut_modem, settings.rut_verify_tls)


@router.get("/messages/inbox")
def messages_inbox(request: Request, date_from: str = Query("", alias="from"), date_to: str = Query("", alias="to"),
                   u: str = Depends(user), s: Session = Depends(db)):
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
    dates = _between(func.coalesce(Message.sent_at, Message.created_at), date_from, date_to)
    return page(request, "messages_inbox.html", user=u, statuses=counts(s, Message.status, *dates), status="", error=error,
                date_from=date_from, date_to=date_to, all_keys=all_keys, **data)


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
    if m and m.status == "failed":
        m.status, m.attempts, m.next_attempt_at = "queued", 0, utcnow()
        s.commit()
    return back("/messages", f"#{mid} queued again")


SMS_SAMPLE = SimpleNamespace(tag="rT2", message="T2 Hi Alarm DC lama", value="28.000000", id=42)
SETTING_TEXT = ("site_name", "site_tz", "project_path", "alarm_dir", "alarm_start_at", "rut_url", "rut_user", "rut_modem")
SETTING_INT = ("web_port", "repeat_interval_min", "repeat_max")
SETTING_BOOL = ("send_on_normal", "rut_verify_tls", "repeat_enabled")


@router.get("/settings")
def settings_page(request: Request, u: str = Depends(user), s: Session = Depends(db)):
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
                test_alarms=test_alarm_options(s),
                config_file=CONFIG_FILE, previews=previews, sms_fields=engine.SMS_FIELDS)


@router.get("/settings/browse")
def browse_folders(path: str = "", u: str = Depends(user)):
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
async def save_settings(request: Request, u: str = Depends(user)):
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
def sim_credit(request: Request, u: str = Depends(user)):
    # a fixed code from settings, not user input: other USSD codes can spend credit or buy packages
    try:
        reply = " ".join(_router_client(request).ussd(settings.balance_ussd).split())
    except RouterError as e:
        return back("/settings", f"Couldn't check the credit: {e}", error=True)
    if not reply:
        return back("/settings", "Couldn't check the credit: no reply from the operator", error=True)
    return back("/settings", f"SIM credit ({settings.balance_ussd}): {reply}")


@router.post("/settings/test-sms")
def test_sms(request: Request, phone: str = Form(), text: str = Form("Test from SMS gateway"), u: str = Depends(user),
             s: Session = Depends(db)):
    try:
        engine.queue(s, [engine.normalize_phone(phone)], text, utcnow())
    except ValueError as e:
        return back("/settings", str(e), error=True)
    s.commit()
    wake_sender(request)
    return back("/messages", "Test SMS queued")


@router.post("/account/password")
def change_password(request: Request, current: str = Form(), new: str = Form(), new2: str = Form(),
                    u: str = Depends(user), s: Session = Depends(db)):
    me = s.scalar(select(User).where(User.username == u))
    try:
        ok = me is not None and hasher.verify(me.password_hash, current)
    except VerificationError:
        ok = False
    if not ok:
        return back("/settings#account", "Current password is wrong", error=True)
    if len(new) < 8 or new != new2:
        return back("/settings#account", "New passwords differ or are shorter than 8 characters", error=True)
    if new == DEFAULT_PASSWORD:
        return back("/settings#account", "Choose a password other than the default", error=True)
    me.password_hash = hasher.hash(new)
    s.commit()
    request.session["default_pw"] = False
    return back("/settings", "Password changed")


def test_alarm_options(s: Session) -> list[tuple[str, str]]:
    """(tag, message) pairs that would text someone: routed exact rules, or the known messages of a routed tag."""
    rules = s.scalars(select(Rule).where(Rule.enabled).order_by(Rule.tag, Rule.message)).all()
    known: dict[str, list[str]] = {}
    for r in rules:
        if r.message:
            known.setdefault(r.tag, []).append(r.message)
    out = []
    for r in rules:
        if r.groups:
            out += [(r.tag, r.message)] if r.message else [(r.tag, m) for m in known.get(r.tag) or [f"{r.tag} test alarm"]]
    return list(dict.fromkeys(out))


@router.post("/test-alarm")
def test_alarm(request: Request, alarm: str = Form(), action: str = Form("raise"), value: str = Form(""),
               u: str = Depends(user), s: Session = Depends(db)):
    """Feed a fake AVEVA alarm line into the real engine: same routing, same SMS, really sent."""
    tag, _, message = alarm.partition("|")
    now = utcnow()
    raised_at = now
    if action != "raise":
        inc = s.scalar(select(Incident).where(Incident.tag == tag, Incident.message == message,
                                              Incident.state != "closed").order_by(Incident.id.desc()))
        if inc is None:
            return back("/settings#test-alarm", f"No active {message} to {action}; raise it first", error=True)
        raised_at = inc.raised_at
    ev = AlarmEvent(tag=tag, message=message, value=value.strip(), raised_at=raised_at, active=action != "normal",
                    ack_pending=True, normalized_at=now if action == "normal" else None)
    engine.process_events(s, [ev], now)
    s.commit()
    wake_sender(request)
    label = {"raise": "raised", "normal": "back to normal"}.get(action, action)
    return back("/incidents", f"Test alarm {label}: {message}")
