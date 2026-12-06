"""ReportLab PDF report generator."""

from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from backend.services.excel_exporter import ExportGenerationError
from backend.storage import SessionData

NAVY = colors.HexColor("#0F294A")
SLATE_BG = colors.HexColor("#F1F5F9")
BORDER_GRAY = colors.HexColor("#CBD5E1")
TEXT_DARK = colors.HexColor("#1E293B")
TEXT_MUTED = colors.HexColor("#475569")


def generate_pdf_report(session: SessionData) -> bytes:
    """Generate a professionally formatted PDF report containing summary and status note."""
    if session.summary is None or session.data_quality is None or session.status_note is None:
        raise ExportGenerationError("Session has not been processed yet.")

    try:
        buf = io.BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=letter,
            leftMargin=0.6 * inch,
            rightMargin=0.6 * inch,
            topMargin=0.6 * inch,
            bottomMargin=0.6 * inch,
            title=f"SmartFlow Report - {session.filename}",
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "SFTitle",
            parent=styles["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=17,
            textColor=NAVY,
            spaceAfter=4,
        )
        subtitle_style = ParagraphStyle(
            "SFSubtitle",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=9.5,
            textColor=TEXT_MUTED,
            spaceAfter=10,
        )
        section_style = ParagraphStyle(
            "SFSection",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            textColor=NAVY,
            spaceBefore=12,
            spaceAfter=6,
        )
        body_style = ParagraphStyle(
            "SFBody",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=9.5,
            leading=13.5,
            textColor=TEXT_DARK,
        )
        table_cell_style = ParagraphStyle(
            "SFCell",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=11,
            textColor=TEXT_DARK,
        )

        story = []
        summary = session.summary
        dq = session.data_quality
        note = session.status_note
        proc_date = session.rules.processing_date.isoformat() if session.rules else ""

        # Header
        story.append(Paragraph("SmartFlow — Exception &amp; Status Report", title_style))
        story.append(
            Paragraph(
                f"<b>Source File:</b> {escape(session.filename)} &nbsp;|&nbsp; "
                f"<b>Processing Date:</b> {escape(proc_date)} &nbsp;|&nbsp; "
                f"<b>Overall Status:</b> {escape(summary.overall_status)}",
                subtitle_style,
            )
        )
        story.append(HRFlowable(width="100%", thickness=1.5, color=NAVY, spaceAfter=10))

        # Executive Summary KPIs
        story.append(Paragraph("1. Executive Summary", section_style))
        kpi_data = [
            ["Total Records", "Clean Records", "Affected Records", "Exception Instances"],
            [
                str(summary.total_records),
                str(summary.records_without_exceptions),
                f"{summary.records_with_exceptions} ({summary.affected_record_rate_pct:.1f}%)",
                str(summary.total_exception_instances),
            ],
        ]
        kpi_table = Table(kpi_data, colWidths=[1.75 * inch] * 4)
        kpi_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 9),
                    ("BACKGROUND", (0, 1), (-1, 1), SLATE_BG),
                    ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 1), (-1, 1), 11),
                    ("TEXTCOLOR", (0, 1), (-1, 1), NAVY),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        story.append(kpi_table)
        story.append(Spacer(1, 10))

        # Status Note
        story.append(
            Paragraph(
                f"2. Business Status Note ({escape(note.approval_status)} — Source: {escape(note.active_draft_source.title())})",
                section_style,
            )
        )
        note_html = "<br/>".join(escape(line) for line in note.current_text.splitlines())
        note_box = Table([[Paragraph(note_html, body_style)]], colWidths=[7.3 * inch])
        note_box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), SLATE_BG),
                    ("BOX", (0, 0), (-1, -1), 0.8, NAVY),
                    ("LEFTPADDING", (0, 0), (-1, -1), 10),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.append(note_box)
        story.append(Spacer(1, 10))

        # Category Breakdown
        story.append(Paragraph("3. Exception Category Breakdown", section_style))
        cat_rows = [
            [
                "Category",
                "Affected Records",
                "Exception Instances",
                "% of Total Records",
                "% of Instances",
            ]
        ]
        if summary.category_breakdown:
            for c in summary.category_breakdown:
                cat_rows.append(
                    [
                        c.category,
                        str(c.affected_record_count),
                        str(c.instance_count),
                        f"{c.pct_of_total_records:.2f}%",
                        f"{c.pct_of_exception_instances:.2f}%",
                    ]
                )
        else:
            cat_rows.append(["No exceptions detected", "0", "0", "0.00%", "0.00%"])

        cat_table = Table(
            cat_rows,
            colWidths=[2.1 * inch, 1.3 * inch, 1.4 * inch, 1.3 * inch, 1.2 * inch],
        )
        cat_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                    ("ALIGN", (0, 0), (0, -1), "LEFT"),
                    ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_BG]),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(cat_table)
        story.append(Spacer(1, 10))

        # Data Quality Summary
        story.append(Paragraph("4. Data-Quality Summary", section_style))
        dq_rows = [
            [
                "Total DQ Issues",
                "Missing Mandatory",
                "Invalid Dates",
                "Invalid Numbers",
                "Duplicate Refs",
                "Normalisations",
            ],
            [
                str(dq.total_issues),
                str(dq.missing_mandatory_count),
                str(dq.invalid_date_count),
                str(dq.invalid_numeric_count),
                str(dq.duplicate_reference_count),
                str(dq.normalisation_count),
            ],
        ]
        dq_table = Table(dq_rows, colWidths=[1.21 * inch] * 6)
        dq_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                    ("BACKGROUND", (0, 1), (-1, 1), SLATE_BG),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(dq_table)
        story.append(Spacer(1, 10))

        # Priority Flagged Records
        if summary.priority_records:
            story.append(Paragraph("5. Priority Records Requiring Attention", section_style))
            prio_rows = [["Ref ID", "Severity", "Categories", "Review Status", "Reasons"]]
            for rec in summary.priority_records[:10]:
                rev_st = session.review_state.get(rec.row_number, {}).get(
                    "review_status", rec.review_status
                )
                prio_rows.append(
                    [
                        Paragraph(escape(rec.reference_id), table_cell_style),
                        Paragraph(escape(rec.max_severity), table_cell_style),
                        Paragraph(escape(", ".join(rec.categories)), table_cell_style),
                        Paragraph(escape(rev_st), table_cell_style),
                        Paragraph(escape("; ".join(rec.reasons)), table_cell_style),
                    ]
                )
            prio_table = Table(
                prio_rows,
                colWidths=[1.05 * inch, 0.75 * inch, 1.35 * inch, 1.05 * inch, 3.1 * inch],
                repeatRows=1,
            )
            prio_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_BG]),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(prio_table)

        doc.build(story)
        buf.seek(0)
        return buf.read()
    except ExportGenerationError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ExportGenerationError("Failed to generate the PDF report.") from exc
