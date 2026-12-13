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
│   │   └── test_pipeline.py         # API pipeline, extraction, review history, and recovery tests
│   ├── requirements.txt             # Production dependencies (Vercel + local)
│   └── requirements-dev.txt         # Local dev/test dependencies (includes pytest)
├── frontend/
│   ├── src/
│   │   ├── app/login/page.tsx       # Direct /login route rendering LandingPortal
│   │   ├── app/page.tsx             # Root landing page (when signed out) & Protected DPR Workbench (when signed in)
│   │   ├── app/icon.svg             # App favicon
│   │   ├── components/LandingPortal.tsx # Rajmargyatra-inspired NHAI landing page & officer sign-in portal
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
   - `CORE-001` — Cross-document width consistency for the same dimension, side, stage, and aggregation (`Major` / `Critical`)
   - `CORE-002` — Cross-document span consistency, including explicitly proposed Schedule-to-BOQ spans at the same chainage and structure type (`Major` / `Critical`)
   - `CORE-003` — Missing structure across uploaded core documents (`Major`)
   - `CORE-004` — Duplicate structure entry within the same document (`Minor`)
   - `CORE-005` — Uncertain or incomplete extracted parameters (`Advisory`)
   - `CORE-006` — Cross-document chainage consistency (`Major` / `Critical`)
   - `CORE-007` — Cross-document structure type consistency (`Major`)
   - `CORE-008` — Differences between published DPR and Technical Schedule structure counts (`Advisory`)
   - `NEXT-001` — BOQ line-item arithmetic (`Quantity × Rate = Amount`, `Major`)
   - `NEXT-002` — BOQ section subtotal & grand total verification without double-counting subtotals (`Critical`, or `Advisory` when scope is ambiguous/inclusive)
   - `NEXT-003` — Document revision mismatch across project files (`Minor`)
   - `ADV-IRC-001` — Disabled by default (`clause_verified: false`) until IRC/MoRTH source, edition, clause, and applicability are verified.
6. **Review, Audit History & Export:** Inspect extracted structure parameters and parsed BOQ rows, correct values and revalidate (preserving unchanged officer decisions while archiving altered findings into `finding_review_history`), filter discrepancies by severity/category/status/structure, inspect side-by-side highlighted PDF page previews, record officer decisions, and export a structured **ReportLab** audit PDF or JSON bundle. Or click **Load Synthetic Demo** in the header to test the full pipeline in one click.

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

### Verified results

- **Regression and demo:** 24 backend tests passed, the Next.js production build passed, and a fresh local Chrome session completed sign-in, demo processing, three highlighted previews, officer review and PDF download.
- **Synthetic benchmark:** 6 of 6 expected facts and all 6 expected rule categories matched the constructed fixture.
- **NH-753B benchmark:** The four-file official sample contains 162 PDF pages and 74 workbook sheets. It completed in 26.99 s with 618.6 MiB peak RSS, generating 270 findings. The fixed 42-case evaluation passed 36 cases overall and 18 of 22 held-out cases. On the held-out finding subset, the tool detected 2 of 6 expected findings and generated zero false positives. Nine labels remain provisional.
- **Scope and limits:** The updated run eliminated the five incomparable Critical width flags. It added evidence-backed proposed-span checks between schedules and BOQ inventory and advisory summary-count comparisons. Hosted uploads are capped at 25 MB. The local runner processed a 355.75 MiB alignment drawing as part of an extended package.

See the [technical documentation](docs/TECHNICAL_DOCS.md) for the evaluation method, resource measurements, and scope of the findings.

### 3. Run the Application Locally
```bash
./scripts/run_dev.sh
```
- **Frontend UI:** `http://localhost:3000` (opens the landing page directly when signed out; switches straight into the workbench upon sign-in)
- **FastAPI Backend & Docs:** `http://127.0.0.1:8000` (`http://127.0.0.1:8000/docs`)

### Key API Endpoints
| Method & Path | Purpose |
|---|---|
| `GET /api/health`, `GET /api/rules` | Check backend/Ollama/OCR status and rules manifest (`v1.1.0`) |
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
