# InfraAudit-AI — Technical Documentation

## 1. System Architecture
```text
Next.js 15 UI (Vercel Frontend Service / localhost:3000)
   │  REST (/api/*) + Bearer / ?token= Auth + Highlighted PNG Page Previews
   ▼
FastAPI Backend (Vercel Python Service / localhost:8000)
   ├── Auth: Salted PBKDF2-SHA256 officer accounts + session tokens (officers, officer_sessions)
   ├── Parsers: PyMuPDF (text + bbox), pdfplumber (tables), openpyxl (BOQ), Drawing/OCR hook
   ├── Normalizer: Chainage (12+450 / Km 12.450), Length (mm/cm/m/km, NxL), Structure IDs/Types
   ├── Extractor: Deterministic table/line extraction + facility-table filter + optional Ollama fallback
   ├── Validator: Versioned deterministic rules (rules/validation_rules.json)
   ├── Storage: Dual-mode — SQLite locally, Neon Postgres (with pg_advisory_lock DDL + document_blobs) on Vercel
   └── Exporter: ReportLab Audit PDF (with officer attribution) + JSON bundle
```

## 2. Validation Logic (`rules/validation_rules.json`)
| Rule ID | Tier | Check | Severity Logic |
|---|---|---|---|
| `CORE-001` | Core | Cross-document carriageway/deck width consistency (`tol = 0.05 m`) | `Critical` if diff > `0.5 m`, else `Major` |
| `CORE-002` | Core | Cross-document span consistency (`tol = 0.05 m`) | `Critical` if diff > `1.0 m`, else `Major` |
| `CORE-003` | Core | Structure present in DPR/GAD but missing in Schedule (or vice versa) | `Major` |
| `CORE-004` | Core | Duplicate structure entry within the same document | `Minor` |
| `CORE-005` | Core | Uncertain or incomplete extracted parameters flagged for review | `Advisory` |
| `CORE-006` | Core | Chainage offset across documents for matched Structure ID (`tol = 5.0 m`) | `Critical` if offset > `50.0 m`, else `Major` |
| `CORE-007` | Core | Structure classification mismatch across documents | `Major` |
| `NEXT-001` | Next | BOQ line item arithmetic (`Quantity × Rate` vs `Stated Amount`, `tol = INR 1.0`) | `Major` |
| `NEXT-002` | Next | BOQ sheet/grand total vs sum of line items (`tol = INR 1.0`) | `Critical` |
| `NEXT-003` | Next | Document revision mismatch across uploaded files | `Minor` |
| `ADV-IRC-001` | Advanced | IRC/MoRTH geometric standard check | Disabled (`clause_verified: false`) until verified |

## 3. Performance, Benchmark & Sample Observations
Evaluated via `scripts/evaluate_prototype.py` against `fixtures/synthetic/ground_truth.json` (`synthetic_nh48_v1`: 4 documents — DPR Report PDF, Technical Schedule PDF, GAD Drawing PDF, and Excel BOQ):
- **End-to-end parse + extract + validate time:** `44.86 ms` (deterministic path, Ollama disabled)
- **Expected ground-truth structure facts:** `6` | **Exact matches:** `6` (**Fact Recall = `1.0`**)
- **Expected discrepancy rule classes:** `6` (`CORE-001`, `CORE-003`, `CORE-004`, `NEXT-001`, `NEXT-002`, `NEXT-003`)
- **Detected discrepancy rule classes:** `6` (**Precision = `1.0`**, **Recall = `1.0`**)
- **Automated Pytest suite (`backend/tests/test_pipeline.py`):** **6 passed** (`test_normalizers`, `test_officer_auth_flow`, `test_end_to_end_pipeline`, `test_demo_loader`, `test_chainage_and_type_mismatch_rules`, `test_non_structure_facility_tables_ignored`).
- **Real Schedule C Inspection (`Schedule C (NH-753B).pdf`, 24 pages):** Non-structure facility/road-marking/signage/tree-plantation table filters reduced noisy structure false positives from `16` (`15` `CORE-005` advisories) down to `2` valid `Design Chainage` entries (`141+800`, `144+900` on page 17).
- **Live Vercel Production Deployment (`https://infraaudit-ai.vercel.app`):** Verified concurrent `GET /api/health`, `GET /api/rules`, `GET /login`, Officer Sign-In, `POST /api/demo/load`, all 3 `CORE-001` highlighted PNG page previews (`200 OK`, `image/png`), officer review attribution, ReportLab PDF export, and 0 error logs via `vercel logs`.

> Note: Benchmark precision/recall numbers above reflect the **synthetic** NH-48 fixture set only. Full cross-document accuracy on multi-volume official NHAI DPR samples depends on testing matched DPR + Schedule B + GAD + BOQ packages together.

## 4. Honest Limitations
1. **Multi-Document Real NHAI Benchmark Pending:** Only `Schedule C (NH-753B).pdf` was tested locally; full cross-document evaluation across matched `DPR Report + Schedule B + GAD + BOQ` files requires uploading the complete sample package from the Hackathon Drive folder.
2. **Scanned Pages & Handwritten/Raster CAD Drawings:** Local environment and Vercel serverless runtime do not run `tesseract` or `ollama`; raster-only PDFs without embedded text require installing Tesseract/PaddleOCR and/or a local vision model.
3. **IRC/MoRTH Clause Rules:** `ADV-IRC-001` is intentionally disabled until exact NHAI/IRC edition, clause numbers, and highway-class applicability conditions are curated and verified by a domain engineer.
4. **Vercel Request Body & Runtime Limits:** Vercel Functions cap request/response payloads at `4.5 MB` (large multi-hundred-MB DPR PDFs should be split by chapter/schedule or run via the local `./scripts/run_dev.sh` workbench).

## 5. Future Development
- Benchmark and tune header/prose extractors across full official NHAI DPR + Schedule B + GAD + BOQ packages.
- Add verified IRC:SP:73 / IRC:SP:84 / IRC:SP:87 / MoRTH rule packs with exact clause citations and applicability filters.
- Add Vercel Blob / chunked upload support for DPR volumes exceeding `4.5 MB`.
