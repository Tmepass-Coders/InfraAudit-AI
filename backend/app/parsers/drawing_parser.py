from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Optional

from .pdf_parser import ParsedPDF, parse_pdf
from .ocr_helper import ocr_pdf_page

REVISION_RE = re.compile(r"\b(?:rev(?:ision)?\.?\s*[:\-=]?\s*(R\d+|[A-Z]\d+|\d+))\b", re.IGNORECASE)
DRAWING_NO_RE = re.compile(r"\b(?:drawing\s*(?:no\.?|number)|dwg\.?\s*no\.?)\s*[:\-=]?\s*([A-Z0-9\-_/]+)", re.IGNORECASE)
SCALE_RE = re.compile(r"\bscale\s*[:\-=]?\s*(1\s*:\s*\d+|NTS)\b", re.IGNORECASE)
UNITS_RE = re.compile(r"\bunits?\s*[:\-=]?\s*(mm|cm|m|meters?|metres?)\b", re.IGNORECASE)


@dataclass
class DrawingTitleBlock:
    drawing_no: Optional[str] = None
    revision: Optional[str] = None
    scale: Optional[str] = None
    units: Optional[str] = None


def extract_title_block(text: str) -> DrawingTitleBlock:
    rev_m = REVISION_RE.search(text)
    dwg_m = DRAWING_NO_RE.search(text)
    scale_m = SCALE_RE.search(text)
    units_m = UNITS_RE.search(text)
    return DrawingTitleBlock(
        drawing_no=dwg_m.group(1) if dwg_m else None,
        revision=rev_m.group(1).upper() if rev_m else None,
        scale=scale_m.group(1).replace(" ", "") if scale_m else None,
        units=units_m.group(1).lower() if units_m else None,
    )


def parse_drawing_pdf(path: Path) -> tuple[ParsedPDF, Optional[str]]:
    """Parse engineering/GAD drawing PDF, running OCR fallback on pages lacking digital text."""
    parsed = parse_pdf(path)
    detected_revision: Optional[str] = None
    title_blocks: list[str] = []

    for page in parsed.pages:
        if page.is_scanned_candidate:
            ocr_text = ocr_pdf_page(path, page.page_number)
            if ocr_text and ocr_text.strip():
                page.text = ocr_text
                page.is_scanned_candidate = False
                parsed.parse_method += "+ocr"

        tb = extract_title_block(page.text)
        if tb.revision and not detected_revision:
            detected_revision = tb.revision
        if tb.drawing_no:
            title_blocks.append(tb.drawing_no)

    if title_blocks:
        parsed.parse_method += f" (dwg={','.join(dict.fromkeys(title_blocks))})"

    return parsed, detected_revision
