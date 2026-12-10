# InfraAudit-AI — Technical Documentation

## 1. System Architecture
```text
Next.js UI (:3000)
   │  REST + Multipart Upload + Highlighted PNG Page Previews
   ▼
FastAPI Backend (:8000)
   ├── Parsers: PyMuPDF (text + bbox), pdfplumber (tables), openpyxl (BOQ), Drawing/OCR hook
   ├── Normalizer: Chainage (12+450 / Km 12.450), Length (mm/cm/m/km, NxL), Structure IDs/Types
   ├── Extractor: Deterministic table/line extraction + optional Ollama (qwen2.5:3b) verification
   ├── Validator: Versioned deterministic rules (rules/validation_rules.json)
   ├── Storage: SQLite (projects, documents, extracted_facts, boq_items, findings)
   └── Exporter: ReportLab Audit PDF + JSON bundle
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

## 3. Performance & Synthetic Benchmark Results
Evaluated via `scripts/evaluate_prototype.py` against `fixtures/synthetic/ground_truth.json` (`synthetic_nh48_v1`: 4 documents — DPR Report PDF, Technical Schedule PDF, GAD Drawing PDF, and Excel BOQ):
- **End-to-end parse + extract + validate time:** `48.32 ms` (deterministic path, Ollama disabled)
- **Expected ground-truth structure facts:** `6` | **Exact matches:** `6` (**Fact Recall = `1.0`**)
- **Expected discrepancy rule classes:** `6` (`CORE-001`, `CORE-003`, `CORE-004`, `NEXT-001`, `NEXT-002`, `NEXT-003`)
- **Detected discrepancy rule classes:** `6` (**Precision = `1.0`**, **Recall = `1.0`**)
- **Automated Pytest suite (`backend/tests/test_pipeline.py`):** All unit & API integration tests passing (normalizers, end-to-end upload/process/review/edit/revalidate/export, highlighted PNG preview, and chainage/type mismatch rules).

> Note: Benchmark numbers above reflect the **synthetic** NH-48 fixture set only. Performance on official multi-thousand-page NHAI DPR samples must be measured separately once real sample documents are evaluated.

## 4. Honest Limitations
1. **Real NHAI Sample Validation Pending:** Official sample DPR files from the Hackathon Google Drive folder have not yet been benchmarked locally; table header aliases and prose patterns may need expansion for specific consultant formats.
2. **Scanned Pages & Handwritten/Raster CAD Drawings:** Current environment does not have `tesseract` or `ollama` installed; raster-only PDFs without embedded text require installing Tesseract/PaddleOCR and/or a local vision model.
3. **IRC/MoRTH Clause Rules:** `ADV-IRC-001` is intentionally disabled until exact NHAI/IRC edition, clause numbers, and highway-class applicability conditions are curated and verified by a domain engineer.
4. **BOQ-to-Structure Cost Cross-Linking:** Current BOQ rules verify arithmetic (`Qty × Rate` and totals); linking specific BOQ concrete/steel quantities back to structural dimensions in GADs is planned for the next iteration.

## 5. Future Development
- Tune extraction patterns and OCR/vision pipeline against the official NHAI sample DPR dataset (`data/nhai_samples/`).
- Add verified IRC:SP:73 / IRC:SP:84 / IRC:SP:87 / MoRTH rule packs with exact clause citations and applicability filters (lane configuration, terrain, design speed).
- Support multi-page batch streaming and background job progress for thousand-page DPR volumes.
