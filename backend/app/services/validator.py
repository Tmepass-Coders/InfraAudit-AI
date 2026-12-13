from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from typing import Any, Optional

from ..config import (
    BOQ_AMOUNT_TOLERANCE_INR,
    CHAINAGE_TOLERANCE_M,
    RULES_PATH,
    SPAN_TOLERANCE_M,
    WIDTH_TOLERANCE_M,
)
from .normalizer import display_structure_type, format_chainage, width_label_from_evidence, width_scope


@dataclass
class FindingDraft:
    rule_id: str
    category: str
    severity: str
    title: str
    summary: str
    structure_key: Optional[str]
    chainage_display: Optional[str]
    suggested_action: str
    clause_ref: Optional[str]
    evidence: list[dict[str, Any]]


DEFAULT_RULES_MANIFEST: dict[str, Any] = {
    "version": "1.1.0",
    "description": "Default deterministic validation rules for InfraAudit-AI.",
    "rules": [
        {"rule_id": "CORE-001", "tier": "Core", "name": "Cross-Document Width Consistency", "enabled": True, "tolerance_m": 0.05, "severity_default": "Major", "severity_critical_threshold_m": 0.5},
        {"rule_id": "CORE-002", "tier": "Core", "name": "Cross-Document Span Consistency", "enabled": True, "tolerance_m": 0.05, "severity_default": "Major", "severity_critical_threshold_m": 1.0},
        {"rule_id": "CORE-003", "tier": "Core", "name": "Missing Structure Across Core Documents", "enabled": True, "severity_default": "Major"},
        {"rule_id": "CORE-004", "tier": "Core", "name": "Duplicate Structure Entry Within Document", "enabled": True, "severity_default": "Minor"},
        {"rule_id": "CORE-005", "tier": "Core", "name": "Uncertain or Incomplete Extracted Parameters", "enabled": True, "severity_default": "Advisory"},
        {"rule_id": "CORE-006", "tier": "Core", "name": "Cross-Document Chainage Consistency", "enabled": True, "tolerance_m": 5.0, "severity_default": "Major", "severity_critical_threshold_m": 50.0},
        {"rule_id": "CORE-007", "tier": "Core", "name": "Cross-Document Structure Type Consistency", "enabled": True, "severity_default": "Major"},
        {"rule_id": "CORE-008", "tier": "Core", "name": "Reported Structure Count Reconciliation", "enabled": True, "severity_default": "Advisory"},
        {"rule_id": "NEXT-001", "tier": "Next", "name": "BOQ Line Item Arithmetic (Quantity x Rate = Amount)", "enabled": True, "tolerance_inr": 1.0, "severity_default": "Major"},
        {"rule_id": "NEXT-002", "tier": "Next", "name": "BOQ Section/Grand Total Arithmetic", "enabled": True, "tolerance_inr": 1.0, "severity_default": "Critical"},
        {"rule_id": "NEXT-003", "tier": "Next", "name": "Document Revision Mismatch", "enabled": True, "severity_default": "Minor"},
        {"rule_id": "ADV-IRC-001", "tier": "Advanced", "name": "IRC/MoRTH Geometric Standard Check", "enabled": False, "clause_verified": False, "source": "Pending verification against official NHAI/IRC edition", "applicability": "Disabled until source, edition, clause, and applicability are verified by domain engineer."},
    ],
}


def load_rules_manifest() -> dict[str, Any]:
    if not RULES_PATH.exists():
        return DEFAULT_RULES_MANIFEST
    return json.loads(RULES_PATH.read_text(encoding="utf-8"))


def load_rules() -> dict[str, dict[str, Any]]:
    data = load_rules_manifest()
    return {r["rule_id"]: r for r in data.get("rules", [])}


def _fact_evidence(fact: dict[str, Any], raw_val: Optional[str], norm_val: Optional[str]) -> dict[str, Any]:
    return {
        "document_id": fact["document_id"],
        "document_name": fact["document_name"],
        "doc_type": fact["doc_type"],
        "page_number": fact["page_number"],
        "revision": fact.get("revision"),
        "raw_value": raw_val,
        "normalized_value": norm_val,
        "snippet": fact["source_snippet"],
        "bbox": fact.get("bbox"),
        **({"cell_ref": fact["cell_ref"]} if fact.get("cell_ref") else {}),
    }


