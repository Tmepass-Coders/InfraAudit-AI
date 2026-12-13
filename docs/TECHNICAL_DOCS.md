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
   ├── Validator: Versioned deterministic rules (rules/validation_rules.json; section/grand BOQ scoping)
   ├── Storage: Dual-mode — SQLite locally, Neon Postgres (advisory-lock DDL, blobs, chunks, finding_review_history)
   └── Exporter: ReportLab Audit PDF (with officer attribution & audit history) + JSON bundle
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
| `NEXT-002` | Next | BOQ section subtotal & grand total vs applicable line items (`tol = INR 1.0`, no subtotal double-counting) | `Critical` (or `Advisory` for ambiguous/inclusive scope) |
| `NEXT-003` | Next | Document revision mismatch across uploaded files | `Minor` |
| `ADV-IRC-001` | Advanced | IRC/MoRTH geometric standard check | Disabled (`clause_verified: false`) until verified |

## 3. Performance, Benchmarks & Sample Observations

### 3A. Synthetic Benchmark (Isolated Toy Fixture)
Evaluated via `scripts/evaluate_prototype.py` against `fixtures/synthetic/ground_truth.json` (`synthetic_nh48_v1`: 4 synthetic files — DPR PDF, Schedule PDF, GAD PDF, and Excel BOQ):
- **End-to-end parse + extract + validate time:** `~40–45 ms` (deterministic path, Ollama disabled)
- **Ground-truth fact & finding metrics:** `6/6` structure facts (`Fact Recall = 1.0`), `6/6` discrepancy rule classes (`Precision = 1.0`, `Recall = 1.0`)
- **Automated Pytest suite (`backend/tests/test_pipeline.py`):** **20 passed** — normalizers & odd chainages, officer auth + `HttpOnly` cookie & `?token=` rejection, E2E pipeline, demo loader, chainage/type/revision mismatch rules, multipage & split `Nos x Span` table extraction, raster/scanned PDF explicit warning, Schedule C facility filter, CAD `PyMuPDF` fallback, BOQ column-index / dimension-total filtering, **2-section BOQ subtotal + non-double-counted grand total + ambiguous `Advisory` scope**, **transactional officer review preservation & `finding_review_history` on revalidation (with SQLite/Postgres legacy migration checks)**, **corrupt/unsupported document isolation**, and **chunked upload retry idempotency + `VERCEL=1` `25 MB` HTTP `413` enforcement**.

> **Important:** Synthetic benchmark `1.0` precision/recall applies only to the repository's constructed fixture. Real-sample performance is measured separately below.

### 3B. Official NH-753B Source-Grounded Evaluation (Dev vs. Held-Out, Git-Ignored)
Evaluated locally against a frozen `42`-case source-grounded benchmark built from official `NH-753B` documents (`20 dev` / `22 held_out`; `35` independent source inspection + `7` tool-output inspection; `33` source-verified + `9` marked `provisional_needs_engineer` pending domain-engineer confirmation; `data/nhai_samples/eval/` git-ignored):

| Metric / Slice | Baseline (Pre-Tuning) | Post-Tuning (General Rules Only) |
|---|---:|---:|
| Package runtime (`162` PDF pp., `74` Excel sheets) | `25.17 s` | `26.31 s` (`23.28 s` / `607.5 MB` peak RSS in isolated benchmark) |
| Extracted facts / Total findings | `553` facts / `1,005` findings | `279` facts / `275` findings (`CORE-005`: `553 → 61`, `CORE-003`: `388 → 189`) |
| Overall case pass rate (`42` cases) | `12 / 42` (`28.6%`) | `34 / 42` (`81.0%`) |
| Dev split pass rate (`20` cases) | `5 / 20` (`25.0%`) | `17 / 20` (`85.0%`) |
| Held-out split pass rate (`22` cases) | `7 / 22` (`31.8%`) | `17 / 22` (`77.3%`) |
| Finding-level Precision / Recall (All `42`) | `P = 0.167`, `R = 0.231` (`TP=3, FP=15, FN=10, TN=8`) | `P = 0.857`, `R = 0.462` (`TP=6, FP=1, FN=7, TN=23`) |
| Finding-level Precision / Recall (Held-Out `22`) | `P = 0.000`, `R = 0.000` (`TP=0, FP=7, FN=6, TN=6`) | `P = 0.667`, `R = 0.333` (`TP=2, FP=1, FN=4, TN=12`) |

- **Category pass rates (Post-Tuning):** `correct_match`: `8/8`, `missing_entry`: `8/8`, `unit_conversion`: `5/5`, `boq_arithmetic`: `5/5`, `ambiguous_record`: `7/8`, `real_mismatch`: `1/8`.
- **Unresolved / Missed (`8` failed cases after tuning):**
  - `1` held-out false positive (`NH-31`): `21` non-structure rows leaked from an un-excluded safety-barrier chapter section.
  - `7` missed mismatches (`NH-09`, `NH-11`, `NH-12`, `NH-13`, `NH-14`, `NH-15`, `NH-16` — all marked `provisional_needs_engineer`): `2` exact `5.0 m` chainage-offset boundary cases (at tolerance limit), `3` Schedule-to-BOQ `Bridge` sheet dimension comparisons (out of current PDF-structure extractor scope), and `2` chapter summary-table total count comparisons.

