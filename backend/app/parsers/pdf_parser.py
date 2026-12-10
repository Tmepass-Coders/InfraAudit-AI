from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import pymupdf as fitz
import pdfplumber


@dataclass
class ParsedTable:
    page_number: int
    table_index: int
    headers: list[str]
    rows: list[list[str]]
    bbox: Optional[dict[str, float]] = None


@dataclass
class ParsedLine:
    page_number: int
    text: str
    bbox: Optional[dict[str, float]] = None


@dataclass
class ParsedPDFPage:
    page_number: int
    width: float
    height: float
    text: str
    lines: list[ParsedLine] = field(default_factory=list)
    tables: list[ParsedTable] = field(default_factory=list)
    is_scanned_candidate: bool = False


@dataclass
class ParsedPDF:
    filename: str
    page_count: int
    pages: list[ParsedPDFPage]
    parse_method: str


def _clean_cell(cell: Any) -> str:
    if cell is None:
        return ""
    return " ".join(str(cell).split())


def parse_pdf(path: Path) -> ParsedPDF:
    """Extract digital text + line bounding boxes via PyMuPDF and tables via pdfplumber."""
    pages: list[ParsedPDFPage] = []
    fitz_doc = fitz.open(path)
    plumber_doc = pdfplumber.open(path)
    used_ocr_candidates = 0

    try:
        for idx in range(len(fitz_doc)):
            page_num = idx + 1
            fpage = fitz_doc[idx]
            rect = fpage.rect
            raw_text = fpage.get_text("text") or ""

            lines: list[ParsedLine] = []
            text_dict = fpage.get_text("dict")
            for block in text_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    spans = line.get("spans", [])
                    line_text = "".join(s.get("text", "") for s in spans).strip()
                    if not line_text:
                        continue
                    x0, y0, x1, y1 = line.get("bbox", (0.0, 0.0, 0.0, 0.0))
                    lines.append(
                        ParsedLine(
                            page_number=page_num,
                            text=line_text,
                            bbox={
                                "x0": round(float(x0), 2),
                                "y0": round(float(y0), 2),
                                "x1": round(float(x1), 2),
                                "y1": round(float(y1), 2),
                            },
                        )
                    )

            tables: list[ParsedTable] = []
            if idx < len(plumber_doc.pages):
                ppage = plumber_doc.pages[idx]
                found_tables = ppage.find_tables()
                for t_idx, tbl in enumerate(found_tables):
                    extracted = tbl.extract() or []
                    cleaned = [[_clean_cell(c) for c in row] for row in extracted if any(_clean_cell(c) for c in row)]
                    if len(cleaned) >= 2:
                        headers = cleaned[0]
                        rows = cleaned[1:]
                        tb = tbl.bbox
                        tables.append(
                            ParsedTable(
                                page_number=page_num,
                                table_index=t_idx + 1,
                                headers=headers,
                                rows=rows,
                                bbox={
                                    "x0": round(float(tb[0]), 2),
                                    "y0": round(float(tb[1]), 2),
                                    "x1": round(float(tb[2]), 2),
                                    "y1": round(float(tb[3]), 2),
                                },
                            )
                        )

            is_scanned = len(raw_text.strip()) < 25 and len(tables) == 0
            if is_scanned:
                used_ocr_candidates += 1

            pages.append(
                ParsedPDFPage(
                    page_number=page_num,
                    width=float(rect.width),
                    height=float(rect.height),
                    text=raw_text,
                    lines=lines,
                    tables=tables,
                    is_scanned_candidate=is_scanned,
                )
            )
    finally:
        fitz_doc.close()
        plumber_doc.close()

    method = "pymupdf+pdfplumber"
    if used_ocr_candidates > 0:
        method += f" (ocr_candidates={used_ocr_candidates})"

    return ParsedPDF(
        filename=path.name,
        page_count=len(pages),
        pages=pages,
        parse_method=method,
    )
