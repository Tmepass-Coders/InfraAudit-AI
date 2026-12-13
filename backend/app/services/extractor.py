from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Optional

import httpx

from ..config import OLLAMA_BASE_URL, OLLAMA_ENABLED, OLLAMA_TEXT_MODEL
from ..parsers.boq_parser import ParsedBOQSpan
from ..parsers.pdf_parser import ParsedPDF, ParsedTable
from .normalizer import (
    WIDTH_INLINE_RE,
    normalize_chainage,
    normalize_length_to_meters,
    normalize_structure_id,
    normalize_structure_type,
    width_label_from_evidence,
)

STRUCTURE_ID_RE = re.compile(r"\b([A-Z]{2,5}[-_/]?\d{1,4})\b")
REVISION_RE = re.compile(r"\b(?:rev(?:ision)?\.?\s*[:\-]?\s*(R\d+|[A-Z]\d+|\d+))\b", re.IGNORECASE)
SPAN_INLINE_RE = re.compile(
    r"(?:span(?:\s+arrangement)?|clear\s+span)\s*[:\-=]?\s*((?:\d+\s*[xX×]\s*)?\d+(?:\.\d+)?\s*(?:mm|cm|m|mtrs?|meters?|metres?))",
    re.IGNORECASE,
)
CHAINAGE_MENTION_RE = re.compile(
    r"(?:(?:ch\.?|km\.?|chainage)\s*[:\-]?\s*)?(\d{1,4}\s*\+\s*\d{1,3}(?:\.\d+)?|\bkm\.?\s*\d{1,4}\.\d{1,4})",
    re.IGNORECASE,
)
STRUCTURE_TYPE_RE = re.compile(
    r"\b(minor\s+bridge|major\s+bridge|rcc\s+box\s+culvert|box\s+culvert|hume\s+pipe\s+culvert|pipe\s+culvert|vehicular\s+underpass|vehicle\s+underpass|light\s+vehicular\s+underpass|light\s+vehicle\s+underpass|small\s+vehicular\s+underpass|small\s+vehicle\s+underpass|pedestrian\s+underpass|cattle/?\s*pedestrian\s+underpass|foot\s+over\s+bridge|road\s+over\s+bridge|road\s+under\s+bridge|flyover|main\s+carriageway|vup|lvup|svup|pup|rob|rub|fob|mnb|mjb|hpc)\b",
    re.IGNORECASE,
)

# Running document page header/footer noise that should not count as table section titles
_RUNNING_BANNER_RE = re.compile(
    r"^(national\s+highways\s+authority|consultancy\s+services\s+for|upgradation\s+of\s+existing|to\s+design\s+ch\.|sagbara\s*[–\-]|of\s+gujarat|draft\s+detailed\s+project\s+report|schedule[\s\-]+[a-z]\b|\d{1,3}$)",
    re.IGNORECASE,
)

NON_STRUCTURE_CONTEXT_RE = re.compile(
    r"\b(u[\-\s]?turn\s+facility|at[\-\s]?grade\s+intersection|minor\s+intersection|location(?:s)?\s+of\s+junctions|"
    r"typical\s+cross\s+section|\btcs\b|soil\s+investigation|traffic\s+survey|traffic\s+volume|vehicle\s+classification|"
    r"safety\s+barrier|crash\s+barrier|retaining\s+wall|re\s+wall|toe\s+wall|breast\s+wall|"
    r"lined\s+drain|\bdrain(?:age)?\b|pavement\s+composition|project\s+facilities|barricading|"
    r"traffic\s+signs|traffic\s+management|existing\s+lane\s+configuration|summary\s+of\s+culverts|"
    r"proposed\s+improvement\s+to\s+structures|forest\s+cover|utility\s+ducts|way[\-\s]?side\s+amenit|"
    r"(?:transverse|longitudinal|pavement|chevron)\s+markings|road\s+furniture|object\s+markers|metal\s+beam)\b",
    re.IGNORECASE,
)

_SUBHEADER_TOKENS = {
    "from", "to", "mcw", "sr", "(m)", "(km)", "nos.", "nos", "ch.", "chainage",
    "arrangement", "left", "right", "length", "width", "clear", "overall",
    "proposed", "existing", "yes/no", "skew", "angle", "vertical", "clearance",
    "remarks", "provision", "median", "slab", "deck", "roadway", "out",
    "culvert", "crossing", "balancing", "stream", "number", "no.", "no",
    "design", "prop", "span", "superstructure", "proposal", "super", "structure",
}


