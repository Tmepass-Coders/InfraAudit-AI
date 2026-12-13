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
| `CORE-001` | Core | Cross-document width consistency for the same dimension, side, stage and aggregation (`tol = 0.05 m`) | `Critical` if diff > `0.5 m`, else `Major` |
| `CORE-002` | Core | Cross-document span consistency, including proposed Schedule-to-BOQ spans (`tol = 0.05 m`) | `Critical` if diff > `1.0 m`, else `Major` |
| `CORE-003` | Core | Structure present in DPR/GAD but missing in Schedule (or vice versa) | `Major` |
| `CORE-004` | Core | Duplicate structure entry within the same document | `Minor` |
| `CORE-005` | Core | Uncertain or incomplete extracted parameters flagged for review | `Advisory` |
| `CORE-006` | Core | Chainage offset across documents for matched Structure ID (`tol = 5.0 m`) | `Critical` if offset > `50.0 m`, else `Major` |
| `CORE-007` | Core | Structure classification mismatch across documents | `Major` |
| `CORE-008` | Core | Reported structure counts differ between DPR and Technical Schedule summaries | `Advisory` |
| `NEXT-001` | Next | BOQ line item arithmetic (`Quantity × Rate` vs `Stated Amount`, `tol = INR 1.0`) | `Major` |
| `NEXT-002` | Next | BOQ section subtotal & grand total vs applicable line items (`tol = INR 1.0`, no subtotal double-counting) | `Critical` (or `Advisory` for ambiguous/inclusive scope) |
| `NEXT-003` | Next | Document revision mismatch across uploaded files | `Minor` |
| `ADV-IRC-001` | Advanced | IRC/MoRTH geometric standard check | Disabled (`clause_verified: false`) until verified |

## 3. Verification and performance

### Synthetic fixture and browser demonstration

- **24 backend tests passed.** Regressions cover source-labeled width comparison, schedule and workbook span evidence, reported count advisories, failure rollback and retry, review history, and legacy SQLite schema upgrades.
- **Next.js production build passed.** In a fresh local Chrome profile, the synthetic demo completed sign-in, three highlighted source previews, an officer decision, and PDF export.
- **Synthetic benchmark:** Six of six expected facts matched and all six expected rule categories appeared. This constructed fixture verifies the end-to-end workflow.

### Official NH-753B package

| Run | Scope | Time | Peak RSS | Findings |
|---|---|---:|---:|---:|
| Core package | 4 files, 162 PDF pages, 74 workbook sheets | 26.99 s | 618.6 MiB | 270 |
| Extended package | 5 files, 245 PDF pages, 74 workbook sheets, including an 83-page 355.75 MiB alignment drawing | 55.22 s | 1,584.1 MiB | 329 |

All documents in both runs completed processing. The core package produced 514 facts, including 237 proposed-structure entries from the workbook and 19 reported summary counts, plus 2,447 BOQ arithmetic rows. Processing used SQLite, with Ollama disabled. Peak resident memory was measured in a subprocess.

The core audit no longer reports the five Critical comparisons between footpath and carriageway width. It reports three Schedule-to-BOQ span differences with PDF-page and workbook-cell evidence. One example is 14 m versus 13 m at the same minor bridge chainage. Four structure-count advisories cite both summaries and request a coverage check. Count differences can reflect whether retained structures are included.

### Frozen 42-case evaluation

The cases cover one highway package. Twenty are development cases and 22 are held out. Thirty-three labels were checked against the source and nine remain provisional. Precision and recall apply to the subset that expects a finding or its absence. The case pass rate also includes extraction and normalization checks. The frozen scoring retains its original expected rule IDs, so the new count advisories are reported separately.

| Metric | Baseline | Previous tuning | Submission run |
|---|---:|---:|---:|
| All cases passed | 12/42 | 34/42 | 36/42 |
| Held-out cases passed | 7/22 | 17/22 | 18/22 |
| Held-out finding precision | 0/7 | 2/3 | 2/2 |
| Held-out finding recall | 0/6 | 2/6 | 2/6 |
| Overall finding precision | 3/18 | 6/7 | 7/7 |
| Overall finding recall | 3/13 | 6/13 | 7/13 |

The submission run recovered one expected proposed span finding and removed the false positive on the held-out safety-barrier tables. The evaluation results and source-backed examples are included in the authorized local submission archive.

## 4. Operational limits and next steps

- **Coverage and accuracy.** Fine-grained real-world accuracy requires independent labels across multiple corridors. On the held-out sample, four expected findings were missed under the original rubric. Candidate cases include chainage offsets at the current 5 m tolerance, unmatched workbook or drawing scope, and dimensions with different meanings. A domain engineer should confirm the nine provisional labels before they guide policy changes.
- **Width and span scope.** Width findings require the same dimension, side, stage and aggregation in distinct documents. A generic width stays visible in the extraction view. The workbook span rule requires explicit proposed spans, the same structure type, and an exact normalized chainage. Ambiguous count comparisons are advisories.
- **Deployment and recovery.** Hosted uploads switch to 1 MiB chunks and retry transient errors, with a 25 MB document cap. The local runner handles larger documents. A failed document rolls back its partial records while the remaining documents process. The regression suite checks a successful retry. Project processing runs in one request.
- **Scans and standards.** The app flags raster pages that need OCR. Scanned drawings require local OCR setup and verification. The IRC/MoRTH clause pack remains disabled pending verified edition, clause and applicability.
