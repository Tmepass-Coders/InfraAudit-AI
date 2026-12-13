"""Evaluate extraction and validation metrics against synthetic ground truth."""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.parsers.boq_parser import parse_boq_excel
from app.parsers.drawing_parser import parse_drawing_pdf
from app.parsers.pdf_parser import parse_pdf
from app.services.exporter import export_audit_pdf
from app.services.extractor import extract_facts_from_pdf
from app.services.validator import run_validation

FIXTURE_DIR = ROOT / "fixtures" / "synthetic"


def main() -> None:
    gt = json.loads((FIXTURE_DIR / "ground_truth.json").read_text(encoding="utf-8"))

    t0 = time.perf_counter()
    dpr = parse_pdf(FIXTURE_DIR / "synthetic_dpr_report.pdf")
    sched = parse_pdf(FIXTURE_DIR / "synthetic_technical_schedule.pdf")
    gad, gad_rev = parse_drawing_pdf(FIXTURE_DIR / "synthetic_gad_drawing.pdf")
    boq_rows, _ = parse_boq_excel(FIXTURE_DIR / "synthetic_boq.xlsx")

    docs = [
        {"id": 1, "filename": "synthetic_dpr_report.pdf", "doc_type": "dpr_report", "revision": "R1"},
        {"id": 2, "filename": "synthetic_technical_schedule.pdf", "doc_type": "technical_schedule", "revision": "R1"},
        {"id": 3, "filename": "synthetic_gad_drawing.pdf", "doc_type": "gad_drawing", "revision": gad_rev},
        {"id": 4, "filename": "synthetic_boq.xlsx", "doc_type": "boq", "revision": "R1"},
    ]

    extracted_all = []
    for doc_id, doc_type, rev, parsed in [
        (1, "dpr_report", "R1", dpr),
        (2, "technical_schedule", "R1", sched),
        (3, "gad_drawing", gad_rev, gad),
    ]:
        for f in extract_facts_from_pdf(parsed, doc_revision=rev):
            extracted_all.append(
                {
                    "document_id": doc_id,
                    "document_name": docs[doc_id - 1]["filename"],
                    "doc_type": doc_type,
                    "page_number": f.page_number,
                    "structure_id": f.structure_id,
                    "structure_type": f.structure_type,
                    "chainage_raw": f.chainage_raw,
                    "chainage_m": f.chainage_m,
                    "span_raw": f.span_raw,
                    "span_m": f.span_m,
                    "width_raw": f.width_raw,
                    "width_m": f.width_m,
                    "width_label": f.width_label,
                    "revision": f.revision,
                    "uncertain": f.uncertain,
                    "source_snippet": f.source_snippet,
                    "bbox": f.bbox,
                }
            )

    boq_dicts = [
        {
            "document_id": 4,
            "sheet_name": b.sheet_name,
            "row_number": b.row_number,
            "item_code": b.item_code,
            "description": b.description,
            "unit": b.unit,
            "quantity": b.quantity,
            "rate": b.rate,
            "stated_amount": b.stated_amount,
            "computed_amount": b.computed_amount,
            "is_total_row": b.is_total_row,
            "cell_ref": b.cell_ref,
            "source_snippet": b.source_snippet,
        }
        for b in boq_rows
    ]

    findings = run_validation(extracted_all, boq_dicts, docs)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

    # Fact accuracy against ground truth
    matched_facts = 0
    for exp in gt["expected_facts"]:
        hit = any(
            ef["doc_type"] == exp["doc_type"]
            and ef["structure_id"] == exp["structure_id"]
            and ef["structure_type"] == exp["structure_type"]
            and ef["chainage_m"] == exp["chainage_m"]
            and ef["span_m"] == exp["span_m"]
            and ef["width_m"] == exp["width_m"]
            for ef in extracted_all
        )
        if hit:
            matched_facts += 1

    expected_rules = set(gt["expected_finding_rules"])
    found_rules = {f.rule_id for f in findings}
    tp = len(expected_rules & found_rules)
    fp = len(found_rules - expected_rules)
    fn = len(expected_rules - found_rules)
    precision = round(tp / (tp + fp), 3) if (tp + fp) else 0.0
    recall = round(tp / (tp + fn), 3) if (tp + fn) else 0.0

    # Export synthetic sample outputs
    sample_pdf = FIXTURE_DIR / "sample_audit_report.pdf"
    finding_dicts = [
        {
            "rule_id": f.rule_id,
            "category": f.category,
            "severity": f.severity,
            "title": f.title,
            "summary": f.summary,
            "structure_key": f.structure_key,
            "chainage_display": f.chainage_display,
            "suggested_action": f.suggested_action,
            "clause_ref": f.clause_ref,
            "evidence": f.evidence,
            "review_status": "pending_review",
            "officer_note": "",
        }
        for f in findings
    ]
    export_audit_pdf(
        sample_pdf,
        {"name": "NH-48 Synthetic Benchmark", "highway_code": "NH-48"},
        docs,
        finding_dicts,
    )
    (FIXTURE_DIR / "sample_findings.json").write_text(
        json.dumps(finding_dicts, indent=2), encoding="utf-8"
    )

    report = {
        "dataset": gt["dataset"],
        "processing_time_ms": elapsed_ms,
        "expected_facts": len(gt["expected_facts"]),
        "extracted_facts_total": len(extracted_all),
        "exact_ground_truth_fact_matches": matched_facts,
        "fact_recall": round(matched_facts / len(gt["expected_facts"]), 3),
        "expected_rules": sorted(expected_rules),
        "detected_rules": sorted(found_rules),
        "discrepancy_precision": precision,
        "discrepancy_recall": recall,
        "findings_count": len(findings),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