@dataclass
class ExtractedFactDraft:
    page_number: int
    structure_id: Optional[str]
    structure_type: Optional[str]
    chainage_raw: Optional[str]
    chainage_m: Optional[float]
    span_raw: Optional[str]
    span_m: Optional[float]
    width_raw: Optional[str]
    width_m: Optional[float]
    revision: Optional[str]
    confidence: float
    uncertain: bool
    extraction_method: str
    source_snippet: str
    bbox: Optional[dict[str, float]] = None
    width_label: Optional[str] = None
    cell_ref: Optional[str] = None
    structure_count: Optional[int] = None


def extract_boq_spans(
    rows: list[ParsedBOQSpan], revision: Optional[str]
) -> list[ExtractedFactDraft]:
    facts = []
    for row in rows:
        structure_type = normalize_structure_type(row.structure_type, strict=True)
        chainage, chainage_label = normalize_chainage(row.chainage)
        if not row.unit and not re.search(r"\b(?:mm|cm|m)\b", row.span, re.I):
            continue
        span = normalize_length_to_meters(row.span, default_unit=row.unit)
        if not structure_type or chainage is None or span is None or span <= 0:
            continue
        facts.append(ExtractedFactDraft(
            page_number=1,
            structure_id=None,
            structure_type=structure_type,
            chainage_raw=chainage_label,
            chainage_m=chainage,
            span_raw=row.span,
            span_m=span,
            width_raw=None,
            width_m=None,
            revision=revision,
            confidence=0.98,
            uncertain=False,
            extraction_method="boq_structure_inventory",
            source_snippet=row.source_snippet,
            cell_ref=row.cell_ref,
        ))
    return facts


def check_ollama_status() -> dict[str, Any]:
    if OLLAMA_ENABLED.lower() == "false":
        return {"available": False, "model": OLLAMA_TEXT_MODEL, "reason": "disabled_by_config"}
    try:
        resp = httpx.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=1.5)
        if resp.status_code != 200:
            return {"available": False, "model": OLLAMA_TEXT_MODEL, "reason": f"http_{resp.status_code}"}
        models = [m.get("name", "") for m in resp.json().get("models", [])]
        has_model = any(OLLAMA_TEXT_MODEL in m for m in models)
        return {
            "available": True,
            "model": OLLAMA_TEXT_MODEL,
            "model_pulled": has_model,
            "installed_models": models,
        }
    except Exception:
        return {"available": False, "model": OLLAMA_TEXT_MODEL, "reason": "not_running"}


def _col_role(header: str) -> Optional[str]:
    h = re.sub(r"\s+", " ", header.lower().strip())
    if re.search(r"\b(struct(?:ure)?\s*id|str\s*id|bridge\s*no|culvert\s*no|id)\b", h):
        return "structure_id"
    if "crossroad" not in h and re.search(
        r"\b(carriageway\s+width|overall\s+width|deck\s+width|slab\s+width|roadway\s+width|total\s+proposed\s+width|proposed\s+width|width|cw)\b",
        h,
    ):
        return "width"
    if re.search(r"\bspan\b", h):
        return "span"
    if re.search(r"\b(chainage|ch\.?|location|km)\b", h) and "sample location" not in h:
        return "chainage"
    if re.search(r"\b(type|structure|particular|category|name)\b", h) and not re.search(
        r"\b(junction\s+type|pavement|soil|crossing\s+type|super\s*structure|proposal)\b", h
    ):
        return "structure_type"
    if re.search(r"\brev(?:ision)?\b", h):
        return "revision"
    return None


NON_STRUCTURE_TABLE_RE = re.compile(
    r"\b(road\s+signs|nos\.?\s+of\s+trees|lighting|number\s+of\s+markings|road\s+studs|speed\s+breaker|toll\s+lanes|"
    r"median\s+opening|junction\s+type|category\s+of\s+crossroad|crossroad|tcs\s+no|construction\s+activity|"
    r"traffic\s+management|barricading|sample\s+location|vehicle\s+classification|reserved\s+forest|atcc|"
    r"existing\s+lane\s+configuration|type\s+of\s+safety|geographical\s+area|total\s+numbers|markings)\b",
    re.IGNORECASE,
)


