"""Build owner-requested incident reports without including private destinations."""

from datetime import datetime, timezone
from html import escape
from io import BytesIO
from typing import Iterable

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import AssessmentRecord, Evidence, Incident, IncidentEvent, NotificationAttempt


_NAVY = colors.HexColor("#12243A")
_BLUE = colors.HexColor("#285A82")
_PALE_BLUE = colors.HexColor("#EDF3F8")
_SLATE = colors.HexColor("#536273")


def _utc_text(value: datetime | None) -> str:
    if value is None:
        return "Not recorded"
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", " UTC"
    )


def _paragraph(value: object, style: ParagraphStyle) -> Paragraph:
    raw_text = str(value if value is not None else "Not recorded")
    text = escape(raw_text.encode("cp1252", errors="replace").decode("cp1252"))
    return Paragraph(text.replace("\n", "<br/>"), style)


def _table(rows: list[list[object]], widths: list[float], styles) -> Table:
    formatted = [
        [_paragraph(cell, styles["ReportCell"]) for cell in row]
        for row in rows
    ]
    table = Table(formatted, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CCD5DF")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _PALE_BLUE]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return table


def build_incident_report(
    incident: Incident,
    assessments: Iterable[AssessmentRecord],
    notifications: Iterable[NotificationAttempt],
    evidence_records: Iterable[Evidence],
    generated_at: datetime | None = None,
) -> bytes:
    output = BytesIO()
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            "ReportTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=20,
            leading=25,
            textColor=_NAVY,
            alignment=TA_CENTER,
            spaceAfter=5 * mm,
        )
    )
    styles.add(
        ParagraphStyle(
            "ReportSection",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=16,
            textColor=_BLUE,
            spaceBefore=5 * mm,
            spaceAfter=2 * mm,
        )
    )
    styles.add(
        ParagraphStyle(
            "ReportCell",
            parent=styles["BodyText"],
            fontName="Helvetica",
            fontSize=8,
            leading=11,
            textColor=_NAVY,
            wordWrap="CJK",
        )
    )
    styles.add(
        ParagraphStyle(
            "ReportDisclaimer",
            parent=styles["BodyText"],
            fontName="Helvetica",
            fontSize=8,
            leading=11,
            textColor=_SLATE,
            backColor=_PALE_BLUE,
            borderColor=colors.HexColor("#CCD5DF"),
            borderWidth=0.5,
            borderPadding=7,
            spaceAfter=4 * mm,
        )
    )
    doc = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=17 * mm,
        leftMargin=17 * mm,
        topMargin=17 * mm,
        bottomMargin=18 * mm,
        title=f"SHIELD Incident Report {incident.reference}",
        author="SHIELD",
        pageCompression=0,
    )
    generated_at = generated_at or datetime.now(timezone.utc)
    events = sorted(
        incident.events,
        key=lambda item: (
            _utc_text(item.created_at),
            item.id,
        ),
    )
    attempts = sorted(notifications, key=lambda item: (item.created_at, item.id))
    records = sorted(evidence_records, key=lambda item: (item.created_at, item.id))
    assessment_records = sorted(
        assessments, key=lambda item: (item.created_at, item.id)
    )

    story = [
        Paragraph("SHIELD Incident Report", styles["ReportTitle"]),
        _paragraph(
            "System-generated record. Notifications shown are simulated attempts, "
            "not delivery receipts. This report is not proof of legal admissibility.",
            styles["ReportDisclaimer"],
        ),
        _table(
            [
                ["Incident reference", incident.reference],
                ["Status", incident.status],
                ["Created (UTC)", _utc_text(incident.created_at)],
                ["Last updated (UTC)", _utc_text(incident.updated_at)],
                ["Report generated (UTC)", _utc_text(generated_at)],
            ],
            [52 * mm, 124 * mm],
            styles,
        ),
        Paragraph("Incident chronology", styles["ReportSection"]),
        _paragraph(
            "Chronology included at the owner's request. Review it before sharing.",
            styles["ReportCell"],
        ),
        Spacer(1, 2 * mm),
    ]
    if events:
        story.append(
            _table(
                [
                    ["Time (UTC)", "Event", "Recorded detail"],
                    *[
                        [
                            _utc_text(event.created_at),
                            event.event_type.replace("_", " "),
                            event.detail or "No additional detail.",
                        ]
                        for event in events
                    ],
                ],
                [37 * mm, 42 * mm, 97 * mm],
                styles,
            )
        )
    else:
        story.append(_paragraph("No chronology events are recorded.", styles["ReportCell"]))

    story.append(Paragraph("Linked assessment history", styles["ReportSection"]))
    story.append(
        _paragraph(
            "Advisory, rule-based records associated with this incident; not a validated "
            "threat prediction.",
            styles["ReportCell"],
        )
    )
    story.append(Spacer(1, 2 * mm))
    if assessment_records:
        story.append(
            _table(
                [
                    ["Time (UTC)", "Level", "Assessment record"],
                    *[
                        [
                            _utc_text(item.created_at),
                            item.level,
                            f"{item.explanation}\nSuggested action: {item.recommended_action}",
                        ]
                        for item in assessment_records
                    ],
                ],
                [37 * mm, 36 * mm, 103 * mm],
                styles,
            )
        )
    else:
        story.append(
            _paragraph("No assessment history is linked to this incident.", styles["ReportCell"])
        )

    story.append(Paragraph("Simulated communication attempts", styles["ReportSection"]))
    story.append(
        _paragraph(
            "DEMO/SIMULATED ONLY. No SMS, email, WhatsApp message, or emergency-service "
            "request is sent by this report.",
            styles["ReportCell"],
        )
    )
    story.append(Spacer(1, 2 * mm))
    if attempts:
        story.append(
            _table(
                [
                    ["Time (UTC)", "Channel", "Recorded status"],
                    *[
                        [
                            _utc_text(item.created_at),
                            item.channel,
                            f"{item.status} - simulated only",
                        ]
                        for item in attempts
                    ],
                ],
                [55 * mm, 51 * mm, 70 * mm],
                styles,
            )
        )
    else:
        story.append(_paragraph("No notification attempts are recorded.", styles["ReportCell"]))

    story.append(Paragraph("Evidence inventory and integrity", styles["ReportSection"]))
    story.append(
        _paragraph(
            "Original evidence files are not included. The status and timestamp below show "
            "the latest stored verification only; SHA-256 matching does not prove authenticity.",
            styles["ReportCell"],
        )
    )
    story.append(Spacer(1, 2 * mm))
    if records:
        story.append(
            _table(
                [
                    ["Filename", "SHA-256", "Latest status", "Last verified (UTC)"],
                    *[
                        [
                            item.filename,
                            item.sha256_hash,
                            item.status,
                            _utc_text(item.integrity_verified_at),
                        ]
                        for item in records
                    ],
                ],
                [43 * mm, 66 * mm, 28 * mm, 39 * mm],
                styles,
            )
        )
    else:
        story.append(_paragraph("No evidence files are attached.", styles["ReportCell"]))

    def draw_footer(canvas, _document):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#CCD5DF"))
        canvas.line(17 * mm, 13 * mm, A4[0] - 17 * mm, 13 * mm)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(_SLATE)
        canvas.drawString(17 * mm, 8 * mm, "SHIELD - System-generated - Not legal proof")
        canvas.drawRightString(A4[0] - 17 * mm, 8 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    doc.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return output.getvalue()
