# InfraAudit-AI

AI-assisted engineering review assistant for **NHAI Detailed Project Report (DPR)** validation, cross-document consistency checking, BOQ arithmetic verification, and evidence-backed audit reporting (NHAI Innovation Hackathon 8.0).

- **Live Deployment:** https://infraaudit-ai.vercel.app
- **Demo Officer Login:** Officer ID `NHAI-OFF-001` | Password `nhai-demo-2026` (or click **Fill Demo Credentials** on `/login`)

> **Engineering Review Assistant (Not Auto-Approval):** InfraAudit-AI assists NHAI reviewing officers rather than acting as a general-purpose chatbot or automated approval system. Every finding links directly to its source document, page or spreadsheet cell reference, raw vs. normalized values, and extracted snippet, and starts in `pending_review` status for human decision.

---

## Live Portal Screenshots (Synthetic NH-48 Demo)

| NHAI Officer Sign-In (`/login`) | Project Overview Dashboard |
|---|---|
| ![NHAI Officer Sign-In](docs/images/01-officer-login.png) | ![Project Dashboard](docs/images/02-dashboard.png) |

**Validation & Traceable PDF Evidence Workbench (`CORE-001` Side-by-Side Previews):**

![Validation Findings and Side-by-Side Highlighted PDF Previews](docs/images/03-findings-evidence.png)

---

## Repository Structure

```text
InfraAudit-AI/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI REST API, Officer Auth & PDF/PNG serving
│   │   ├── config.py                # Paths, tolerances, /tmp Vercel fallback & Ollama settings
│   │   ├── db.py                    # Dual-mode SQLite (local) / Neon Postgres (Vercel) + blob hydration
│   │   ├── models.py                # Pydantic request/response schemas
│   │   ├── parsers/
│   │   │   ├── pdf_parser.py        # PyMuPDF text/coordinates + pdfplumber tables
│   │   │   ├── drawing_parser.py    # GAD drawing parser + title-block revision detection + OCR hook
│   │   │   ├── boq_parser.py        # openpyxl Excel BOQ parser
│   │   │   └── ocr_helper.py        # Optional local Tesseract / PaddleOCR detection
│   │   └── services/
│   │       ├── auth.py              # Salted PBKDF2-SHA256 officer accounts & session management
│   │       ├── normalizer.py        # Chainage (12+450 / Km 12.450), units (mm/cm/m/km), structure IDs
│   │       ├── extractor.py         # Deterministic table/text extraction + facility filter + Ollama hook
│   │       ├── validator.py         # Deterministic cross-document, BOQ, & revision checks
│   │       ├── exporter.py          # ReportLab PDF audit report generator (with officer attribution)
│   │       └── synthetic_demo.py    # On-demand synthetic NH-48 DPR/Schedule/GAD/BOQ generator
│   ├── tests/
│   │   └── test_pipeline.py         # Pytest suite (14 tests: normalizers, auth/cookie, chunked uploads, E2E, rules, CAD fallback, BOQ, Schedule C)
│   ├── requirements.txt             # Production dependencies (Vercel + local)
│   └── requirements-dev.txt         # Local dev/test dependencies (includes pytest)
├── frontend/
│   ├── src/
│   │   ├── app/login/page.tsx       # NHAI Officer Sign-In & Registration portal (Rajmargyatra-inspired UI)
│   │   ├── app/page.tsx             # Protected DPR Workbench (Dashboard, Upload, Extraction & BOQ, Evidence, Export)
│   │   ├── app/icon.svg             # App favicon
│   │   ├── components/PortalChrome.tsx # Shared Gov header, highway signboards, and gantry footer
│   │   └── lib/api.ts               # Typed FastAPI client (Bearer + HttpOnly cookie auth; zero URL token leaks)
│   └── package.json
├── rules/
│   └── validation_rules.json        # Versioned deterministic rule definitions
├── fixtures/
│   └── synthetic/                   # Synthetic DPR/Schedule/GAD/BOQ, ground_truth.json & sample outputs
├── scripts/
│   ├── generate_fixtures.py         # Generates synthetic test fixtures
│   ├── evaluate_prototype.py        # Benchmarks extraction & validation on ground truth
│   ├── setup.sh                     # Reproducible local setup script
│   └── run_dev.sh                   # Starts FastAPI (:8000) and Next.js (:3000)
├── docs/
│   ├── images/                      # Live UI screenshots (captured on synthetic NH-48 demo)
│   ├── CONCEPT_NOTE.md              # Deliverable 1: Hackathon concept note
│   ├── TECHNICAL_DOCS.md            # Deliverable 4: Architecture, rules, benchmark & limitations
│   └── SUBMISSION_CHECKLIST.md      # Pre-submission checklist for all 5 deliverables
├── vercel.json                      # Vercel Services (Beta) routing: /api/* -> backend, /* -> frontend
└── .gitignore                       # Keeps restricted NHAI samples, DBs, .vercel, and caches out of Git
```