def _merge_subheader_rows(
    raw_headers: list[str], raw_rows: list[list[str]]
) -> tuple[list[str], list[list[str]]]:
    headers = list(raw_headers)
    start_idx = 0
    for r_i in range(min(10, len(raw_rows))):
        row = raw_rows[r_i]
        joined = " ".join(c for c in row if c).strip()
        if not joined:
            start_idx = r_i + 1
            continue
        # If row contains a real chainage or NxM span data, it's data, not subheader
        if re.search(r"\d+\s*\+\s*\d+", joined) or re.search(r"\d+\s*[xX×]\s*\d+", joined):
            break
        # Reject data rows whose first non-empty cell looks like a serial number followed by multiple data cells
        non_empty = [c.strip() for c in row if c.strip()]
        if non_empty and re.fullmatch(r"\d+\.?", non_empty[0]) and len(non_empty) >= 3:
            break
        if any(re.fullmatch(r"\d+\s+nos?\.?", cell, re.I) for cell in non_empty):
            break
        words = re.findall(r"[a-z]+|\([a-z]+\)", joined.lower())
        has_sub_tok = any(w in _SUBHEADER_TOKENS for w in words)
        if not has_sub_tok:
            break
        for c_i, cell_val in enumerate(row):
            cv = cell_val.strip()
            if not cv:
                continue
            if c_i < len(headers):
                headers[c_i] = f"{headers[c_i]} {cv}".strip()
            else:
                headers.append(cv)
        start_idx = r_i + 1
    return headers, raw_rows[start_idx:]


def _extract_structure_counts(
    table: ParsedTable, headers: list[str], rows: list[list[str]], revision: Optional[str]
) -> list[ExtractedFactDraft]:
    names = [header.strip().lower() for header in headers]
    if any(re.search(r"\b(?:chainage|span|width)\b", header) for header in names):
        return []
    type_index = next((i for i, h in enumerate(names) if h in {"structure", "structure type", "name of the structure"}), None)
    count_index = next((i for i, h in enumerate(names) if h in {"total number", "total numbers", "total count"}), None)
    if count_index is None and "total" in names and {"retain", "new construction"}.issubset(names):
        count_index = names.index("total")
    if type_index is None or count_index is None:
        return []

    counts = []
    for row in rows:
        if len(row) <= max(type_index, count_index):
            continue
        structure = normalize_structure_type(row[type_index], strict=True)
        if structure is None:
            structure = normalize_structure_type(row[type_index].rstrip().removesuffix("s"), strict=True)
        count = re.fullmatch(r"\s*(\d+)\s*(?:nos?\.?)?\s*", row[count_index], re.I)
        if structure is None or count is None:
            continue
        counts.append(ExtractedFactDraft(
            page_number=table.page_number, structure_id=None, structure_type=structure,
            chainage_raw=None, chainage_m=None, span_raw=None, span_m=None,
            width_raw=None, width_m=None, revision=revision, confidence=0.98,
            uncertain=False, extraction_method="structure_count_summary",
            source_snippet=" | ".join(f"{h}: {v}" for h, v in zip(headers, row) if h and v)[:500],
            bbox=table.bbox, structure_count=int(count[1]),
        ))
    return counts


_HEADING_LINE_RE = re.compile(
    r"^(?:table\s+\d|section\s+\d|\d+\.\d+|[a-z]\.\s+|transverse\s+markings|longitudinal\s+markings|pavement\s+markings|road\s+signs)",
    re.IGNORECASE,
)


def _pick_nearest_heading(lines_above: list[str]) -> str:
    """Pick the most specific heading/title closest above the table, ignoring long body prose."""
    clean = [
        t for t in lines_above
        if t and len(t) <= 110 and not re.match(r"^(sr\.?|design|chainage|\d+\.?$)", t, re.IGNORECASE)
    ]
    for line in reversed(clean):
        if _HEADING_LINE_RE.search(line) or normalize_structure_type(line, strict=True) or NON_STRUCTURE_CONTEXT_RE.search(line):
            return line
    return " | ".join(clean[-2:])