def _check_widths(facts: list[dict[str, Any]], key: str, structure: str, chainage: str | None, rule: dict) -> list[FindingDraft]:
    by_scope = defaultdict(list)
    for fact in facts:
        if fact.get("width_m") is None:
            continue
        raw_width = fact.get("width_raw")
        label = fact.get("width_label") or width_label_from_evidence(fact["source_snippet"], raw_width)
        scope = width_scope(label, raw_width)
        if scope:
            by_scope[scope].append(fact)

    findings = []
    tolerance = rule.get("tolerance_m", WIDTH_TOLERANCE_M)
    critical = rule.get("severity_critical_threshold_m", 0.5)
    for (kind, side, phase, combined), comparable in by_scope.items():
        differences = (
            abs(a["width_m"] - b["width_m"])
            for a, b in combinations(comparable, 2)
            if a["document_id"] != b["document_id"]
        )
        difference = round(max(differences, default=0.0), 3)
        if difference <= tolerance:
            continue
        label = " ".join(part for part in (phase, side, "combined" if combined else "", kind) if part)
        details = "; ".join(
            f"{fact['document_name']} p.{fact['page_number']} reports {fact['width_m']} m ({fact.get('width_raw')})"
            for fact in comparable
        )
        findings.append(FindingDraft(
            rule_id="CORE-001",
            category="Cross-Document Consistency",
            severity="Critical" if difference > critical else "Major",
            title=f"Possible {label} width discrepancy — {structure} ({key})",
            summary=f"{details}. Maximum cross-document difference: {difference} m.",
            structure_key=key,
            chainage_display=chainage,
            suggested_action=f"Verify the approved {label} width and reconcile the cited documents.",
            clause_ref=None,
            evidence=[
                _fact_evidence(fact, fact.get("width_raw"), f"{fact['width_m']} m")
                for fact in comparable
            ],
        ))
    return findings


def _check_boq_spans(
    pdf_facts: list[dict[str, Any]], boq_spans: list[dict[str, Any]], rule: dict
) -> list[FindingDraft]:
    """Compare explicit proposed totals at the same structure type and chainage."""
    schedule_spans = defaultdict(list)
    for fact in pdf_facts:
        if (
            fact["doc_type"] == "technical_schedule"
            and fact.get("structure_type")
            and fact.get("chainage_m") is not None
            and fact.get("span_m") is not None
            and re.search(r"\b(?:proposed|prop\.?)\s+(?:clear\s+)?span\b", fact["source_snippet"], re.I)
        ):
            schedule_spans[(fact["structure_type"], fact["chainage_m"])].append(fact)

    # A repeated inventory row or multiple distinct schedule values need manual matching.
    by_location = defaultdict(list)
    for fact in boq_spans:
        by_location[(fact["structure_type"], fact["chainage_m"])].append(fact)

    findings = []
    tolerance = rule.get("tolerance_m", SPAN_TOLERANCE_M)
    critical = rule.get("severity_critical_threshold_m", 1.0)
    for location, rows in by_location.items():
        schedules = schedule_spans[location]
        if (
            len(rows) != 1
            or not schedules
            or len({fact["span_m"] for fact in schedules}) != 1
        ):
            continue
        sheet_row, schedule = rows[0], schedules[0]
        difference = round(abs(schedule["span_m"] - sheet_row["span_m"]), 3)
        if difference <= tolerance:
            continue
        structure_type, chainage_m = location
        chainage = format_chainage(chainage_m)
        findings.append(FindingDraft(
            rule_id="CORE-002",
            category="Cross-Document Consistency",
            severity="Critical" if difference > critical else "Major",
            title=f"Proposed span discrepancy between schedule and BOQ — {display_structure_type(structure_type)} ({chainage})",
            summary=(
                f"{schedule['document_name']} p.{schedule['page_number']} lists {schedule['span_m']} m. "
                f"{sheet_row['document_name']} [{sheet_row['cell_ref']}] lists {sheet_row['span_m']} m. "
                f"Difference: {difference} m."
            ),
            structure_key=f"{structure_type}@{chainage}",
            chainage_display=chainage,
            suggested_action="Verify that both sources refer to the same proposed structure and reconcile the span arrangement.",
            clause_ref=None,
            evidence=[
                _fact_evidence(fact, fact.get("span_raw"), f"{fact['span_m']} m")
                for fact in (schedule, sheet_row)
            ],
        ))
    return findings