---

## Validation Workflow & Implemented Rules

1. **Officer Sign-In (`/login`):** NHAI officers sign in with salted PBKDF2-SHA256 credentials (or register a local reviewer account). All finding decisions (`accepted`, `rejected`, `needs_investigation`) record the reviewing officer's name and Officer ID.
2. **Upload & Classify:** Group documents per highway project as `dpr_report`, `technical_schedule`, `gad_drawing`, or `boq` (with optional revision tags).
3. **Parse & Extract:**
   - Digital PDFs via `PyMuPDF` (text + bounding boxes) and `pdfplumber` (tables), automatically skipping non-structure road-marking, signage, lighting, and tree-plantation tables (verified on NHAI `Schedule C`).
   - Excel BOQs via `openpyxl` (cell references, quantities, rates, stated amounts).
   - GAD drawings via vector text + title-block revision detection, with optional local OCR fallback (`tesseract` / `paddleocr`) if installed.
   - Optional local LLM fallback via **Ollama** (`qwen2.5:3b`) only on unparsed pages, with strict JSON schema and source-substring verification so ungrounded values are discarded.
4. **Normalize:** Canonicalizes chainages (`12+450`, `Km 12.450`, `CH 14+200`), converts dimensions (`7500 mm` → `7.5 m`, `2 x 4.0 m` → `8.0 m`), and normalizes structure types (`MNB` → `minor_bridge`, `RCC Box Culvert` → `box_culvert`).
5. **Validate (`rules/validation_rules.json`):**
   - `CORE-001` — Cross-document width consistency (`Major` / `Critical`)
   - `CORE-002` — Cross-document span consistency (`Major` / `Critical`)
   - `CORE-003` — Missing structure across uploaded core documents (`Major`)
   - `CORE-004` — Duplicate structure entry within the same document (`Minor`)
   - `CORE-005` — Uncertain or incomplete extracted parameters (`Advisory`)
   - `CORE-006` — Cross-document chainage consistency (`Major` / `Critical`)
   - `CORE-007` — Cross-document structure type consistency (`Major`)
   - `NEXT-001` — BOQ line-item arithmetic (`Quantity × Rate = Amount`, `Major`)
   - `NEXT-002` — BOQ sheet/grand total arithmetic (`Critical`)
   - `NEXT-003` — Document revision mismatch across project files (`Minor`)
   - `ADV-IRC-001` — Disabled by default (`clause_verified: false`) until IRC/MoRTH source, edition, clause, and applicability are verified.
6. **Review & Export:** Inspect extracted structure parameters and parsed BOQ rows, correct values and revalidate, filter discrepancies by severity/category/status/structure, inspect side-by-side highlighted PDF page previews, record officer decisions, and export a structured **ReportLab** audit PDF or JSON bundle. Or click **Load Synthetic Demo** in the header to test the full pipeline in one click.

---

## Tested Versions & Hardware Baseline

- **OS & Hardware:** Linux, 16 GB RAM, NVIDIA GeForce RTX 2050 (4 GB VRAM)
- **Runtimes:** Python `3.12.3`, Node.js `v22.23.5`, npm `10.9.9`
- **Backend Packages:** `fastapi==0.166.0`, `uvicorn==0.56.0`, `pydantic==2.14.4`, `pymupdf>=1.24.0,<2.0` (bundled `1.28.2` on Vercel; `2.2` locally), `pdfplumber==0.11.11`, `openpyxl==3.1.5`, `reportlab==5.1.3`, `psycopg[binary]>=3.2.0`, `pytest==9.2.0`
- **Frontend Packages:** `next==15.5.29`, `react==19.3.1`
- **Deployment:** Vercel Services (Beta) + Neon Postgres (`free_v3`)
- **Optional Local AI:** Ollama with `qwen2.5:3b` (`ollama pull qwen2.5:3b`); deterministic extraction and validation work fully offline without Ollama.
- **Estimated Additional Cost:** INR 0 (runs 100% locally or on Vercel/Neon free tiers).

---

## Setup & Startup

### 1. Install Dependencies & Generate Synthetic Fixtures
```bash
chmod +x scripts/setup.sh scripts/run_dev.sh
./scripts/setup.sh
```

*(Optional)* If using local Ollama extraction fallback:
```bash
ollama pull qwen2.5:3b
```

### 2. Run Automated Tests & Frontend Build Check
```bash
# Backend unit + end-to-end API pipeline tests
.venv/bin/pytest -v backend/tests/test_pipeline.py

# Synthetic ground-truth evaluation benchmark + sample audit export
.venv/bin/python scripts/evaluate_prototype.py

# Frontend TypeScript + Next.js production build check
cd frontend && npm run build
```

