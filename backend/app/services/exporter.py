from __future__ import annotations

from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def export_audit_pdf(
    output_path: Path,
    project: dict[str, Any],
    documents: list[dict[str, Any]],
    findings: list[dict[str, Any]],
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=42,
        bottomMargin=36,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "AuditTitle",
        parent=styles["Heading1"],
        fontSize=16,
        textColor=colors.HexColor("#0F2942"),
        spaceAfter=6,
    )
    subtitle_style = ParagraphStyle(
        "AuditSub",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#475569"),
        spaceAfter=12,
    )
    body_style = ParagraphStyle(
        "AuditBody",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
    )

    story: list[Any] = [
        Paragraph(f"InfraAudit-AI — DPR Validation Audit Report", title_style),
        Paragraph(
            f"Project: <b>{escape(project['name'])}</b> ({escape(project['highway_code'])}) | "
            f"Disclaimer: Machine-assisted engineering review findings; final approval rests with NHAI reviewing officers.",
            subtitle_style,
        ),
    ]

    # Summary table
    sev_counts = {"Critical": 0, "Major": 0, "Minor": 0, "Advisory": 0}
    for f in findings:
        sev_counts[f["severity"]] = sev_counts.get(f["severity"], 0) + 1

    summary_data = [
        ["Documents Uploaded", "Total Findings", "Critical", "Major", "Minor", "Advisory"],
        [
            str(len(documents)),
            str(len(findings)),
            str(sev_counts["Critical"]),
            str(sev_counts["Major"]),
            str(sev_counts["Minor"]),
            str(sev_counts["Advisory"]),
        ],
    ]
    summary_tbl = Table(summary_data, colWidths=[105, 85, 70, 70, 70, 70])
    summary_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F2942")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#F8FAFC")]),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.extend([summary_tbl, Spacer(1, 14)])

    story.append(Paragraph("Detailed Findings & Evidence", styles["Heading2"]))
    if not findings:
        story.append(Paragraph("No discrepancies or advisories recorded.", body_style))
    else:
        for idx, f in enumerate(findings, start=1):
            ev_lines = []
            for ev in f.get("evidence", []):
                loc = escape(ev.get("document_name") or "")
                if ev.get("cell_ref"):
                    loc += f" [{escape(ev['cell_ref'])}]"
                elif ev.get("page_number"):
                    loc += f" (p.{ev['page_number']})"
                ev_lines.append(f"• {loc}: {escape(ev.get('snippet') or '')}")
            ev_html = "<br/>".join(ev_lines) or "No evidence attached."

            story.append(
                Paragraph(
                    f"<b>{idx}. [{f['severity']}] {escape(f['title'])}</b> "
                    f"<i>(Rule: {f['rule_id']} | Status: {f['review_status']})</i>",
                    body_style,
                )
            )
            story.append(Paragraph(escape(f["summary"]), body_style))
            story.append(Paragraph(f"<b>Suggested action:</b> {escape(f['suggested_action'])}", body_style))
            story.append(Paragraph(f"<b>Evidence:</b><br/>{ev_html}", body_style))
            if f.get("reviewed_by") or f.get("officer_note"):
                by_str = f" ({escape(f['reviewed_by'])})" if f.get("reviewed_by") else ""
                note_str = escape(f.get("officer_note") or "Status recorded.")
                story.append(Paragraph(f"<b>Officer review{by_str}:</b> {note_str}", body_style))
            story.append(Spacer(1, 8))

    doc.build(story)
    return output_path