def _resolve_table_context(
    page_lines: list[Any],
    page_height: float,
    table_bbox: Optional[dict[str, float]],
    prev_context_text: str,
) -> tuple[bool, Optional[str], str]:
    """Return (is_non_structure, inferred_structure_type, updated_context_text)."""
    if not page_lines or not table_bbox:
        heading_text = prev_context_text
    else:
        y0 = float(table_bbox.get("y0") or 0.0)
        above = [
            ln.text.strip()
            for ln in page_lines
            if ln.bbox
            and ln.bbox.get("y1", 0.0) <= y0 + 6.0
            and ln.bbox.get("y0", 0.0) >= page_height * 0.05
            and not _RUNNING_BANNER_RE.match(ln.text.strip())
        ]
        candidate = _pick_nearest_heading(above)
        if candidate and (_HEADING_LINE_RE.search(candidate) or normalize_structure_type(candidate, strict=True) or NON_STRUCTURE_CONTEXT_RE.search(candidate)):
            heading_text = candidate
        elif y0 < page_height * 0.28 and prev_context_text and not candidate:
            heading_text = prev_context_text
        else:
            heading_text = candidate or (prev_context_text if y0 < page_height * 0.22 else "")

    if NON_STRUCTURE_CONTEXT_RE.search(heading_text):
        return True, None, heading_text

    inferred_type = normalize_structure_type(heading_text, strict=True)
    return False, inferred_type, heading_text


def _extract_from_table(
    table: ParsedTable,
    default_rev: Optional[str],
    context_skip: bool = False,
    context_structure_type: Optional[str] = None,
) -> list[ExtractedFactDraft]:
    if len(table.headers) <= 2 and any(len(h) > 160 for h in table.headers):
        return []

    headers, data_rows = _merge_subheader_rows(table.headers, table.rows)
    if not data_rows:
        return []
    counts = _extract_structure_counts(table, headers, data_rows, default_rev)
    if counts:
        return counts

    hdr_joined = " ".join(headers)
    if context_skip or NON_STRUCTURE_TABLE_RE.search(hdr_joined):
        return []

    # When pdfplumber inserts mismatched blank spacer columns between headers and rows,
    # fall back to aligning compact non-empty headers with compact non-empty row cells if lengths match.
    compact_headers = [h for h in headers if h.strip()]
    use_compact_alignment = (
        len(compact_headers) >= 3
        and len(compact_headers) < len(headers)
        and any(
            sum(1 for c in r if c.strip()) == len(compact_headers)
            for r in data_rows[:5]
        )
    )
    eff_headers = compact_headers if use_compact_alignment else headers

    col_map: dict[str, int] = {}
    for idx, h in enumerate(eff_headers):
        role = _col_role(h)
        if role and role not in col_map:
            col_map[role] = idx

    # If 'chainage' only matched a generic 'location' header, require at least one valid chainage value in that column
    if "chainage" in col_map:
        ch_hdr = eff_headers[col_map["chainage"]].lower()
        if "location" in ch_hdr and "chainage" not in ch_hdr and "km" not in ch_hdr:
            has_valid_ch = any(
                (
                    normalize_chainage(
                        ([c for c in r if c.strip()] if use_compact_alignment and sum(1 for c in r if c.strip()) == len(compact_headers) else r)[col_map["chainage"]]
                    )[0]
                    is not None
                )
                if col_map["chainage"] < len([c for c in r if c.strip()] if use_compact_alignment and sum(1 for c in r if c.strip()) == len(compact_headers) else r)
                else False
                for r in data_rows
            )
            if not has_valid_ch:
                col_map.pop("chainage", None)

    if "chainage" not in col_map and "structure_type" not in col_map:
        return []
    point_columns = {"structure_id", "structure_type", "span", "width"}
    if "chainage" in col_map and not point_columns.intersection(col_map):
        chainage_header = eff_headers[col_map["chainage"]]
        # An interval of road furniture is not a structure at its starting chainage.
        if re.search(r"\bfrom\b", chainage_header, re.I) and any(
            re.fullmatch(r"\s*to\s*", header, re.I) for header in eff_headers
        ):
            return []

    span_unit = "m" if ("span" in col_map and "mm" not in eff_headers[col_map["span"]].lower()) else None
    width_header = eff_headers[col_map["width"]] if "width" in col_map else None
    width_unit_match = re.search(r"\b(mm|cm|m)\b", width_header or "", re.I)
    width_unit = width_unit_match[0].lower() if width_unit_match else "m"

    facts: list[ExtractedFactDraft] = []
    for raw_row in data_rows:
        compact_row = [c.strip() for c in raw_row if c.strip()]
        row = compact_row if (use_compact_alignment and len(compact_row) == len(compact_headers)) else raw_row

        def cell(role: str) -> Optional[str]:
            i = col_map.get(role)
            if i is None or i >= len(row):
                return None
            v = row[i].strip()
            if v and v not in {"-", "NA", "N/A", "Nil"}:
                return v
            # If pdfplumber split subcolumns (e.g. LHS/RHS) left empty spacer headers adjacent to role col
            if not use_compact_alignment and role in {"span", "chainage"}:
                for off in (-1, 1, 2):
                    ni = i + off
                    if 0 <= ni < len(row) and (ni >= len(eff_headers) or not eff_headers[ni].strip()):
                        alt = row[ni].strip()
                        if alt and alt not in {"-", "NA", "N/A", "Nil"}:
                            return alt
            return None

        s_id = normalize_structure_id(cell("structure_id"))
        row_type_raw = cell("structure_type")
        s_type = normalize_structure_type(row_type_raw, strict=True) or context_structure_type
        ch_raw = cell("chainage")
        ch_m, ch_canon = normalize_chainage(ch_raw)
        sp_raw = cell("span")
        sp_idx = col_map.get("span")
        if (
            sp_raw
            and sp_idx is not None
            and sp_idx + 2 < len(row)
            and row[sp_idx + 1].strip().lower() in {"x", "×"}
            and row[sp_idx + 2].strip()
        ):
            sp_raw = f"{sp_raw} x {row[sp_idx + 2].strip()}"
        sp_m = normalize_length_to_meters(sp_raw, default_unit=span_unit)
        wd_raw = cell("width")
        if wd_raw and wd_raw.lower() in {"yes", "no"}:
            wd_raw = None
        wd_m = normalize_length_to_meters(wd_raw, default_unit=width_unit)
        width_side = re.search(r"\b(?:lhs|rhs)\b", ch_raw or "", re.I)
        width_label = width_header if wd_m is not None else None
        if width_label and width_side and not re.search(r"\b(?:lhs|rhs|left|right)\b", width_label, re.I):
            width_label = f"{width_label} {width_side[0]}"
        rev = cell("revision") or default_rev

        if not any([s_id, s_type, ch_m is not None]):
            continue
        if not any([ch_m is not None, sp_m is not None, wd_m is not None]):
            continue
        if ch_m is None and s_id is None:
            continue
        if s_type is None and s_id is None and sp_m is None and wd_m is None:
            continue

        uncertain = (
            (ch_raw is not None and ch_m is None)
            or (sp_raw is not None and sp_m is None)
            or (wd_raw is not None and wd_m is None)
            or (s_type is None and s_id is None)
        )
        snippet = " | ".join(f"{h}: {v}" for h, v in zip(eff_headers, row) if v)

        facts.append(
            ExtractedFactDraft(
                page_number=table.page_number,
                structure_id=s_id,
                structure_type=s_type,
                chainage_raw=ch_canon or ch_raw,
                chainage_m=ch_m,
                span_raw=sp_raw,
                span_m=sp_m,
                width_raw=wd_raw,
                width_m=wd_m,
                width_label=width_label,
                revision=rev,
                confidence=0.85 if uncertain else 0.98,
                uncertain=uncertain,
                extraction_method="table_deterministic",
                source_snippet=snippet[:500],
                bbox=table.bbox,
            )
        )
    return facts


