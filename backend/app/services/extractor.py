from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Optional

import httpx

from ..config import OLLAMA_BASE_URL, OLLAMA_ENABLED, OLLAMA_TEXT_MODEL
from ..parsers.pdf_parser import ParsedPDF, ParsedTable
from .normalizer import (
    normalize_chainage,
    normalize_length_to_meters,
    normalize_structure_id,
    normalize_structure_type,
)

STRUCTURE_ID_RE = re.compile(r"\b([A-Z]{2,5}[-_/]?\d{1,4})\b")
REVISION_RE = re.compile(r"\b(?:rev(?:ision)?\.?\s*[:\-]?\s*(R\d+|[A-Z]\d+|\d+))\b", re.IGNORECASE)
SPAN_INLINE_RE = re.compile(
    r"(?:span(?:\s+arrangement)?|clear\s+span)\s*[:\-=]?\s*((?:\d+\s*[xX×]\s*)?\d+(?:\.\d+)?\s*(?:mm|cm|m|mtrs?|meters?|metres?))",
    re.IGNORECASE,
)
WIDTH_INLINE_RE = re.compile(
    r"(?:carriageway\s+width|overall\s+width|deck\s+width|roadway\s+width|width)\s*[:\-=]?\s*(\d+(?:\.\d+)?\s*(?:mm|cm|m|mtrs?|meters?|metres?))",
    re.IGNORECASE,
)
CHAINAGE_MENTION_RE = re.compile(
    r"(?:(?:ch\.?|km\.?|chainage)\s*[:\-]?\s*)?(\d{1,4}\s*\+\s*\d{1,3}(?:\.\d+)?|\bkm\.?\s*\d{1,4}\.\d{1,4})",
    re.IGNORECASE,
)
STRUCTURE_TYPE_RE = re.compile(
    r"\b(minor\s+bridge|major\s+bridge|rcc\s+box\s+culvert|box\s+culvert|hume\s+pipe\s+culvert|pipe\s+culvert|vehicular\s+underpass|light\s+vehicular\s+underpass|pedestrian\s+underpass|road\s+over\s+bridge|road\s+under\s+bridge|flyover|main\s+carriageway|vup|lvup|pup|rob|rub|mnb|mjb|hpc)\b",
    re.IGNORECASE,
)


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
    if re.search(r"\b(width|cw|carriageway)\b", h):
        return "width"
    if re.search(r"\bspan\b", h):
        return "span"
    if re.search(r"\b(chainage|location|km)\b", h):
        return "chainage"
    if re.search(r"\b(type|structure|particular|category|name)\b", h):
        return "structure_type"
    if re.search(r"\brev(?:ision)?\b", h):
        return "revision"
    return None


NON_STRUCTURE_TABLE_RE = re.compile(
    r"\b(road\s+signs|nos\.?\s+of\s+trees|lighting|number\s+of\s+markings|road\s+studs|speed\s+breaker|toll\s+lanes)\b",
    re.IGNORECASE,
)


def _extract_from_table(table: ParsedTable, default_rev: Optional[str]) -> list[ExtractedFactDraft]:
    if len(table.headers) <= 2 and any(len(h) > 160 for h in table.headers):
        return []
    hdr_joined = " ".join(table.headers)
    if NON_STRUCTURE_TABLE_RE.search(hdr_joined):
        return []

    col_map: dict[str, int] = {}
    for idx, h in enumerate(table.headers):
        role = _col_role(h)
        if role and role not in col_map:
            col_map[role] = idx

    # If 'chainage' only matched a generic 'location' header, require at least one valid chainage value in that column
    if "chainage" in col_map:
        ch_hdr = table.headers[col_map["chainage"]].lower()
        if "location" in ch_hdr and "chainage" not in ch_hdr and "km" not in ch_hdr:
            has_valid_ch = any(
                col_map["chainage"] < len(r) and normalize_chainage(r[col_map["chainage"]])[0] is not None
                for r in table.rows
            )
            if not has_valid_ch:
                col_map.pop("chainage", None)

    if "chainage" not in col_map and "structure_type" not in col_map:
        return []

    facts: list[ExtractedFactDraft] = []
    for row in table.rows:
        def cell(role: str) -> Optional[str]:
            i = col_map.get(role)
            if i is None or i >= len(row):
                return None
            v = row[i].strip()
            return v if v and v not in {"-", "NA", "N/A"} else None

        s_id = normalize_structure_id(cell("structure_id"))
        s_type = normalize_structure_type(cell("structure_type"), strict=True)
        ch_raw = cell("chainage")
        ch_m, ch_canon = normalize_chainage(ch_raw)
        sp_raw = cell("span")
        sp_m = normalize_length_to_meters(sp_raw)
        wd_raw = cell("width")
        wd_m = normalize_length_to_meters(wd_raw)
        rev = cell("revision") or default_rev

        if not any([s_id, s_type, ch_m is not None]):
            continue
        if not any([ch_m is not None, sp_m is not None, wd_m is not None]):
            continue

        uncertain = (ch_raw is not None and ch_m is None) or (sp_raw is not None and sp_m is None) or (wd_raw is not None and wd_m is None) or (s_type is None and s_id is None)
        snippet = " | ".join(f"{h}: {v}" for h, v in zip(table.headers, row) if v)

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
            wd_raw = wd_m_re.group(1) if wd_m_re else None
            wd_m = normalize_length_to_meters(wd_raw)

            if not any([sp_m is not None, wd_m is not None, (ch_m is not None and s_type is not None)]):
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

    for page in parsed_pdf.pages:
        for table in page.tables:
            table_facts = _extract_from_table(table, doc_revision)
            for tf in table_facts:
                existing_keys.add((tf.page_number, tf.chainage_m, tf.structure_type))
            facts.extend(table_facts)

    text_facts = _extract_from_text_lines(parsed_pdf, doc_revision, existing_keys)
    facts.extend(text_facts)

    pages_with_facts = {f.page_number for f in facts}
    if OLLAMA_ENABLED.lower() != "false":
        for page in parsed_pdf.pages:
            if page.page_number not in pages_with_facts and not page.is_scanned_candidate:
                facts.extend(_ollama_extract_page(page.text, page.page_number, doc_revision))

    return facts
