from __future__ import annotations

from pathlib import Path
import re
from typing import Optional

from .pdf_parser import ParsedPDF, parse_pdf
from .ocr_helper import ocr_pdf_page

REVISION_RE = re.compile(r"\b(?:rev(?:ision)?\.?\s*[:\-]?\s*(R\d+|[A-Z]\d+|\d+))\b", re.IGNORECASE)


def parse_drawing_pdf(path: Path) -> tuple[ParsedPDF, Optional[str]]:
    """Parse engineering/GAD drawing PDF, running OCR fallback on pages lacking digital text."""
    parsed = parse_pdf(path)
    detected_revision: Optional[str] = None

    for page in parsed.pages:
        if page.is_scanned_candidate:
            ocr_text = ocr_pdf_page(path, page.page_number)
            if ocr_text and ocr_text.strip():
                page.text = ocr_text
                page.is_scanned_candidate = False
                parsed.parse_method += "+ocr"

        m = REVISION_RE.search(page.text)
        if m and not detected_revision:
            detected_revision = m.group(1).upper()

    return parsed, detected_revision
