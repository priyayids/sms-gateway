"""Downloadable reports: incidents, messages and the SIM inbox as Excel, one incident as PDF."""

from collections.abc import Callable
from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.alarm_history import AlarmRow
from app.models import STATE_LABELS, Incident, Message
from app.settings import settings

XLSX_COLUMNS = (("No.", 7), ("Tag", 16), ("Alarm message", 44), ("Active time", 20),
                ("Normalized time", 20), ("Acknowledged time", 20))
XLSX_TIME = "dd/mm/yyyy hh:mm:ss"
PROGRESS_EVERY = 2000


def _site_time(ts: datetime | None) -> datetime | None:
    return ts.astimezone(settings.tz).replace(tzinfo=None) if ts else None  # Excel has no time zones


def _xlsx(title: str, columns: tuple, rows, text: tuple = (), times: tuple = (),
          progress: Callable[[int], None] | None = None) -> bytes:
    """One sheet with a bold frozen header and a filter. `text`/`times` are 1-based column numbers.

    Streams rows (write-only workbook): each row is written once, so a year of alarms takes seconds, not hours.
    `progress(rows written)` is called every PROGRESS_EVERY rows.
    """
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(title)
    for n, (_, width) in enumerate(columns, 1):
        ws.column_dimensions[get_column_letter(n)].width = width
    ws.freeze_panes = "A2"
    bold = Font(bold=True)
    ws.append([_cell(ws, name, font=bold) for name, _ in columns])
    count = 0
    for values in rows:
        out = list(values)
        for col in text:
            s = ILLEGAL_CHARACTERS_RE.sub("", out[col - 1] or "")
            if s.startswith("="):  # text from alarms, SMS or the SIM must never run as a formula
                s = _cell(ws, s)
                s.data_type = "s"
            out[col - 1] = s or None
        for col in times:
            if out[col - 1] is not None:
                out[col - 1] = _cell(ws, out[col - 1], number_format=XLSX_TIME)
        ws.append(out)
        count += 1
        if progress and count % PROGRESS_EVERY == 0:
            progress(count)
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{count + 1}"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _cell(ws, value, **style) -> WriteOnlyCell:
    c = WriteOnlyCell(ws, value=value)
    for k, v in style.items():
        setattr(c, k, v)
    return c


def incidents_xlsx(rows: list[AlarmRow], progress: Callable[[int], None] | None = None) -> bytes:
    """Incidents compiled from the alarm files, in the order the page shows them."""
    return _xlsx("Incidents", XLSX_COLUMNS, ([n, r.tag, r.message, _site_time(r.active_at), _site_time(r.normalized_at),
                                             _site_time(r.acked_at)] for n, r in enumerate(rows, 1)),
                 text=(2, 3), times=(4, 5, 6), progress=progress)


MESSAGE_COLUMNS = (("ID", 8), ("Time", 20), ("Number", 18), ("Message", 60), ("Status", 10), ("Attempts", 10),
                   ("Error", 40), ("Incident", 10), ("Source", 14))


def messages_xlsx(messages: list[Message]) -> bytes:
    return _xlsx("Messages", MESSAGE_COLUMNS, ([m.id, _site_time(m.sent_at or m.created_at), m.phone, m.body, m.status,
                                               m.attempts, m.error or "", m.incident_id,
                                               "old system" if m.legacy_id else "gateway"] for m in messages),
                 text=(3, 4, 7), times=(2,))


SUMMARY_COLUMNS = (("Tag", 16), ("Alarm message", 44), ("Description", 30), ("Type", 8), ("Groups", 24),
                   ("Recipients", 11), ("Incidents", 10), ("SMS sent", 10), ("Last alarm", 20), ("Status", 16))


def summary_xlsx(rows: list[dict]) -> bytes:
    """Alarm groups → Summary: one row per rule, as the tab shows it."""
    return _xlsx("Alarm summary", SUMMARY_COLUMNS, ([r["rule"].tag, r["rule"].message or "Any message of this tag", r["rule"].description,
                                                    r["type"], ", ".join(g.name for g in r["rule"].groups), r["recipients"],
                                                    r["incidents"], r["sent"], _site_time(r["last"]), r["status"]] for r in rows),
                 text=(1, 2, 3, 5), times=(9,))