def _extract_from_text_lines(
    parsed_pdf: ParsedPDF,
    doc_revision: Optional[str],
    existing_keys: set[tuple[int, Optional[float], Optional[str]]],
) -> list[ExtractedFactDraft]:
    facts: list[ExtractedFactDraft] = []
    for page in parsed_pdf.pages:
        page_l = page.text[:500].lower()
        if any(tok in page_l for tok in ("list of figures", "list of tables", "table of contents")):
            continue
        page_rev = doc_revision
        rev_m = REVISION_RE.search(page.text)
        if rev_m:
            page_rev = rev_m.group(1).upper()

        # Group nearby lines or examine line-by-line + 3-line sliding window for prose & drawing callouts
        lines = page.lines
        if not lines and page.text.strip():
            # Fallback if OCR populated page.text without line bboxes
            from ..parsers.pdf_parser import ParsedLine
            lines = [ParsedLine(page_number=page.page_number, text=ln.strip(), bbox=None) for ln in page.text.splitlines() if ln.strip()]

        used_line_indices: set[int] = set()
        for idx, line in enumerate(lines):
            if idx in used_line_indices:
                continue
            if "..." in line.text or "…" in line.text:
                continue
            if line.bbox and page.height > 0:
                if line.bbox["y0"] > page.height * 0.90 or line.bbox["y1"] < page.height * 0.05:
                    continue

            ch_m_match = CHAINAGE_MENTION_RE.search(line.text)
            st_match = STRUCTURE_TYPE_RE.search(line.text)

            if not (ch_m_match or st_match):
                continue

            # Gather up to 4 lines until a different chainage anchor begins
            anchor_ch_m, _ = normalize_chainage(ch_m_match.group(1)) if ch_m_match else (None, None)
            window_lines = [line]
            for nxt in range(idx + 1, min(idx + 5, len(lines))):
                nxt_text = lines[nxt].text
                nxt_ch_match = CHAINAGE_MENTION_RE.search(nxt_text)
                if nxt_ch_match:
                    nxt_ch_m, _ = normalize_chainage(nxt_ch_match.group(1))
                    if anchor_ch_m is not None and nxt_ch_m is not None and abs(nxt_ch_m - anchor_ch_m) > 1.0:
                        break
                window_lines.append(lines[nxt])
            window_text = " | ".join(l.text for l in window_lines)

            single = line.text
            has_both_inline = bool(SPAN_INLINE_RE.search(single) and WIDTH_INLINE_RE.search(single))
            target_text = single if has_both_inline else window_text

            ch_match = CHAINAGE_MENTION_RE.search(target_text)
            ch_raw = ch_match.group(1) if ch_match else None
            ch_m, ch_canon = normalize_chainage(ch_raw)

            st_m = STRUCTURE_TYPE_RE.search(target_text)
            s_type = normalize_structure_type(st_m.group(1)) if st_m else None

            id_m = STRUCTURE_ID_RE.search(target_text)
            s_id = normalize_structure_id(id_m.group(1)) if id_m else None
            if s_id and s_id.startswith(("NH", "IRC", "MORTH", "REV")):
                s_id = None

            sp_m_re = SPAN_INLINE_RE.search(target_text)
            sp_raw = sp_m_re.group(1) if sp_m_re else None
            sp_m = normalize_length_to_meters(sp_raw)

            wd_m_re = WIDTH_INLINE_RE.search(target_text)
            wd_raw = wd_m_re["value"] if wd_m_re else None
            wd_m = normalize_length_to_meters(wd_raw)

            if not any([sp_m is not None, wd_m is not None, (ch_m is not None and s_type is not None and s_id is not None)]):
                continue

            dedup_key = (page.page_number, ch_m, s_type)
            if dedup_key in existing_keys:
                continue
            existing_keys.add(dedup_key)

            if target_text == window_text:
                for k in range(idx, idx + len(window_lines)):
                    used_line_indices.add(k)

            uncertain = (ch_m is None and s_id is None) or (sp_raw is None and wd_raw is None)
            facts.append(
                ExtractedFactDraft(
                    page_number=page.page_number,
                    structure_id=s_id,
                    structure_type=s_type,
                    chainage_raw=ch_canon or ch_raw,
                    chainage_m=ch_m,
                    span_raw=sp_raw,
                    span_m=sp_m,
                    width_raw=wd_raw,
                    width_m=wd_m,
                    width_label=wd_m_re["label"] if wd_m_re else None,
                    revision=page_rev,
                    confidence=0.78 if uncertain else 0.92,
                    uncertain=uncertain,
                    extraction_method="text_deterministic",
                    source_snippet=target_text[:500],
                    bbox=line.bbox,
                )
            )
    return facts


