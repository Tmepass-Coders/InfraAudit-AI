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
   - *(Action required before final upload)* Upload the official NHAI sample DPR documents (`DPR Report`, `Schedule B`, `GAD`, `BOQ`) locally via `./scripts/run_dev.sh` (keeping files under `data/nhai_samples/` git-ignored) and export the real Audit PDF / JSON outputs **only** to the authorized hackathon submission portal.
4. **Technical Documentation:** [`docs/TECHNICAL_DOCS.md`](../docs/TECHNICAL_DOCS.md) — covers system architecture, rule catalog (`rules/validation_rules.json`), measured synthetic benchmark results, Schedule C filtering validation, honest limitations, and roadmap.
5. **Source Code:** Pushed cleanly to GitHub (`main` branch) with `.gitignore` excluding restricted NHAI sample files, `.venv`, `.vercel`, `node_modules`, `.db`, and model weights.

## Pre-Submission Verification Commands
```bash
.venv/bin/pytest -v backend/tests/test_pipeline.py
.venv/bin/python scripts/evaluate_prototype.py
(cd frontend && npm run build)
```
