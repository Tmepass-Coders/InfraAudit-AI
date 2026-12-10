# InfraAudit-AI — Concept Note
**NHAI Innovation Hackathon 8.0 | AI-Powered Highway DPR Validator**

## 1. Problem Statement
Detailed Project Reports (DPRs) for National Highway projects span thousands of pages across narrative design chapters, Technical Schedules, General Arrangement Drawings (GADs), and Bills of Quantities (BOQs). Manual review is largely sample-based, making cross-document mismatches in chainages, structure dimensions, omitted structures, revision drift, and BOQ arithmetic errors easy to miss until execution.

## 2. Proposed Solution
**InfraAudit-AI** is an evidence-backed **engineering review assistant**—not a general-purpose chatbot and not an automated approval system. An NHAI reviewing officer uploads project documents into a local web workbench, runs structured extraction and deterministic cross-document checks, inspects every discrepancy side-by-side against highlighted source pages/cells, and records an explicit officer decision (`accepted`, `rejected`, or `needs_investigation`) before exporting a structured Audit Report PDF.

## 3. Methodology
1. **Classify & Ingest:** Documents are categorized per project (`dpr_report`, `technical_schedule`, `gad_drawing`, `boq`) with optional revision tags.
2. **Deterministic-First Extraction + Guarded Local AI:**
   - Digital PDFs and tables are parsed deterministically using `PyMuPDF` (text + bounding boxes) and `pdfplumber` (tables).
   - Excel BOQs are parsed cell-by-cell using `openpyxl`.
   - GAD drawings extract title-block metadata (`Drawing No`, `Rev`, `Scale`, `Units`) and explicit dimensions, with optional local OCR (`tesseract`/`paddleocr`) for scanned pages.
   - Optional local LLM inference via Ollama (`qwen2.5:3b`) runs only on unparsed prose pages under a strict JSON schema, and every LLM-extracted item is verified against the source text before acceptance.
3. **Canonical Normalization:** Converts heterogeneous engineering notations (`7500 mm` → `7.5 m`, `2 x 4.0 m` → `8.0 m`, `Km 12.450` / `12+450` → `12450.0 m`) while preserving original raw strings, revisions, and source coordinates.
4. **Deterministic Validation Engine:** Matches physical structures across documents by `Structure ID` or `(structure_type, chainage)` within tolerance, runs versioned rules (`CORE-001`–`007`, `NEXT-001`–`003`), and gates IRC/MoRTH compliance rules (`ADV-IRC-001`) behind verified clause metadata.
5. **Officer-in-the-Loop Review & Export:** Surfaces every finding with severity (`Critical`, `Major`, `Minor`, `Advisory`), highlighted PDF page previews, and suggested compliance actions, exporting a formal ReportLab PDF or JSON audit bundle.

## 4. Technology Stack & Cost
- **Frontend:** Next.js 15, React 19, TypeScript, Tailwind CSS
- **Backend:** Python 3.12, FastAPI, Pydantic, SQLite
- **Parsing & Reporting:** `PyMuPDF`, `pdfplumber`, `openpyxl`, `ReportLab`, `Pytest`
- **Local AI (Optional):** Ollama (`qwen2.5:3b`) + Tesseract/PaddleOCR
- **Additional Software/API Cost:** INR 0 (100% local execution on standard laptop hardware).

## 5. Intended NHAI Application
- Exhaustive pre-appraisal screening of DPR packages before Technical Appraisal Committee review.
- Consistent, repeatable verification across regional offices with full source-page auditability.
- Clear human accountability: machine findings remain advisory until reviewed and signed off by NHAI domain officers.