def _ollama_extract_page(page_text: str, page_number: int, doc_revision: Optional[str]) -> list[ExtractedFactDraft]:
    """Optional Ollama JSON extraction with strict anti-hallucination source verification."""
    status = check_ollama_status()
    if not (status.get("available") and status.get("model_pulled")):
        return []
    if len(page_text.strip()) < 40:
        return []

    prompt = (
        "Extract highway engineering structure facts from the text below as a JSON array. "
        "Each object must have keys: structure_id, structure_type, chainage, span, width, quote. "
        "Use null for any missing field. NEVER invent numbers or values. 'quote' must be an exact substring from the text.\n\n"
        f"TEXT:\n{page_text[:2500]}"
    )

    try:
        resp = httpx.post(
            f"{OLLAMA_BASE_URL}/api/generate",
            json={
                "model": OLLAMA_TEXT_MODEL,
                "prompt": prompt,
                "format": "json",
                "stream": False,
                "options": {"temperature": 0.0},
            },
            timeout=20.0,
        )
        if resp.status_code != 200:
            return []
        raw_out = resp.json().get("response", "[]")
        parsed = json.loads(raw_out)
        if isinstance(parsed, dict):
            parsed = parsed.get("items") or parsed.get("structures") or [parsed]
        if not isinstance(parsed, list):
            return []
    except Exception:
        return []

    verified: list[ExtractedFactDraft] = []
    lower_source = " ".join(page_text.lower().split())
    for item in parsed:
        if not isinstance(item, dict):
            continue
        quote = str(item.get("quote") or "").strip()
        if not quote or " ".join(quote.lower().split()) not in lower_source:
            continue
        ch_raw = item.get("chainage")
        ch_m, ch_canon = normalize_chainage(str(ch_raw)) if ch_raw else (None, None)
        sp_raw = str(item.get("span")) if item.get("span") else None
        sp_m = normalize_length_to_meters(sp_raw)
        wd_raw = str(item.get("width")) if item.get("width") else None
        wd_m = normalize_length_to_meters(wd_raw)
        s_type = normalize_structure_type(str(item.get("structure_type"))) if item.get("structure_type") else None
        s_id = normalize_structure_id(str(item.get("structure_id"))) if item.get("structure_id") else None
        if not any([s_type, ch_m is not None, sp_m is not None, wd_m is not None]):
            continue
        verified.append(
            ExtractedFactDraft(
                page_number=page_number,
                structure_id=s_id,
                structure_type=s_type,
                chainage_raw=ch_canon or (str(ch_raw) if ch_raw else None),
                chainage_m=ch_m,
                span_raw=sp_raw,
                span_m=sp_m,
                width_raw=wd_raw,
                width_m=wd_m,
                width_label=width_label_from_evidence(quote, wd_raw) or None,
                revision=doc_revision,
                confidence=0.82,
                uncertain=True,
                extraction_method=f"ollama:{OLLAMA_TEXT_MODEL}",
                source_snippet=quote[:500],
                bbox=None,
            )
        )
    return verified


