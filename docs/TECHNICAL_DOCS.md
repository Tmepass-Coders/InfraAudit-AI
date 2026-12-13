# InfraAudit-AI — Technical Documentation

## 1. System Architecture
```text
Next.js 15 UI (Vercel Frontend Service / localhost:3000)
   │  REST (/api/*) + Bearer / HttpOnly Cookie Auth + Authenticated Blob Previews
   ▼
FastAPI Backend (Vercel Python Service / localhost:8000)
   ├── Auth: Salted PBKDF2-SHA256 officer accounts + HttpOnly cookie / Bearer sessions (rejects ?token= URL leaks)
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
- **End-to-end parse + extract + validate time (synthetic):** `40.9 ms` (deterministic path, Ollama disabled)
- **Expected ground-truth structure facts:** `6` | **Exact matches:** `6` (**Fact Recall = `1.0`**)
- **Expected discrepancy rule classes:** `6` (`CORE-001`, `CORE-003`, `CORE-004`, `NEXT-001`, `NEXT-002`, `NEXT-003`)
- **Detected discrepancy rule classes:** `6` (**Precision = `1.0`**, **Recall = `1.0`**)
- **Automated Pytest suite (`backend/tests/test_pipeline.py`):** **13 passed** (normalizers & odd chainages, officer auth + `HttpOnly` cookie & `?token=` URL rejection, E2E pipeline, demo loader, chainage/type/revision mismatch rules, multipage tables, raster/scanned PDF explicit `CORE-005` warning, Schedule C facility filtering, CAD `PyMuPDF` fallback when `pdfplumber` fails, and BOQ column-index subheader + dimension-total filtering).
- **Local Official NHAI Sample Package Run (`NH-753B` — outputs kept local & gitignored):**
  - `Draft DPR (Main Report)-R1.pdf` (`77` pages): `160` facts
  - `Schedule B (NH-753B).pdf` (`61` pages): `391` facts
  - `Schedule C (NH-753B).pdf` (`24` pages): `2` facts — non-structure road-marking/signage/plantation filter reduced false positives from `16` to `2` valid `Design Chainage` records on p.17
  - `Cost Estimate - Road works (R4).xlsx` (`74` sheets): `2,447` BOQ rows (`0` column-number `NEXT-001` false positives after skipping index subheaders and `Normative` sheet dimension totals)
  - `NH 753B TCS -02-09-2026.pdf` (`20` pages, AutoCAD vector PDF): parsed cleanly in `29.77 s` via `PyMuPDF` fallback after `pdfplumber`/`pdfminer` raised `PdfminerException`
  - **Combined 4-file core package (`22.86 s` total):** `553` structure facts, `2,447` BOQ items, `1,007` findings (`24` Critical, `388` Major, `42` Minor, `553` Advisory; rule counts: `CORE-001`: `6`, `CORE-003`: `388`, `CORE-004`: `41`, `CORE-005`: `553`, `NEXT-001`: `0`, `NEXT-002`: `18` mostly `RECAP (HAM)`/`RECAP (EPC)` summary sheets, `NEXT-003`: `1`).
- **Live Vercel Production Deployment (`https://infraaudit-ai.vercel.app`):** Verified in fresh incognito headless Chrome + API checks: `HttpOnly` cookie login, `?token=` URL query rejection (`401`), `POST /api/demo/load`, all 3 `CORE-001` highlighted PNG previews (`0` tokens in `img` src URLs), officer review attribution, ReportLab PDF export, and `0` error logs via `vercel logs`.

> Note: Benchmark precision/recall (`1.0`) reflects the **synthetic** NH-48 fixture ground truth. On real multi-volume `NH-753B` documents, heterogeneous Schedule B appendix tables and narrative DPR tables currently produce high `CORE-003` (`388`) and `CORE-005` (`553`) triage volume, highlighting the need for per-schedule schema calibration alongside manual verification before citing real precision/recall.

## 4. Honest Limitations
1. **Unverified Real-World Precision/Recall Labels:** The 4-file `NH-753B` run confirms end-to-end throughput (`23.58 s` across `162` PDF pages + `74` Excel sheets) and cross-document/BOQ execution, while formal ground-truth precision/recall on `NH-753B` (plus vector-heavy `355 MB` Plan & Profile / `280 MB` Road Furniture drawings) requires engineer-labeled ground truth.
2. **Scanned Pages & Handwritten/Raster CAD Drawings:** Local environment and Vercel serverless runtime do not run `tesseract` or `ollama`; when raster-only PDFs are uploaded without OCR, InfraAudit-AI flags them explicitly in both the document queue (`Raster / OCR needed`) and as a `CORE-005` `Major` extraction warning rather than silently skipping them.
3. **IRC/MoRTH Clause Rules:** `ADV-IRC-001` is intentionally disabled until exact NHAI/IRC edition, clause numbers, and highway-class applicability conditions are curated and verified by a domain engineer.
4. **Vercel Request Body & Runtime Limits:** Vercel Functions cap single HTTP requests at `4.5 MB`; InfraAudit-AI bypasses this for `3.5–25 MB` files via automatic `2 MB` browser chunked uploads assembled in Neon Postgres (`upload_chunks`), while massive `200+ MB` CAD/alignment drawings (`Plan & Profile` `355.75 MB`, `Road Furniture` `280.37 MB`) remain intended for the local `./scripts/run_dev.sh` runner.

## 5. Future Development
- Benchmark and tune header/prose extractors across full official NHAI DPR + Schedule B + GAD + BOQ packages.
- Add verified IRC:SP:73 / IRC:SP:84 / IRC:SP:87 / MoRTH rule packs with exact clause citations and applicability filters.
- Add Vercel Blob / chunked upload support for DPR volumes exceeding `4.5 MB`.