def inbox_xlsx(messages: list[dict]) -> bytes:
    """Received SMS as the router lists them; its dates are kept as the router's text."""
    return _xlsx("Inbox", (("Router time", 20), ("From", 18), ("Message", 60), ("Status", 10)),
                 ([m.get("date", ""), m.get("sender", ""), m.get("message", ""), m.get("status", "")] for m in messages),
                 text=(1, 2, 3, 4))


# shortcut: built-in Helvetica has no glyphs beyond Western European text; embed a TTF if alarm texts ever need them
_BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=12)
_SMALL = ParagraphStyle("small", parent=_BODY, fontSize=8, leading=11, textColor=colors.HexColor("#6b6b66"))
_TITLE = ParagraphStyle("title", parent=_BODY, fontName="Helvetica-Bold", fontSize=16, leading=20, spaceAfter=4)
_HEADING = ParagraphStyle("heading", parent=_BODY, fontName="Helvetica-Bold", fontSize=10, leading=14, spaceAfter=4)
_RULE = colors.HexColor("#d8d8d3")


def _p(text: object, style: ParagraphStyle = _BODY) -> Paragraph:
    return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)  # Paragraph parses markup; alarm text is not markup


def _pdf_time(ts: datetime | None) -> str:
    return ts.astimezone(settings.tz).strftime("%d %b %Y, %H:%M:%S") if ts else "-"


def _footer(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#6b6b66"))
    canvas.drawString(20 * mm, 12 * mm, f"© {datetime.now().year} PT Cube Teknologi Indonesia")
    canvas.drawRightString(A4[0] - 20 * mm, 12 * mm, f"Page {doc.page}")
    canvas.restoreState()


def incident_pdf(inc: Incident, messages: list[Message], now: datetime) -> bytes:
    facts = [("Incident", f"#{inc.id}"), ("Status", STATE_LABELS.get(inc.state, inc.state)), ("Tag", inc.tag), ("Value at raise", inc.value or "-"),
             ("Raised", _pdf_time(inc.raised_at)), ("Normalized", _pdf_time(inc.normalized_at)),
             ("Rule", (inc.rule.description or inc.rule.tag) if inc.rule else "none"), ("Repeats sent", inc.repeats_sent)]
    table = Table([[_p(k, _SMALL), _p(v)] for k, v in facts], colWidths=[35 * mm, 135 * mm])
    table.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, _RULE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LEFTPADDING", (0, 0), (0, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 3),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story = [_p(f"{settings.site_name} · Incident report", _SMALL), Spacer(1, 3 * mm), _p(inc.message, _TITLE),
             _p(f"Generated {_pdf_time(now)}", _SMALL), Spacer(1, 6 * mm), table, Spacer(1, 8 * mm),
             _p("SMS history", _HEADING)]
    if messages:
        rows = [[_p(h, _SMALL) for h in ("Time", "Number", "Status", "Text")]]
        for m in messages:
            text = m.body + (f"\nError: {m.error}" if m.error else "")
            rows.append([_p(_pdf_time(m.sent_at or m.created_at)), _p(m.phone), _p(m.status), _p(text)])
        history = Table(rows, colWidths=[36 * mm, 32 * mm, 16 * mm, 86 * mm], repeatRows=1)
        history.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, _RULE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                     ("LEFTPADDING", (0, 0), (0, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 3),
                                     ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        story.append(history)
    else:
        story.append(_p("No SMS was linked to this alarm. It had no rule, or was part of a flood summary."))
    out = BytesIO()
    SimpleDocTemplate(out, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=20 * mm, bottomMargin=20 * mm,
                      title=f"Incident {inc.id}", author=settings.site_name).build(story, onFirstPage=_footer, onLaterPages=_footer)
    return out.getvalue()