def _check_summary_counts(count_facts: list[dict[str, Any]]) -> list[FindingDraft]:
    counts = defaultdict(lambda: defaultdict(list))
    for fact in count_facts:
        counts[fact["structure_type"]][fact["doc_type"]].append(fact)

    findings = []
    for structure_type, sources in counts.items():
        report = sources["dpr_report"]
        schedule = sources["technical_schedule"]
        if len({f["structure_count"] for f in report}) != 1 or len({f["structure_count"] for f in schedule}) != 1:
            continue
        report_row, schedule_row = report[0], schedule[0]
        if report_row["structure_count"] == schedule_row["structure_count"]:
            continue
        name = display_structure_type(structure_type)
        findings.append(FindingDraft(
            rule_id="CORE-008",
            category="Completeness & Consistency",
            severity="Advisory",
            title=f"Reported {name} counts differ",
            summary=(
                f"{report_row['document_name']} p.{report_row['page_number']} lists {report_row['structure_count']}. "
                f"{schedule_row['document_name']} p.{schedule_row['page_number']} lists {schedule_row['structure_count']}."
            ),
            structure_key=f"{structure_type}:summary_count",
            chainage_display=None,
            suggested_action="Reconcile the summary tables after checking segment coverage and how each document counts retained structures.",
            clause_ref=None,
            evidence=[
                _fact_evidence(fact, str(fact["structure_count"]), str(fact["structure_count"]))
                for fact in (report_row, schedule_row)
            ],
        ))
    return findings