def extract_facts_from_pdf(parsed_pdf: ParsedPDF, doc_revision: Optional[str] = None) -> list[ExtractedFactDraft]:
    """Run deterministic table + line extraction first; fall back to Ollama only on unparsed pages."""
    facts: list[ExtractedFactDraft] = []
    existing_keys: set[tuple[int, Optional[float], Optional[str]]] = set()
    active_context = ""

    for page in parsed_pdf.pages:
        last_y1 = 0.0
        for table in page.tables:
            skip_tbl, ctx_type, active_context = _resolve_table_context(
                page.lines, page.height, table.bbox, active_context
            )
            if table.bbox:
                last_y1 = max(last_y1, float(table.bbox.get("y1") or 0.0))
            table_facts = _extract_from_table(
                table,
                doc_revision,
                context_skip=skip_tbl,
                context_structure_type=ctx_type,
            )
            for tf in table_facts:
                if tf.structure_count is None:
                    existing_keys.add((tf.page_number, tf.chainage_m, tf.structure_type))
            facts.extend(table_facts)

        # Carry over any new section heading that starts after the last table on this page (e.g. '2.9.8 Flyovers')
        trailing = [
            ln.text.strip()
            for ln in page.lines
            if ln.bbox
            and ln.bbox.get("y0", 0.0) >= last_y1
            and ln.bbox.get("y1", 0.0) <= page.height * 0.92
            and not _RUNNING_BANNER_RE.match(ln.text.strip())
        ]
        trailing_head = _pick_nearest_heading(trailing)
        if trailing_head and (_HEADING_LINE_RE.search(trailing_head) or normalize_structure_type(trailing_head, strict=True) or NON_STRUCTURE_CONTEXT_RE.search(trailing_head)):
            active_context = trailing_head

    text_facts = _extract_from_text_lines(parsed_pdf, doc_revision, existing_keys)
    facts.extend(text_facts)

    pages_with_facts = {f.page_number for f in facts}
    if OLLAMA_ENABLED.lower() != "false":
        for page in parsed_pdf.pages:
            if page.page_number not in pages_with_facts and not page.is_scanned_candidate:
                facts.extend(_ollama_extract_page(page.text, page.page_number, doc_revision))

    return facts
