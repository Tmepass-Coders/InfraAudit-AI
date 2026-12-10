# NHAI Innovation Hackathon 8.0 — Submission Checklist
**Deadline:** 14 December 2026, 11:00 AM

## Five Official Deliverables
1. **Concept Note:** [`docs/CONCEPT_NOTE.md`](../docs/CONCEPT_NOTE.md) — covers problem statement, engineering review methodology, zero-cost local stack, and NHAI appraisal workflow.
2. **Working Prototype:** Full-stack FastAPI + Next.js application (`./scripts/run_dev.sh`) with one-click synthetic demo (`Load Synthetic Demo`), multi-document upload, extraction review/correction, deterministic cross-validation, highlighted side-by-side evidence viewer, officer review, and ReportLab PDF export.
3. **Sample Outputs:**
   - Synthetic benchmark outputs in [`fixtures/synthetic/sample_audit_report.pdf`](../fixtures/synthetic/sample_audit_report.pdf) and [`fixtures/synthetic/sample_findings.json`](../fixtures/synthetic/sample_findings.json).
   - *(Action required before final upload)* Download the official NHAI sample DPR dataset into `data/nhai_samples/` (git-ignored), run validation locally, and include those real sample outputs **only** in the authorized hackathon submission portal (never on GitHub).
4. **Technical Documentation:** [`docs/TECHNICAL_DOCS.md`](../docs/TECHNICAL_DOCS.md) — covers system architecture, rule catalog (`rules/validation_rules.json`), measured synthetic benchmark results (`scripts/evaluate_prototype.py`), honest limitations, and roadmap.
5. **Source Code:** Pushed cleanly to GitHub (`main` branch) with `.gitignore` excluding restricted NHAI sample files, `.venv`, `node_modules`, `.db`, and model weights.

## Pre-Submission Verification Commands
```bash
.venv/bin/pytest -v backend/tests/test_pipeline.py
.venv/bin/python scripts/evaluate_prototype.py
(cd frontend && npm run build)
```
