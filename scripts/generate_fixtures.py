"""Generate synthetic NHAI-style DPR fixtures for testing (no restricted data)."""
from __future__ import annotations

from pathlib import Path
import openpyxl
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.pdfgen import canvas

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic"


def build_dpr_pdf(out_path: Path) -> None:
    doc = SimpleDocTemplate(str(out_path), pagesize=A4)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("DETAILED PROJECT REPORT — NH-48 WIDENING (SYNTHETIC)", styles["Title"]),
        Paragraph("Document Revision: R1", styles["Normal"]),
        Spacer(1, 14),
        Paragraph("Chapter 4: Cross-Drainage & Bridge Structures", styles["Heading2"]),
        Paragraph(
            "4.1 Minor Bridge MNB-01 at Chainage 12+450: Proposed single-span PSC girder bridge with "
            "clear span: 20 m and carriageway width: 7.5 m over seasonal nallah.",
            styles["Normal"],
        ),
        PageBreak(),
        Paragraph("4.2 Box Culvert BC-01 at Chainage 14+200", styles["Heading2"]),
        Paragraph(
            "Proposed RCC Box Culvert BC-01 at Chainage 14+200 with span: 2 x 4.0 m and carriageway width: 12.0 m.",
            styles["Normal"],
        ),
        Spacer(1, 12),
        Paragraph("4.3 Vehicular Underpass VUP-01 at Chainage 18+000", styles["Heading2"]),
        Paragraph(
            "Proposed VUP-01 at Chainage 18+000 with span: 1 x 20 m and carriageway width: 12.0 m.",
            styles["Normal"],
        ),
    ]
    doc.build(story)


def build_schedule_pdf(out_path: Path) -> None:
    doc = SimpleDocTemplate(str(out_path), pagesize=A4)
    styles = getSampleStyleSheet()
    data = [
        ["Structure ID", "Structure Type", "Chainage", "Span", "Carriageway Width", "Rev"],
        ["MNB-01", "Minor Bridge", "12+450", "20 m", "7.0 m", "R1"],
        ["BC-01", "Box Culvert", "14+200", "2 x 4.0 m", "12.0 m", "R1"],
        ["BC-01", "Box Culvert", "14+200", "2 x 4.0 m", "12.0 m", "R1"],
    ]
    tbl = Table(data, colWidths=[75, 100, 75, 75, 105, 45])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F2942")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.75, colors.black),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story = [
        Paragraph("TECHNICAL SCHEDULE — SCHEDULE B (SYNTHETIC)", styles["Title"]),
        Paragraph("Document Revision: R1", styles["Normal"]),
        Spacer(1, 14),
        tbl,
    ]
    doc.build(story)


def build_gad_pdf(out_path: Path) -> None:
    c = canvas.Canvas(str(out_path), pagesize=landscape(A4))
    w, h = landscape(A4)
    c.setLineWidth(1.5)
    c.rect(25, 25, w - 50, h - 50)

    c.setFont("Helvetica-Bold", 14)
    c.drawString(45, h - 55, "GENERAL ARRANGEMENT DRAWING (GAD) — SYNTHETIC")
    c.setFont("Helvetica", 11)
    c.drawString(45, h - 85, "Structure ID: MNB-01 | Minor Bridge | Chainage: Km 12.450")
    c.drawString(45, h - 105, "Clear Span: 20000 mm")
    c.drawString(45, h - 125, "Carriageway Width: 7500 mm")

    # Simple schematic bridge box
    c.setLineWidth(1.0)
    c.rect(120, 180, 420, 120)
    c.line(120, 240, 540, 240)
    c.drawString(260, 310, "SPAN = 20000 mm")
    c.drawString(555, 235, "WIDTH = 7500 mm")

    # Title block
    c.rect(w - 280, 25, 255, 95)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(w - 270, 98, "NHAI SYNTHETIC GAD TITLE BLOCK")
    c.setFont("Helvetica", 9)
    c.drawString(w - 270, 80, "Drawing No: NH48-GAD-MNB01")
    c.drawString(w - 270, 62, "Rev: R2")
    c.drawString(w - 270, 44, "Scale: 1:100 | Units: mm")

    c.showPage()
    c.save()


def build_boq_xlsx(out_path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "BOQ_Structures"
    ws.append(["Item Code", "Description", "Unit", "Quantity", "Rate (INR)", "Amount (INR)"])
    ws.append(["3.01", "Earthwork in excavation for bridge foundation", "cum", 1000, 450, 450000])
    # Intentional line-item arithmetic mismatch: 250 * 8500 = 2,125,000 != 2,200,000
    ws.append(["5.02", "RCC M35 superstructure for MNB-01", "cum", 250, 8500, 2200000])
    # Intentional total mismatch: stated 2,650,000 vs computed line sum 2,575,000
    ws.append(["", "Total Structures BOQ", "", None, None, 2650000])
    wb.save(out_path)


def generate_all() -> None:
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    build_dpr_pdf(FIXTURE_DIR / "synthetic_dpr_report.pdf")
    build_schedule_pdf(FIXTURE_DIR / "synthetic_technical_schedule.pdf")
    build_gad_pdf(FIXTURE_DIR / "synthetic_gad_drawing.pdf")
    build_boq_xlsx(FIXTURE_DIR / "synthetic_boq.xlsx")
    print(f"Generated synthetic fixtures in {FIXTURE_DIR}")


if __name__ == "__main__":
    generate_all()
