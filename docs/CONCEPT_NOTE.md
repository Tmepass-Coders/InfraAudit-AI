# InfraAudit-AI — Concept Note
**NHAI Innovation Hackathon 8.0 | AI-Powered Highway DPR Validator**

- **Live Prototype:** https://infraaudit-ai.vercel.app
- **Demo Officer Login:** Officer ID `NHAI-OFF-001` | Password `nhai-demo-2026` (one-click *Fill Demo Credentials* on `/login`, plus self-service *Register Officer*)

## 1. Problem Statement
Detailed Project Reports (DPRs) for National Highway projects span thousands of pages across narrative design chapters, Technical Schedules, General Arrangement Drawings (GADs), and Bills of Quantities (BOQs). Manual review is largely sample-based, making cross-document mismatches in chainages, structure dimensions, omitted structures, revision drift, and BOQ arithmetic errors easy to miss until execution.

## 2. Proposed Solution
**InfraAudit-AI** is an evidence-backed **engineering review assistant**—not a general-purpose chatbot and not an automated approval system. Modeled on the NHAI portal design language (`rajmargyatra.nhai.gov.in`), an authenticated NHAI reviewing officer uploads project documents, runs structured extraction and deterministic cross-document checks, inspects every discrepancy side-by-side against highlighted source pages and spreadsheet cells, and records an attributed officer decision (`accepted`, `rejected`, or `needs_investigation`) before exporting a structured Audit Report PDF.

## 3. Methodology
1. **Officer Authentication & Attribution:** Local salted PBKDF2-SHA256 officer login (`/login`) issues session tokens and attributes every finding decision (`reviewed_by`) in the audit log and exported PDF.
2. **Classify & Ingest:** Documents are categorized per project (`dpr_report`, `technical_schedule`, `gad_drawing`, `boq`) with optional revision tags.
3. **Deterministic-First Extraction + Guarded Local AI:**
   - Digital PDFs and tables are parsed deterministically using `PyMuPDF` (text + bounding boxes) and `pdfplumber` (tables), with filters ignoring non-structure road-marking/signage/plantation tables (e.g., Schedule C facility tables).
   - Excel BOQs are parsed cell-by-cell using `openpyxl`.
   - GAD drawings extract title-block metadata (`Drawing No`, `Rev`, `Scale`, `Units`) and explicit dimensions, with optional local OCR (`tesseract`/`paddleocr`) for scanned pages.
   - Optional local LLM inference via Ollama (`qwen2.5:3b`) runs only on unparsed prose pages under a strict JSON schema, and every LLM-extracted item is verified against the source text before acceptance.
4. **Canonical Normalization:** Converts heterogeneous engineering notations (`7500 mm` → `7.5 m`, `2 x 4.0 m` → `8.0 m`, `Km 12.450` / `12+450` → `12450.0 m`) while preserving original raw strings, revisions, and source coordinates.
5. **Deterministic Validation Engine:** Matches physical structures across documents by `Structure ID` or `(structure_type, chainage)` within tolerance. It compares like-for-like widths, checks explicitly proposed spans against structured BOQ inventory rows, flags differences in published structure counts for scope review, and verifies section-scoped BOQ totals. Verified clause metadata is required for the disabled IRC/MoRTH check.
6. **Officer-in-the-Loop Review, Audit History & Export:** Surfaces every finding with severity (`Critical`, `Major`, `Minor`, `Advisory`), highlighted PDF page previews, and suggested compliance actions; preserves unchanged officer decisions across revalidations while archiving superseded decisions in `finding_review_history` before exporting a formal ReportLab PDF or JSON audit bundle.

## 4. Technology Stack & Cost
- **Frontend:** Next.js 15, React 19, TypeScript, Tailwind CSS (NHAI portal design system) with resilient `1 MB` chunked browser uploads (with retry) up to `25 MB` on Vercel
- **Backend:** Python 3.12, FastAPI, Pydantic
- **Persistence:** SQLite (`data/infraaudit.db`) for zero-cost offline execution (supporting `355+ MB` local alignment drawings); Neon Postgres (`DATABASE_URL` + `document_blobs` + `upload_chunks`) for shared multi-instance serverless deployment on Vercel Services (Beta)
- **Parsing & Reporting:** `PyMuPDF`, `pdfplumber`, `openpyxl`, `ReportLab`, `Pytest`
- **Local AI (Optional):** Ollama (`qwen2.5:3b`) + Tesseract/PaddleOCR
- **Additional Software/API Cost:** INR 0 (free-tier local & cloud PoC).

## 5. Intended NHAI Application
- Exhaustive pre-appraisal screening of DPR packages before Technical Appraisal Committee review.
- Consistent, repeatable verification across regional offices with full source-page auditability.
- Clear human accountability: machine findings remain advisory until reviewed and signed off by NHAI domain officers.