### 3C. Local Scale, Failure Isolation & Live Vercel Deployment Verification
- **Local Scale Benchmarks (`resource.getrusage` max RSS):**
  - Core `4`-file `NH-753B` package (`10.03 MB`, `162` PDF pp., `74` Excel sheets): **`23.28 s`**, peak RSS **`607.5 MB`**, `0` skipped OCR pages.
  - `NH 753B - Pavement Design Report.pdf` (`6.64 MB`, `133` PDF pp.): **`18.25 s`**, peak RSS **`1,209.5 MB`**, `1` OCR-candidate page flagged, `54` facts.
  - `NH 753B TCS -02-09-2026.pdf` (`4.64 MB`, `20` CAD vector pp.): **`35.86 s`** (`PyMuPDF` fallback), `1` OCR-candidate page flagged, `0` structure facts.
  - `NH 753B - Plan & Profile.pdf` (`355.75 MB`, `83` vector CAD pp.): **`27.83 s`** in an isolated subprocess, peak RSS **`1,529.7 MB`**, `1` OCR-candidate page flagged, `114` facts (proves local streaming/PyMuPDF capability on multi-hundred-MB alignment drawings far beyond serverless RAM/body limits).
- **Failure Isolation Verified Locally & on Live Vercel:** Uploading a corrupt PDF alongside an unsupported `.kmz` file and a valid Schedule PDF cleanly marks the corrupt PDF `failed`, marks `.kmz` `unsupported_format`, emits explicit `CORE-005` warnings for both, and completes validation on the valid PDF without aborting the package.
- **Live Vercel Production Deployment (`https://infraaudit-ai.vercel.app`):**
  - Verified against Neon Postgres in incognito Chrome + API E2E checks: officer auth (`HttpOnly` cookie), `?token=` rejection (`401`), synthetic demo load, highlighted PNG previews (`0` tokens in URLs), **edit + revalidation preserving unchanged officer reviews while recording `superseded_by_revalidation` in `finding_review_history`**, corrupt/unsupported document isolation, **browser `1 MB` chunked upload (`3.6 MB` in `4` parts) with simulated `HTTP 503` automatic retry (`(retry 1)`) recovery**, ReportLab PDF export, and `0` deployment error logs via `vercel logs`.

## 4. Honest Limitations
1. **Scoped Real-World Gaps (`81.0%` Case Accuracy / `9` Provisional Cases):** Nine benchmark labels remain `provisional_needs_engineer` until verified by an NHAI highway engineer; cross-checking narrative PDF structures against Excel `Bridge` cost sheets, summary table structure totals, and exact `5.0 m` boundary tolerances remain open recall gaps (`Recall = 0.462` overall, `0.333` held-out), alongside `1` safety-barrier table leak (`21` rows).
2. **Scanned Pages & Handwritten/Raster CAD Drawings:** Neither the local PoC environment nor Vercel Serverless bundles `tesseract` or `ollama`; raster-only pages are explicitly surfaced in the UI (`Raster / OCR needed`) and logged as `CORE-005` extraction warnings instead of silently skipped.
3. **IRC/MoRTH Clause Rules:** `ADV-IRC-001` remains intentionally disabled (`clause_verified: false`) until exact IRC/MoRTH editions, clauses, and applicability conditions are verified by a domain engineer.
4. **Hosted Size Cap vs. Local Execution:** Vercel Serverless caps single request bodies at `4.5 MB` (client switches at `3.5 MB` to `1 MB` chunked parts with up to `3` automatic retries per chunk and `30 s` request timeout) and enforces a hard `25 MB` hosted file limit (`HTTP 413`). Initial `2 MB` chunk probes over WAN stalled against Neon Postgres (`HeadersTimeoutError` / `30 s` abort), so chunk size was tuned to `1 MB` (`2.3–3.9 s` per chunk live). Multi-hundred-MB CAD drawings (`355.75 MB` Plan & Profile) require the local `./scripts/run_dev.sh` runner.

## 5. Future Development
- Add structural table vs. Excel `Bridge` sheet dimension cross-checks and chapter count reconciliation after NHAI domain-engineer confirmation of the `9` provisional labels.
- Add verified IRC:SP:73 / IRC:SP:84 / IRC:SP:87 / MoRTH rule packs with exact clause citations and applicability filters.
- Optional direct-to-object-storage presigned uploads (e.g., Vercel Blob) if >`25 MB` hosted uploads are needed beyond the local runner.