### Verified Local & Production Results
- **Pytest (`backend/tests/test_pipeline.py`):** `13 passed` (`test_normalizers`, `test_officer_auth_flow`, `test_end_to_end_pipeline`, `test_demo_loader`, `test_chainage_and_type_mismatch_rules`, `test_non_structure_facility_tables_ignored`, `test_odd_chainage_and_unit_edge_cases`, `test_multipage_table_extraction`, `test_raster_pdf_emits_explicit_ocr_warning`, `test_auth_cookie_bearer_and_rejects_query_token`, `test_revision_mismatch_flag`, `test_pdf_parser_falls_back_when_pdfplumber_fails`, `test_boq_parser_skips_column_index_subheader_and_dimension_totals`)
- **Synthetic Benchmark (`scripts/evaluate_prototype.py`):** `40.9 ms` end-to-end processing, `6/6` ground-truth fact matches (`fact_recall: 1.0`), `discrepancy_precision: 1.0`, `discrepancy_recall: 1.0` across `6` findings
- **Local Official NHAI Sample Package Run (`NH-753B`, gitignored local artifacts only):** Processed `Draft DPR (Main Report)-R1.pdf` (`77` pp., `160` facts), `Schedule B` (`61` pp., `391` facts), `Schedule C` (`24` pp., `2` facts), and `Cost Estimate - Road works (R4).xlsx` (`74` sheets, `2,447` BOQ rows) in **`22.86 s`**, generating `1,007` findings (`24` Critical, `388` Major, `42` Minor, `553` Advisory; PDF report saved locally under gitignored `data/exports/`). CAD-exported `NH 753B TCS -02-09-2026.pdf` (`20` pp.) also parses safely via `pymupdf` fallback without `PdfminerException` crash.
- **Frontend Production Build (`frontend/`):** `next build` (`Next.js 15.5.29`) compiled and type-checked cleanly
- **Live Vercel Production (`https://infraaudit-ai.vercel.app`):** Verified in fresh incognito headless Chrome + API E2E checks: officer login (`NHAI-OFF-001` setting `HttpOnly` cookie), `?token=` URL rejection (`401`), synthetic demo processing, all 3 `CORE-001` highlighted PNG page previews (`image/png` via authenticated blob fetch with `0` tokens in URLs), officer review attribution, ReportLab PDF export, and `0` runtime error logs (`vercel logs`)

### 3. Run the Application Locally
```bash
./scripts/run_dev.sh
```
- **Frontend UI:** `http://localhost:3000` (redirects to `/login` when signed out)
- **FastAPI Backend & Docs:** `http://127.0.0.1:8000` (`http://127.0.0.1:8000/docs`)

### Key API Endpoints
| Method & Path | Purpose |
|---|---|
| `GET /api/health`, `GET /api/rules` | Check backend/Ollama/OCR status and rules manifest (`v1.0.0`) |
| `POST /api/auth/login`, `POST /api/auth/register`, `GET /api/auth/me`, `POST /api/auth/logout` | Officer sign-in, registration, session verification, and sign-out |
| `POST /api/demo/load` | Create and process a ready-to-inspect synthetic demo project |
| `POST /api/projects`, `GET /api/projects`, `DELETE /api/projects/{id}` | Create, list, and delete DPR validation projects |
| `POST /api/projects/{id}/documents`, `DELETE /api/projects/{id}/documents/{doc_id}` | Upload/classify or remove DPR, Schedule, GAD, and BOQ files |
| `POST /api/projects/{id}/process` | Run parsing, normalization, and validation rules |
| `GET /api/projects/{id}/facts`, `PATCH /api/facts/{fact_id}` | Inspect and correct extracted structure parameters |
| `GET /api/projects/{id}/boq` | Inspect parsed Excel BOQ line items and arithmetic mismatches |
| `POST /api/projects/{id}/revalidate` | Re-run deterministic rules after fact edits |
| `GET /api/projects/{id}/findings`, `PATCH /api/findings/{finding_id}/review` | Filter findings and record officer decisions with attribution |
| `GET /api/projects/{id}/documents/{doc_id}/pages/{page_number}/preview` | Render source PDF page PNG with bounding-box/snippet highlights |
| `GET /api/projects/{id}/export?format=pdf\|json` | Export ReportLab audit PDF or JSON summary |

---

## Privacy & Sample Data Notice

NHAI restricts official hackathon sample DPR documents to hackathon use only. **Do not** commit restricted NHAI documents, real extracted reports, `.env` files, `.vercel/`, `node_modules/`, `.venv/`, model weights, or local SQLite databases to GitHub or include them in public screenshots/demos. `.gitignore` enforces these exclusions; place any authorized local sample files inside an ignored directory such as `data/nhai_samples/` and use `fixtures/synthetic/` for repository tests and demos.
