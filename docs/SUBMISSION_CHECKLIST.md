# NHAI Innovation Hackathon 8.0 — Submission Checklist
**Deadline:** 14 December 2026, 11:00 AM

## Live Demo Access
- **Deployed URL:** https://infraaudit-ai.vercel.app
- **Demo Officer Account:** Officer ID `NHAI-OFF-001` | Password `nhai-demo-2026` (or click *Fill Demo Credentials* on `/login`)

## Five Official Deliverables
1. **Concept Note:** [`docs/CONCEPT_NOTE.md`](../docs/CONCEPT_NOTE.md) — covers problem statement, engineering review methodology, zero-cost local + Vercel Services stack, and NHAI appraisal workflow.
2. **Working Prototype:** Live deployment (`https://infraaudit-ai.vercel.app`) + local runner (`./scripts/run_dev.sh`) with NHAI Officer Sign-In, one-click synthetic demo (`Load Synthetic Demo`), multi-document upload, extraction review/correction, deterministic cross-validation, highlighted side-by-side evidence viewer, officer review attribution, and ReportLab PDF export.
3. **Sample Outputs:**
   - Synthetic benchmark outputs in [`fixtures/synthetic/sample_audit_report.pdf`](../fixtures/synthetic/sample_audit_report.pdf) and [`fixtures/synthetic/sample_findings.json`](../fixtures/synthetic/sample_findings.json).
   - Local official `NH-753B` sample validation outputs and 42-case accuracy benchmark reports were generated locally under git-ignored directories (`data/exports/nh753b_local_audit_report.pdf`, `data/nhai_samples/eval/`) for authorized hackathon review without committing restricted NHAI files to Git.
4. **Technical Documentation:** [`docs/TECHNICAL_DOCS.md`](../docs/TECHNICAL_DOCS.md) — covers system architecture, rule catalog (`rules/validation_rules.json`), separate synthetic vs. official `NH-753B` before/after accuracy metrics, scale & recovery benchmarks (`355.75 MB` local PDF vs. `25 MB` hosted chunked cap), honest limitations, and roadmap.
5. **Source Code:** Pushed cleanly to GitHub (`main` branch) with `.gitignore` excluding restricted NHAI sample files, `.venv`, `.vercel`, `node_modules`, `.db`, and model weights.

## Pre-Submission Verification Commands
```bash
.venv/bin/pytest -v backend/tests/test_pipeline.py
.venv/bin/python scripts/evaluate_prototype.py
(cd frontend && npm run build)
```