def _group_facts(facts: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group facts representing the same physical structure across documents."""
    groups: list[dict[str, Any]] = []

    for fact in facts:
        sid = fact.get("structure_id")
        stype = fact.get("structure_type")
        ch_m = fact.get("chainage_m")
        matched_group = None

        for g in groups:
            if sid and g["structure_id"] and sid == g["structure_id"]:
                matched_group = g
                break
            if (
                ch_m is not None
                and g["chainage_m"] is not None
                and abs(ch_m - g["chainage_m"]) <= CHAINAGE_TOLERANCE_M
            ):
                if not stype or not g["structure_type"] or stype == g["structure_type"]:
                    matched_group = g
                    break

        if matched_group is None:
            page_label = f"p{fact['page_number']}"
            key = sid or f"{stype or 'structure'}@{format_chainage(ch_m) or page_label}"
            groups.append(
                {
                    "key": key,
                    "structure_id": sid,
                    "structure_type": stype,
                    "chainage_m": ch_m,
                    "facts": [fact],
                }
            )
        else:
            if not matched_group["structure_id"] and sid:
                matched_group["structure_id"] = sid
                matched_group["key"] = sid
            if not matched_group["structure_type"] and stype:
                matched_group["structure_type"] = stype
            matched_group["facts"].append(fact)

    return {g["key"]: g["facts"] for g in groups}


_GRAND_TOTAL_RE = re.compile(
    r"\b(grand\s+total|overall\s+total|total\s+boq|net\s+total|gross\s+total|total\s+structures\s+boq|total\s+cost\s+of\s+work)\b",
    re.IGNORECASE,
)
_SUBTOTAL_RE = re.compile(
    r"\b(sub[\s\-]*total|section\s+total|part\s+total|total\s+(?:of|for)\s+(?:section|part))\b"
    r"|\btotal\b.*\b(section|part)\s+[a-z0-9ivx]+\b",
    re.IGNORECASE,
)
_CUMULATIVE_GRAND_RE = re.compile(
    r"^total(?:\s+amount|\s+rs\.?|\s*\([a-z\s\+]+\))?$",
    re.IGNORECASE,
)
_AMBIGUOUS_TOTAL_RE = re.compile(
    r"\b(incl(?:uding|\.)?|carried\s+forward|brought\s+forward|cumulative|escalation|cess|gst|contingenc|adjustment|provisional)\b"
    r"|\([a-z]\+[a-z0-9\+]+",
    re.IGNORECASE,
)


def _line_effective_amount(item: dict[str, Any]) -> Optional[float]:
    if item.get("computed_amount") is not None:
        return float(item["computed_amount"])
    if item.get("stated_amount") is not None:
        return float(item["stated_amount"])
    return None


def _evaluate_boq_sheet_totals(
    doc_id: int,
    doc_name: str,
    sheet_name: str,
    sheet_items: list[dict[str, Any]],
    tol: float,
) -> list[FindingDraft]:
    """Audit section subtotals, grand totals, and ambiguous total rows without double-counting."""
    findings: list[FindingDraft] = []
    ordered = sorted(sheet_items, key=lambda x: int(x.get("row_number") or 0))
    total_count = sum(1 for it in ordered if it.get("is_total_row"))
    if total_count == 0:
        return findings

    has_lines_after: list[bool] = [False] * len(ordered)
    seen_line_after = False
    for idx in range(len(ordered) - 1, -1, -1):
        has_lines_after[idx] = seen_line_after
        it = ordered[idx]
        if not it.get("is_total_row") and _line_effective_amount(it) is not None:
            seen_line_after = True

    all_line_sum = 0.0
    all_line_count = 0
    sec_line_sum = 0.0
    sec_line_count = 0
    sections_closed = 0
    sec_has_ref_or_gap = False
    sheet_has_ref_or_gap = False

    def _make_evidence(tr: dict[str, Any], raw_val: str, norm_val: str) -> list[dict[str, Any]]:
        return [
            {
                "document_id": doc_id,
                "document_name": doc_name,
                "doc_type": "boq",
                "page_number": 1,
                "cell_ref": tr["cell_ref"],
                "raw_value": raw_val,
                "normalized_value": norm_val,
                "snippet": tr["source_snippet"],
            }
        ]

    for idx, item in enumerate(ordered):
        if not item.get("is_total_row"):
            eff = _line_effective_amount(item)
            snippet = str(item.get("source_snippet") or "")
            if "#REF!" in snippet or (item.get("quantity") is not None and eff is None):
                sec_has_ref_or_gap = True
                sheet_has_ref_or_gap = True
            if eff is not None:
                all_line_sum += eff
                all_line_count += 1
                sec_line_sum += eff
                sec_line_count += 1
            continue

        stated = item.get("stated_amount")
        if stated is None:
            continue

        desc = str(item.get("description") or "").strip()
        desc_l = desc.lower()

        is_ambiguous = False
        ambiguity_reason = ""
        expected_sum: Optional[float] = None
        scope_label = "sheet total"

        if _AMBIGUOUS_TOTAL_RE.search(desc):
            is_ambiguous = True
            ambiguity_reason = "Description indicates cumulative/inclusive adjustments beyond direct sheet line items."
        elif _GRAND_TOTAL_RE.search(desc):
            if has_lines_after[idx] or all_line_count == 0 or sheet_has_ref_or_gap:
                is_ambiguous = True
                ambiguity_reason = "Grand total scope is incomplete or followed by additional line items."
            else:
                expected_sum = round(all_line_sum, 2)
                scope_label = "grand total"
        elif _SUBTOTAL_RE.search(desc):
            if sec_line_count == 0 or sec_has_ref_or_gap:
                is_ambiguous = True
                ambiguity_reason = "Section subtotal has no clean contiguous block of line items above it."
            else:
                expected_sum = round(sec_line_sum, 2)
                scope_label = "section subtotal"
        else:
            if sections_closed == 0 and sec_line_count > 0 and has_lines_after[idx] and not sec_has_ref_or_gap:
                expected_sum = round(sec_line_sum, 2)
                scope_label = "section subtotal"
            elif total_count == 1 and all_line_count > 0 and not has_lines_after[idx] and not sheet_has_ref_or_gap:
                expected_sum = round(all_line_sum, 2)
                scope_label = "sheet total"
            elif (
                sections_closed >= 2
                and sec_line_count == 0
                and not has_lines_after[idx]
                and not sheet_has_ref_or_gap
                and bool(_CUMULATIVE_GRAND_RE.match(desc_l))
            ):
                expected_sum = round(all_line_sum, 2)
                scope_label = "grand total"
            else:
                is_ambiguous = True
                ambiguity_reason = (
                    "Multi-total sheet row does not unambiguously identify whether it covers a section subtotal or grand total."
                )

        if is_ambiguous or expected_sum is None:
            findings.append(
                FindingDraft(
                    rule_id="NEXT-002",
                    category="BOQ Arithmetic",
                    severity="Advisory",
                    title=f"Ambiguous BOQ total scope ({item['cell_ref']})",
                    summary=f"Row '{desc}' on sheet '{sheet_name}' states {stated:,.2f}. {ambiguity_reason}",
                    structure_key=item["cell_ref"],
                    chainage_display=None,
                    suggested_action="Verify referenced section rows or formula range manually before approving.",
                    clause_ref=None,
                    evidence=_make_evidence(item, f"Stated {stated:,.2f}", "Scope ambiguous — review"),
                )
            )
        else:
            diff = round(abs(expected_sum - stated), 2)
            if diff > tol:
                findings.append(
                    FindingDraft(
                        rule_id="NEXT-002",
                        category="BOQ Arithmetic",
                        severity="Critical",
                        title=f"BOQ {scope_label} mismatch ({item['cell_ref']})",
                        summary=(
                            f"Sheet '{sheet_name}' {scope_label} expected {expected_sum:,.2f} from applicable line items, "
                            f"but '{desc}' states {stated:,.2f} (difference: {diff:,.2f})."
                        ),
                        structure_key=item["cell_ref"],
                        chainage_display=None,
                        suggested_action=f"Reconcile BOQ {scope_label} against its constituent line items.",
                        clause_ref=None,
                        evidence=_make_evidence(item, f"Stated {stated:,.2f}", f"Expected {expected_sum:,.2f}"),
                    )
                )

        if scope_label == "section subtotal" or (is_ambiguous and sec_line_count > 0):
            sec_line_sum = 0.0
            sec_line_count = 0
            sec_has_ref_or_gap = False
            sections_closed += 1

    return findings


def run_validation(
    facts: list[dict[str, Any]],
    boq_items: list[dict[str, Any]],
    documents: list[dict[str, Any]],
) -> list[FindingDraft]:
    rules = load_rules()
    findings: list[FindingDraft] = []
    boq_spans = [f for f in facts if f.get("extraction_method") == "boq_structure_inventory"]
    count_facts = [f for f in facts if f.get("structure_count") is not None]
    facts = [f for f in facts if f["doc_type"] != "boq" and f.get("structure_count") is None]

    def rule_enabled(rule_id: str) -> bool:
        r = rules.get(rule_id)
        return True if r is None else bool(r.get("enabled", True))

    # 1. Duplicate structure entries within the same document (CORE-004)
    if rule_enabled("CORE-004"):
        by_doc: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for f in facts:
            by_doc[f["document_id"]].append(f)

        for doc_id, doc_facts in by_doc.items():
            seen: dict[tuple[Optional[str], Optional[float], Optional[str]], dict[str, Any]] = {}
            for f in doc_facts:
                sig = (
                    f.get("structure_id"),
                    round(f["chainage_m"], 1) if f.get("chainage_m") is not None else None,
                    f.get("structure_type"),
                )
                if sig == (None, None, None):
                    continue
                if sig in seen and sig[1] is not None:
                    prev = seen[sig]
                    ch_disp = format_chainage(f.get("chainage_m"))
                    findings.append(
                        FindingDraft(
                            rule_id="CORE-004",
                            category="Completeness & Consistency",
                            severity="Minor",
                            title=f"Duplicate structure entry in {f['document_name']}",
                            summary=(
                                f"{display_structure_type(f.get('structure_type'))} at chainage {ch_disp} "
                                f"appears multiple times in {f['document_name']} (pages {prev['page_number']} and {f['page_number']})."
                            ),
                            structure_key=f.get("structure_id") or f"{f.get('structure_type')}@{ch_disp}",
                            chainage_display=ch_disp,
                            suggested_action="Confirm whether duplicate row/callout is intentional or remove redundant entry.",
                            clause_ref=None,
                            evidence=[
                                _fact_evidence(prev, prev.get("chainage_raw"), ch_disp),
                                _fact_evidence(f, f.get("chainage_raw"), ch_disp),
                            ],
                        )
                    )
                else:
                    seen[sig] = f

    # 2. Cross-document parameter & completeness checks (CORE-001, CORE-002, CORE-003)
    groups = _group_facts(facts)
    core_doc_types_present = {
        d["doc_type"]
        for d in documents
        if d["doc_type"] in {"dpr_report", "technical_schedule", "gad_drawing"}
        and d.get("status", "processed") == "processed"
    }

    for key, group_facts in groups.items():
        ch_values = [f["chainage_m"] for f in group_facts if f.get("chainage_m") is not None]
        ch_disp = format_chainage(ch_values[0]) if ch_values else None
        stype_disp = display_structure_type(
            next((f.get("structure_type") for f in group_facts if f.get("structure_type")), None)
        )

        # CORE-001: Width consistency
        if rule_enabled("CORE-001"):
            findings.extend(_check_widths(group_facts, key, stype_disp, ch_disp, rules.get("CORE-001", {})))

        # CORE-002: Span consistency
        if rule_enabled("CORE-002"):
            span_facts = [f for f in group_facts if f.get("span_m") is not None]
            if len(span_facts) >= 2:
                vals = [f["span_m"] for f in span_facts]
                diff = round(max(vals) - min(vals), 3)
                tol = rules.get("CORE-002", {}).get("tolerance_m", SPAN_TOLERANCE_M)
                crit_thresh = rules.get("CORE-002", {}).get("severity_critical_threshold_m", 1.0)
                if diff > tol:
                    sev = "Critical" if diff > crit_thresh else "Major"
                    detail_parts = [
                        f"{f['document_name']} p.{f['page_number']} reports {f['span_m']} m ({f.get('span_raw')})"
                        for f in span_facts
                    ]
                    findings.append(
                        FindingDraft(
                            rule_id="CORE-002",
                            category="Cross-Document Consistency",
                            severity=sev,
                            title=f"Possible span discrepancy — {stype_disp} ({key})",
                            summary=f"{'; '.join(detail_parts)}. Difference: {diff} m.",
                            structure_key=key,
                            chainage_display=ch_disp,
                            suggested_action="Verify approved structural span arrangement across DPR, schedule, and GAD.",
                            clause_ref=None,
                            evidence=[
                                _fact_evidence(f, f.get("span_raw"), f"{f['span_m']} m")
                                for f in span_facts
                            ],
                        )
                    )

        # CORE-003: Missing structure in Technical Schedule when present in DPR/GAD (or vice versa)
        if rule_enabled("CORE-003") and len(core_doc_types_present) >= 2 and ch_values:
            present_types = {f["doc_type"] for f in group_facts}
            missing_in = sorted(core_doc_types_present - present_types)
            if missing_in and ("technical_schedule" in missing_in or "dpr_report" in missing_in):
                findings.append(
                    FindingDraft(
                        rule_id="CORE-003",
                        category="Completeness & Consistency",
                        severity="Major",
                        title=f"Structure missing from {', '.join(missing_in)} — {stype_disp} ({key})",
                        summary=(
                            f"{stype_disp} at chainage {ch_disp} was found in {', '.join(sorted(present_types))}, "
                            f"but no matching entry was detected in {', '.join(missing_in)}."
                        ),
                        structure_key=key,
                        chainage_display=ch_disp,
                        suggested_action="Confirm whether structure was omitted from the schedule/report or listed under a different chainage/ID.",
                        clause_ref=None,
                        evidence=[
                            _fact_evidence(f, f.get("chainage_raw"), ch_disp)
                            for f in group_facts
                        ],
                    )
                )

        # CORE-006: Chainage consistency for matched Structure ID
        if rule_enabled("CORE-006"):
            ch_facts = [f for f in group_facts if f.get("chainage_m") is not None]
            if len(ch_facts) >= 2:
                vals = [f["chainage_m"] for f in ch_facts]
                diff = round(max(vals) - min(vals), 2)
                tol = rules.get("CORE-006", {}).get("tolerance_m", CHAINAGE_TOLERANCE_M)
                crit_thresh = rules.get("CORE-006", {}).get("severity_critical_threshold_m", 50.0)
                if diff > tol:
                    sev = "Critical" if diff > crit_thresh else "Major"
                    detail_parts = [
                        f"{f['document_name']} p.{f['page_number']} reports {format_chainage(f['chainage_m'])} ({f.get('chainage_raw')})"
                        for f in ch_facts
                    ]
                    findings.append(
                        FindingDraft(
                            rule_id="CORE-006",
                            category="Cross-Document Consistency",
                            severity=sev,
                            title=f"Possible chainage discrepancy — {stype_disp} ({key})",
                            summary=f"{'; '.join(detail_parts)}. Offset: {diff} m.",
                            structure_key=key,
                            chainage_display=ch_disp,
                            suggested_action="Verify alignment chainage for this structure ID across DPR, schedule, and GAD.",
                            clause_ref=None,
                            evidence=[
                                _fact_evidence(f, f.get("chainage_raw"), format_chainage(f["chainage_m"]))
                                for f in ch_facts
                            ],
                        )
                    )

        # CORE-007: Structure type consistency across documents
        if rule_enabled("CORE-007"):
            type_facts = [f for f in group_facts if f.get("structure_type")]
            distinct_types = {f["structure_type"] for f in type_facts}
            if len(distinct_types) > 1:
                detail_parts = [
                    f"{f['document_name']} p.{f['page_number']} classifies as {display_structure_type(f['structure_type'])}"
                    for f in type_facts
                ]
                findings.append(
                    FindingDraft(
                        rule_id="CORE-007",
                        category="Cross-Document Consistency",
                        severity="Major",
                        title=f"Structure type mismatch — {key}",
                        summary=f"{'; '.join(detail_parts)}.",
                        structure_key=key,
                        chainage_display=ch_disp,
                        suggested_action="Reconcile structure classification across DPR report, schedule, and GAD drawing.",
                        clause_ref=None,
                        evidence=[
                            _fact_evidence(f, f.get("structure_type"), display_structure_type(f["structure_type"]))
                            for f in type_facts
                        ],
                    )
                )

    if rule_enabled("CORE-002") and boq_spans:
        findings.extend(_check_boq_spans(facts, boq_spans, rules.get("CORE-002", {})))
    if rule_enabled("CORE-008") and count_facts:
        findings.extend(_check_summary_counts(count_facts))

    # 3. Uncertain extractions (CORE-005)
    if rule_enabled("CORE-005"):
        for f in facts:
            if f.get("uncertain"):
                ch_disp = format_chainage(f.get("chainage_m"))
                findings.append(
                    FindingDraft(
                        rule_id="CORE-005",
                        category="Extraction Quality",
                        severity="Advisory",
                        title=f"Uncertain extracted record in {f['document_name']} p.{f['page_number']}",
                        summary=(
                            "Some fields could not be normalized deterministically with high confidence and require officer verification."
                        ),
                        structure_key=f.get("structure_id") or ch_disp,
                        chainage_display=ch_disp,
                        suggested_action="Inspect extracted values in Extraction Review and correct or confirm against source page.",
                        clause_ref=None,
                        evidence=[_fact_evidence(f, f.get("chainage_raw"), ch_disp)],
                    )
                )

    # 4. BOQ Arithmetic Checks (NEXT-001 & NEXT-002)
    boq_doc_map = {d["id"]: d for d in documents}
    items_by_sheet: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)

    for item in boq_items:
        doc = boq_doc_map.get(item["document_id"], {})
        doc_name = doc.get("filename", f"boq-{item['document_id']}")
        items_by_sheet[(item["document_id"], item["sheet_name"])].append(item)
        if item.get("is_total_row"):
            continue

        qty = item.get("quantity")
        rate = item.get("rate")
        stated = item.get("stated_amount")
        computed = item.get("computed_amount")

        if rule_enabled("NEXT-001") and computed is not None and stated is not None:
            diff = round(abs(computed - stated), 2)
            tol = rules.get("NEXT-001", {}).get("tolerance_inr", BOQ_AMOUNT_TOLERANCE_INR)
            if diff > tol:
                findings.append(
                    FindingDraft(
                        rule_id="NEXT-001",
                        category="BOQ Arithmetic",
                        severity="Major",
                        title=f"BOQ line arithmetic mismatch ({item['cell_ref']})",
                        summary=(
                            f"Item '{item['description']}' has Qty ({qty}) × Rate ({rate}) = {computed:,.2f}, "
                            f"but stated amount is {stated:,.2f} (difference: {diff:,.2f})."
                        ),
                        structure_key=item.get("item_code") or item["cell_ref"],
                        chainage_display=None,
                        suggested_action="Recalculate BOQ line item amount and correct spreadsheet formula/value.",
                        clause_ref=None,
                        evidence=[
                            {
                                "document_id": item["document_id"],
                                "document_name": doc_name,
                                "doc_type": "boq",
                                "page_number": 1,
                                "cell_ref": item["cell_ref"],
                                "raw_value": f"Stated {stated:,.2f}",
                                "normalized_value": f"Expected {computed:,.2f}",
                                "snippet": item["source_snippet"],
                            }
                        ],
                    )
                )

    if rule_enabled("NEXT-002"):
        tol = float(rules.get("NEXT-002", {}).get("tolerance_inr", BOQ_AMOUNT_TOLERANCE_INR))
        for (doc_id, sheet_name), sheet_items in items_by_sheet.items():
            doc = boq_doc_map.get(doc_id, {})
            doc_name = doc.get("filename", f"boq-{doc_id}")
            findings.extend(
                _evaluate_boq_sheet_totals(doc_id, doc_name, sheet_name, sheet_items, tol)
            )

    # 5. Document revision consistency (NEXT-003)
    if rule_enabled("NEXT-003"):
        revs = {
            d["id"]: d["revision"].strip().upper()
            for d in documents
            if d.get("revision") and str(d["revision"]).strip()
        }
        distinct_revs = set(revs.values())
        if len(distinct_revs) > 1:
            findings.append(
                FindingDraft(
                    rule_id="NEXT-003",
                    category="Revision Control",
                    severity="Minor",
                    title="Inconsistent document revisions across project files",
                    summary=f"Uploaded project documents carry differing revisions: {', '.join(sorted(distinct_revs))}.",
                    structure_key=None,
                    chainage_display=None,
                    suggested_action="Verify that all DPR chapters, schedules, and GAD drawings belong to the latest approved revision.",
                    clause_ref=None,
                    evidence=[
                        {
                            "document_id": d["id"],
                            "document_name": d["filename"],
                            "doc_type": d["doc_type"],
                            "page_number": 1,
                            "revision": d["revision"],
                            "raw_value": d["revision"],
                            "normalized_value": d["revision"],
                            "snippet": f"Document {d['filename']} ({d['doc_type']}) marked revision {d['revision']}",
                        }
                        for d in documents
                        if d.get("revision")
                    ],
                )
            )

    # 3b. Warn explicitly if documents failed, used unsupported format, or had raster/scanned pages
    for d in documents:
        pm = d.get("parse_method") or ""
        status = d.get("status") or ""
        if status in {"failed", "unsupported_format"}:
            findings.append(
                FindingDraft(
                    rule_id="CORE-005",
                    category="Extraction Quality",
                    severity="Major",
                    title=f"Document skipped ({status}) — {d['filename']}",
                    summary=(
                        f"Document '{d['filename']}' ({d['doc_type']}) could not be parsed cleanly "
                        f"(status: {status}, detail: {pm or 'unsupported file type/type mismatch'}). "
                        "Remaining package documents were still processed."
                    ),
                    structure_key=f"doc-{d['id']}",
                    chainage_display=None,
                    suggested_action=(
                        "Verify file integrity and matching Document Type (PDF for DPR/Schedule/GAD, XLSX/XLSM for BOQ), then re-upload and reprocess."
                    ),
                    clause_ref=None,
                    evidence=[
                        {
                            "document_id": d["id"],
                            "document_name": d["filename"],
                            "doc_type": d["doc_type"],
                            "page_number": 1,
                            "revision": d.get("revision"),
                            "raw_value": status,
                            "normalized_value": pm or status,
                            "snippet": f"Document {d['filename']} marked '{status}' ({pm or 'unsupported'}).",
                        }
                    ],
                )
            )
            continue
        if "ocr_candidates=" in pm:
            findings.append(
                FindingDraft(
                    rule_id="CORE-005",
                    category="Extraction Quality",
                    severity="Major",
                    title=f"Scanned / raster PDF pages skipped (OCR unavailable) — {d['filename']}",
                    summary=(
                        f"Document '{d['filename']}' ({d['doc_type']}) contains scanned/image-only pages "
                        f"({pm}) with insufficient embedded vector text for automated parsing in the current runtime."
                    ),
                    structure_key=None,
                    chainage_display=None,
                    suggested_action=(
                        "Run locally via ./scripts/run_dev.sh with Tesseract or PaddleOCR enabled, "
                        "or upload a searchable vector PDF exported from CAD/word-processor."
                    ),
                    clause_ref=None,
                    evidence=[
                        {
                            "document_id": d["id"],
                            "document_name": d["filename"],
                            "doc_type": d["doc_type"],
                            "page_number": 1,
                            "revision": d.get("revision"),
                            "raw_value": pm,
                            "normalized_value": "OCR required",
                            "snippet": f"Scanned/raster PDF pages detected ({pm}); zero embedded text on flagged pages.",
                        }
                    ],
                )
            )

    return findings
