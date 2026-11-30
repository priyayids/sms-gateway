"""Downloadable reports: incidents, messages and the SIM inbox as Excel, one incident as PDF."""

import math
from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import STATE_LABELS, Incident, Message
from app.settings import settings

XLSX_COLUMNS = (("ID", 8), ("Tag", 16), ("Message", 44), ("Value", 10), ("Raised", 20), ("Normalized", 20),
                ("Status", 11), ("SMS sent", 10), ("SMS failed", 10))
XLSX_TIME = "dd/mm/yyyy hh:mm:ss"


def _site_time(ts: datetime | None) -> datetime | None:
    return ts.astimezone(settings.tz).replace(tzinfo=None) if ts else None  # Excel has no time zones


def _number(value: str) -> float | str:
    try:
        n = float(value)
    except ValueError:
        return value
    return n if math.isfinite(n) else value


def _xlsx(title: str, columns: tuple, rows, text: tuple = (), times: tuple = ()) -> bytes:
    """One sheet with a bold frozen header and a filter. `text`/`times` are 1-based column numbers."""
    wb = Workbook()
    ws = wb.active
    ws.title = title
    ws.append([name for name, _ in columns])
    for cell, (_, width) in zip(ws[1], columns):
        cell.font = Font(bold=True)
        ws.column_dimensions[cell.column_letter].width = width
    ws.freeze_panes = "A2"
    for values in rows:
        ws.append([None if n in text else v for n, v in enumerate(values, 1)])
        row = ws.max_row
        for col in text:
            cell = ws.cell(row, col, ILLEGAL_CHARACTERS_RE.sub("", values[col - 1] or ""))
            cell.data_type = "s"  # text from alarms, SMS or the SIM must never run as a formula
        for col in times:
            ws.cell(row, col).number_format = XLSX_TIME
    ws.auto_filter.ref = ws.dimensions
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def incidents_xlsx(incidents: list[Incident], sms: dict[tuple[int, str], int]) -> bytes:
    """`sms` counts messages by (incident id, status)."""
    return _xlsx("Incidents", XLSX_COLUMNS, ([i.id, i.tag, i.message, _number(i.value), _site_time(i.raised_at),
                                             _site_time(i.normalized_at), STATE_LABELS.get(i.state, i.state), sms.get((i.id, "sent"), 0),
                                             sms.get((i.id, "failed"), 0)] for i in incidents), text=(2, 3), times=(5, 6))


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
