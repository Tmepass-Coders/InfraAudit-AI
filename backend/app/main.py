from __future__ import annotations

from contextlib import asynccontextmanager
import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path
from typing import Optional

from fastapi import Cookie, Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
import pymupdf

from .config import BASE_DIR, BOQ_AMOUNT_TOLERANCE_INR, DATA_DIR, EXPORT_DIR, UPLOAD_DIR, ensure_dirs
from .db import (
    assemble_upload_chunks,
    delete_upload_chunks,
    ensure_local_document_file,
    get_conn,
    init_db,
    insert_and_get_id,
    row_to_fact,
    row_to_finding,
    save_document_blob,
    save_upload_chunk,
    utc_now,
)
from .models import (
    AuthResponse,
    BOQItemOut,
    ChunkCompleteRequest,
    DocumentOut,
    DocumentType,
    ExtractedFactOut,
    FactPatch,
    FindingOut,
    FindingReviewPatch,
    OfficerLoginRequest,
    OfficerOut,
    OfficerRegisterRequest,
    ProjectCreate,
    ProjectOut,
    ReviewHistoryEntry,
)
from .parsers.boq_parser import parse_boq_workbook
from .parsers.drawing_parser import parse_drawing_pdf
from .parsers.ocr_helper import get_ocr_capabilities
from .parsers.pdf_parser import parse_pdf
from .services.auth import (
    SESSION_TTL_HOURS,
    create_session,
    hash_password,
    resolve_session,
    row_to_officer,
    verify_password,
)
from .services.exporter import export_audit_pdf
from .services.extractor import ExtractedFactDraft, check_ollama_status, extract_boq_spans, extract_facts_from_pdf
from .services.normalizer import normalize_chainage, normalize_length_to_meters, normalize_structure_id, normalize_structure_type
from .services.synthetic_demo import generate_synthetic_fixtures
from .services.validator import load_rules_manifest, run_validation


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_dirs()
    init_db()
    yield


app = FastAPI(
    title="InfraAudit-AI API",
    description="AI-powered Highway DPR Validator for NHAI Hackathon 8.0",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _load_rules_manifest() -> dict:
    return load_rules_manifest()


def _finding_base_key(
    rule_id: str, structure_key: Optional[str], evidence: list[dict[str, Any]]
) -> str:
    s_key = (structure_key or "").strip()
    if s_key and rule_id != "CORE-005":
        return f"{rule_id}::{s_key}"
    ev_anchors = sorted(
        f"{e.get('document_id')}:{e.get('page_number')}:{e.get('cell_ref') or ''}"
        for e in (evidence or [])
    )
    return f"{rule_id}::{s_key}::{'|'.join(ev_anchors)}"


def _finding_conclusion_hash(
    *,
    rule_id: str,
    category: str,
    severity: str,
    title: str,
    summary: str,
    structure_key: Optional[str],
    chainage_display: Optional[str],
    suggested_action: str,
    clause_ref: Optional[str],
    evidence: list[dict[str, Any]],
) -> str:
    payload = {
        "rule_id": rule_id,
        "category": category,
        "severity": severity,
        "title": title,
        "summary": summary,
        "structure_key": structure_key,
        "chainage_display": chainage_display,
        "suggested_action": suggested_action,
        "clause_ref": clause_ref,
        "evidence": evidence,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def _assign_unique_finding_keys(items: list[dict[str, Any]]) -> list[tuple[str, str, dict[str, Any]]]:
    counts: dict[str, int] = {}
    out: list[tuple[str, str, dict[str, Any]]] = []
    for item in items:
        base = _finding_base_key(
            item["rule_id"], item.get("structure_key"), item.get("evidence") or []
        )
        ord_idx = counts.get(base, 0)
        counts[base] = ord_idx + 1
        uniq_key = f"{base}#{ord_idx}"
        c_hash = _finding_conclusion_hash(
            rule_id=item["rule_id"],
            category=item["category"],
            severity=item["severity"],
            title=item["title"],
            summary=item["summary"],
            structure_key=item.get("structure_key"),
            chainage_display=item.get("chainage_display"),
            suggested_action=item["suggested_action"],
            clause_ref=item.get("clause_ref"),
            evidence=item.get("evidence") or [],
        )
        out.append((uniq_key, c_hash, item))
    return out


def _has_human_review(f: dict[str, Any]) -> bool:
    return bool(
        (f.get("review_status") and f["review_status"] != "pending_review")
        or (f.get("officer_note") or "").strip()
        or f.get("reviewed_by")
        or f.get("reviewed_at")
    )


def _insert_history_row(
    conn: Any,
    *,
    project_id: int,
    finding_id: Optional[int],
    finding_key: str,
    conclusion_hash: str,
    rule_id: str,
    severity: str,
    title: str,
    summary: str,
    review_status: str,
    officer_note: str,
    reviewed_by: Optional[str],
    reviewed_at: Optional[str],
    event_type: str,
    superseded_reason: Optional[str],
    recorded_at: str,
) -> None:
    conn.execute(
        """
        INSERT INTO finding_review_history (
            project_id, finding_id, finding_key, conclusion_hash, rule_id, severity,
            title, summary, review_status, officer_note, reviewed_by, reviewed_at,
            event_type, superseded_reason, recorded_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            project_id,
            finding_id,
            finding_key,
            conclusion_hash,
            rule_id,
            severity,
            title,
            summary,
            review_status,
            officer_note,
            reviewed_by,
            reviewed_at,
            event_type,
            superseded_reason,
            recorded_at,
        ),
    )


def _sync_findings_transactional(
    conn: Any, project_id: int, finding_drafts: list[Any], now: str
) -> dict[str, int]:
    """Reconcile findings transactionally: keep unchanged decisions, archive changed/resolved ones."""
    existing_rows = conn.execute(
        "SELECT * FROM findings WHERE project_id = ? ORDER BY id ASC", (project_id,)
    ).fetchall()
    old_items = [row_to_finding(r) for r in existing_rows]
    old_tagged = _assign_unique_finding_keys(old_items)
    old_by_key = {k: (h, item) for k, h, item in old_tagged}

    new_dicts = [
        {
            "rule_id": fd.rule_id,
            "category": fd.category,
            "severity": fd.severity,
            "title": fd.title,
            "summary": fd.summary,
            "structure_key": fd.structure_key,
            "chainage_display": fd.chainage_display,
            "suggested_action": fd.suggested_action,
            "clause_ref": fd.clause_ref,
            "evidence": fd.evidence,
        }
        for fd in finding_drafts
    ]
    new_tagged = _assign_unique_finding_keys(new_dicts)

    preserved = 0
    reset_to_pending = 0
    resolved_archived = 0
    handled_old_keys: set[str] = set()

    for key, new_hash, item in new_tagged:
        existing = old_by_key.get(key)
        if existing is not None:
            old_hash, old_item = existing
            handled_old_keys.add(key)
            if old_hash == new_hash:
                # Unchanged finding: keep row & existing decision in place
                if _has_human_review(old_item):
                    preserved += 1
                continue

            # Changed evidence or conclusion: archive prior review if present & reset new finding to pending_review
            old_id = old_item["id"]
            if _has_human_review(old_item):
                _insert_history_row(
                    conn,
                    project_id=project_id,
                    finding_id=None,
                    finding_key=key,
                    conclusion_hash=old_hash,
                    rule_id=old_item["rule_id"],
                    severity=old_item["severity"],
                    title=old_item["title"],
                    summary=old_item["summary"],
                    review_status=old_item["review_status"],
                    officer_note=old_item.get("officer_note") or "",
                    reviewed_by=old_item.get("reviewed_by"),
                    reviewed_at=old_item.get("reviewed_at"),
                    event_type="superseded_by_revalidation",
                    superseded_reason="Evidence or conclusion changed on revalidation",
                    recorded_at=now,
                )
                reset_to_pending += 1

            conn.execute("DELETE FROM findings WHERE id = ?", (old_id,))
            new_id = insert_and_get_id(
                conn,
                """
                INSERT INTO findings (
                    project_id, rule_id, category, severity, title, summary,
                    structure_key, chainage_display, suggested_action, clause_ref,
                    evidence_json, review_status, officer_note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_review', '', ?)
                """,
                (
                    project_id,
                    item["rule_id"],
                    item["category"],
                    item["severity"],
                    item["title"],
                    item["summary"],
                    item["structure_key"],
                    item["chainage_display"],
                    item["suggested_action"],
                    item["clause_ref"],
                    json.dumps(item["evidence"]),
                    now,
                ),
            )
            conn.execute(
                "UPDATE finding_review_history SET finding_id = ? WHERE project_id = ? AND finding_key = ?",
                (new_id, project_id, key),
            )
            continue

        insert_and_get_id(
            conn,
            """
            INSERT INTO findings (
                project_id, rule_id, category, severity, title, summary,
                structure_key, chainage_display, suggested_action, clause_ref,
                evidence_json, review_status, officer_note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_review', '', ?)
            """,
            (
                project_id,
                item["rule_id"],
                item["category"],
                item["severity"],
                item["title"],
                item["summary"],
                item["structure_key"],
                item["chainage_display"],
                item["suggested_action"],
                item["clause_ref"],
                json.dumps(item["evidence"]),
                now,
            ),
        )

    for key, (old_hash, old_item) in old_by_key.items():
        if key in handled_old_keys:
            continue
        if _has_human_review(old_item):
            _insert_history_row(
                conn,
                project_id=project_id,
                finding_id=None,
                finding_key=key,
                conclusion_hash=old_hash,
                rule_id=old_item["rule_id"],
                severity=old_item["severity"],
                title=old_item["title"],
                summary=old_item["summary"],
                review_status=old_item["review_status"],
                officer_note=old_item.get("officer_note") or "",
                reviewed_by=old_item.get("reviewed_by"),
                reviewed_at=old_item.get("reviewed_at"),
                event_type="resolved_on_revalidation",
                superseded_reason="Finding resolved after edit and revalidation",
                recorded_at=now,
            )
            resolved_archived += 1
        conn.execute("DELETE FROM findings WHERE id = ?", (old_item["id"],))

    return {
        "findings_generated": len(new_tagged),
        "preserved_reviews": preserved,
        "reset_to_pending": reset_to_pending,
        "resolved_archived": resolved_archived,
    }


def _attach_review_history(conn: Any, project_id: int, findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not findings:
        return findings
    hist_rows = conn.execute(
        "SELECT * FROM finding_review_history WHERE project_id = ? ORDER BY id DESC",
        (project_id,),
    ).fetchall()
    by_fid: dict[int, list[dict[str, Any]]] = {}
    by_key: dict[str, list[dict[str, Any]]] = {}
    for hr in hist_rows:
        entry = {
            "id": hr["id"],
            "project_id": hr["project_id"],
            "finding_id": hr["finding_id"],
            "finding_key": hr["finding_key"],
            "rule_id": hr["rule_id"],
            "severity": hr["severity"],
            "title": hr["title"],
            "summary": hr["summary"],
            "review_status": hr["review_status"],
            "officer_note": hr["officer_note"],
            "reviewed_by": hr["reviewed_by"],
            "reviewed_at": hr["reviewed_at"],
            "event_type": hr["event_type"],
            "superseded_reason": hr["superseded_reason"],
            "recorded_at": hr["recorded_at"],
        }
        if hr["finding_id"] is not None:
            by_fid.setdefault(int(hr["finding_id"]), []).append(entry)
        by_key.setdefault(hr["finding_key"], []).append(entry)

    tagged = _assign_unique_finding_keys(findings)
    for uniq_key, _h, item in tagged:
        seen_ids: set[int] = set()
        merged: list[dict[str, Any]] = []
        for src in (by_fid.get(item["id"], []) + by_key.get(uniq_key, [])):
            if src["id"] not in seen_ids:
                seen_ids.add(src["id"])
                merged.append(src)
        item["review_history"] = merged
    return findings


@app.get("/api/health")
def health() -> dict:
    init_db()
    manifest = _load_rules_manifest()
    return {
        "status": "ok",
        "rules_version": manifest.get("version", "unknown"),
        "ollama": check_ollama_status(),
        "ocr": get_ocr_capabilities(),
    }


@app.get("/api/rules")
def get_rules() -> dict:
    return _load_rules_manifest()


SESSION_COOKIE_NAME = "infraaudit_session"


def _set_session_cookie(response: Response, request: Request, token: str) -> None:
    is_https = (
        request.headers.get("x-forwarded-proto", "").lower() == "https"
        or request.url.scheme == "https"
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_HOURS * 3600,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )


def _extract_token(
    authorization: Optional[str] = Header(default=None),
    session_cookie: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> Optional[str]:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    if session_cookie:
        return session_cookie.strip()
    return None


def require_officer(
    authorization: Optional[str] = Header(default=None),
    session_cookie: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> dict:
    tok = _extract_token(authorization, session_cookie)
    if not tok:
        raise HTTPException(status_code=401, detail="Officer sign-in required")
    with get_conn() as conn:
        officer = resolve_session(conn, tok)
    if not officer:
        raise HTTPException(status_code=401, detail="Invalid or expired officer session")
    return officer


@app.post("/api/auth/login", response_model=AuthResponse)
def login_officer(
    payload: OfficerLoginRequest, request: Request, response: Response
) -> AuthResponse:
    officer_id = payload.officer_id.strip().upper()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM officers WHERE UPPER(officer_id) = ? AND is_active = 1",
            (officer_id,),
        ).fetchone()
        if not row or not verify_password(payload.password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid Officer ID or password")
        token = create_session(conn, row["id"])
        officer = OfficerOut(**row_to_officer(row))
    _set_session_cookie(response, request, token)
    return AuthResponse(token=token, officer=officer)


@app.post("/api/auth/register", response_model=AuthResponse)
def register_officer(
    payload: OfficerRegisterRequest, request: Request, response: Response
) -> AuthResponse:
    officer_id = payload.officer_id.strip().upper()
    now = utc_now()
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM officers WHERE UPPER(officer_id) = ?", (officer_id,)
        ).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="Officer ID already registered")
        officer_pk = insert_and_get_id(
            conn,
            """
            INSERT INTO officers (officer_id, full_name, designation, region, password_hash, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            """,
            (
                officer_id,
                payload.full_name.strip(),
                payload.designation.strip() or "Reviewing Officer",
                payload.region.strip() or "NHAI Regional Office",
                hash_password(payload.password),
                now,
            ),
        )
        row = conn.execute("SELECT * FROM officers WHERE id = ?", (officer_pk,)).fetchone()
        token = create_session(conn, officer_pk)
        officer = OfficerOut(**row_to_officer(row))
    _set_session_cookie(response, request, token)
    return AuthResponse(token=token, officer=officer)


@app.get("/api/auth/me", response_model=OfficerOut)
def get_current_officer_profile(officer: dict = Depends(require_officer)) -> OfficerOut:
    return OfficerOut(**officer)


@app.post("/api/auth/logout")
def logout_officer(
    response: Response,
    authorization: Optional[str] = Header(default=None),
    session_cookie: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
) -> dict:
    tok = _extract_token(authorization, session_cookie)
    if tok:
        with get_conn() as conn:
            conn.execute("DELETE FROM officer_sessions WHERE token = ?", (tok,))
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"status": "logged_out"}


@app.post("/api/projects", response_model=ProjectOut)
def create_project(payload: ProjectCreate, _: dict = Depends(require_officer)) -> ProjectOut:
    now = utc_now()
    with get_conn() as conn:
        project_id = insert_and_get_id(
            conn,
            "INSERT INTO projects (name, highway_code, description, created_at) VALUES (?, ?, ?, ?)",
            (payload.name, payload.highway_code, payload.description, now),
        )
    return ProjectOut(
        id=project_id,
        name=payload.name,
        highway_code=payload.highway_code,
        description=payload.description,
        created_at=now,
        document_count=0,
        finding_counts={},
    )


@app.get("/api/projects", response_model=list[ProjectOut])
def list_projects(_: dict = Depends(require_officer)) -> list[ProjectOut]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM projects ORDER BY id DESC").fetchall()
        results: list[ProjectOut] = []
        for r in rows:
            doc_cnt = conn.execute(
                "SELECT COUNT(*) AS cnt FROM documents WHERE project_id = ?", (r["id"],)
            ).fetchone()["cnt"]
            sev_rows = conn.execute(
                "SELECT severity, COUNT(*) AS cnt FROM findings WHERE project_id = ? GROUP BY severity",
                (r["id"],),
            ).fetchall()
            counts = {sr["severity"]: sr["cnt"] for sr in sev_rows}
            results.append(
                ProjectOut(
                    id=r["id"],
                    name=r["name"],
                    highway_code=r["highway_code"],
                    description=r["description"],
                    created_at=r["created_at"],
                    document_count=doc_cnt,
                    finding_counts=counts,
                )
            )
        return results


@app.get("/api/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, _: dict = Depends(require_officer)) -> ProjectOut:
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not r:
            raise HTTPException(status_code=404, detail="Project not found")
        doc_cnt = conn.execute(
            "SELECT COUNT(*) AS cnt FROM documents WHERE project_id = ?", (project_id,)
        ).fetchone()["cnt"]
        sev_rows = conn.execute(
            "SELECT severity, COUNT(*) AS cnt FROM findings WHERE project_id = ? GROUP BY severity",
            (project_id,),
        ).fetchall()
        return ProjectOut(
            id=r["id"],
            name=r["name"],
            highway_code=r["highway_code"],
            description=r["description"],
            created_at=r["created_at"],
            document_count=doc_cnt,
            finding_counts={sr["severity"]: sr["cnt"] for sr in sev_rows},
        )


MAX_HOSTED_CHUNK_BYTES = 4 * 1024 * 1024
MAX_HOSTED_DOCUMENT_BYTES = 25 * 1024 * 1024


def _persist_uploaded_document(
    project_id: int,
    filename: str,
    doc_type: DocumentType,
    revision: Optional[str],
    file_bytes: bytes,
) -> DocumentOut:
    if os.getenv("VERCEL") and len(file_bytes) > MAX_HOSTED_DOCUMENT_BYTES:
        mb = len(file_bytes) / (1024 * 1024)
        raise HTTPException(
            status_code=413,
            detail=(
                f"File '{filename}' ({mb:.1f} MB) exceeds the 25 MB hosted Vercel limit. "
                "Run locally via ./scripts/run_dev.sh for multi-hundred-MB NHAI DPR drawings."
            ),
        )
    ensure_dirs()
    safe_name = Path(filename or "upload.bin").name
    proj_dir = UPLOAD_DIR / f"project_{project_id}"
    proj_dir.mkdir(parents=True, exist_ok=True)
    stored_path = proj_dir / f"{uuid.uuid4().hex[:8]}_{safe_name}"
    stored_path.write_bytes(file_bytes)

    now = utc_now()
    with get_conn() as conn:
        proj = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise HTTPException(status_code=404, detail="Project not found")
        doc_id = insert_and_get_id(
            conn,
            """
            INSERT INTO documents (project_id, filename, stored_path, doc_type, revision, page_count, status, uploaded_at)
            VALUES (?, ?, ?, ?, ?, 0, 'uploaded', ?)
            """,
            (project_id, safe_name, str(stored_path), doc_type, revision, now),
        )
        save_document_blob(conn, doc_id, file_bytes)

    return DocumentOut(
        id=doc_id,
        project_id=project_id,
        filename=safe_name,
        doc_type=doc_type,
        revision=revision,
        page_count=0,
        status="uploaded",
        parse_method=None,
        uploaded_at=now,
    )


@app.post("/api/projects/{project_id}/documents", response_model=DocumentOut)
def upload_document(
    project_id: int,
    doc_type: DocumentType = Form(...),
    revision: Optional[str] = Form(default=None),
    file: UploadFile = File(...),
    _: dict = Depends(require_officer),
) -> DocumentOut:
    file_bytes = file.file.read()
    return _persist_uploaded_document(
        project_id=project_id,
        filename=file.filename or "upload.bin",
        doc_type=doc_type,
        revision=revision,
        file_bytes=file_bytes,
    )


@app.post("/api/projects/{project_id}/documents/chunks")
def upload_document_chunk(
    project_id: int,
    upload_id: str = Form(...),
    chunk_index: int = Form(..., ge=0, le=63),
    total_chunks: int = Form(..., ge=1, le=64),
    chunk: UploadFile = File(...),
    _: dict = Depends(require_officer),
) -> dict:
    if chunk_index >= total_chunks:
        raise HTTPException(status_code=400, detail="chunk_index must be < total_chunks")
    chunk_bytes = chunk.file.read()
    if not chunk_bytes:
        raise HTTPException(status_code=400, detail="Empty upload chunk")
    if os.getenv("VERCEL") and len(chunk_bytes) > MAX_HOSTED_CHUNK_BYTES:
        raise HTTPException(status_code=413, detail="Chunk exceeds 4 MB Vercel payload limit")

    now = utc_now()
    with get_conn() as conn:
        proj = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise HTTPException(status_code=404, detail="Project not found")
        save_upload_chunk(conn, upload_id, project_id, chunk_index, chunk_bytes, now)

    return {
        "upload_id": upload_id,
        "chunk_index": chunk_index,
        "total_chunks": total_chunks,
        "received_bytes": len(chunk_bytes),
    }


@app.post("/api/projects/{project_id}/documents/complete", response_model=DocumentOut)
def complete_chunked_upload(
    project_id: int,
    payload: ChunkCompleteRequest,
    _: dict = Depends(require_officer),
) -> DocumentOut:
    with get_conn() as conn:
        proj = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise HTTPException(status_code=404, detail="Project not found")
        file_bytes = assemble_upload_chunks(
            conn, payload.upload_id, project_id, payload.total_chunks
        )
        if not file_bytes:
            raise HTTPException(
                status_code=400,
                detail="Incomplete or missing upload chunks; please retry upload.",
            )
        delete_upload_chunks(conn, payload.upload_id)

    return _persist_uploaded_document(
        project_id=project_id,
        filename=payload.filename,
        doc_type=payload.doc_type,
        revision=payload.revision,
        file_bytes=file_bytes,
    )


@app.get("/api/projects/{project_id}/documents", response_model=list[DocumentOut])
def list_documents(project_id: int, _: dict = Depends(require_officer)) -> list[DocumentOut]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM documents WHERE project_id = ? ORDER BY id ASC", (project_id,)
        ).fetchall()
    return [
        DocumentOut(
            id=r["id"],
            project_id=r["project_id"],
            filename=r["filename"],
            doc_type=r["doc_type"],
            revision=r["revision"],
            page_count=r["page_count"],
            status=r["status"],
            parse_method=r["parse_method"],
            uploaded_at=r["uploaded_at"],
        )
        for r in rows
    ]


@app.get("/api/projects/{project_id}/documents/{doc_id}/file")
def download_document(project_id: int, doc_id: int, _: dict = Depends(require_officer)) -> FileResponse:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ? AND project_id = ?", (doc_id, project_id)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Document not found")
        path = ensure_local_document_file(conn, row)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Stored file missing")
    media_type = "application/pdf" if path.suffix.lower() == ".pdf" else "application/octet-stream"
    return FileResponse(path, media_type=media_type, filename=row["filename"])


@app.get("/api/projects/{project_id}/documents/{doc_id}/pages/{page_number}/preview")
def preview_document_page(
    project_id: int,
    doc_id: int,
    page_number: int,
    x0: Optional[float] = None,
    y0: Optional[float] = None,
    x1: Optional[float] = None,
    y1: Optional[float] = None,
    q: Optional[str] = None,
    _: dict = Depends(require_officer),
) -> Response:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ? AND project_id = ?", (doc_id, project_id)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Document not found")
        path = ensure_local_document_file(conn, row)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Stored PDF file is missing")
    if path.suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Page preview is only supported for PDF documents")

    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Unable to open PDF for preview: {type(exc).__name__}")
    try:
        if page_number < 1 or page_number > len(doc):
            raise HTTPException(status_code=404, detail="Page number out of range")
        page = doc[page_number - 1]
        rects: list[pymupdf.Rect] = []
        if None not in (x0, y0, x1, y1):
            rects.append(pymupdf.Rect(float(x0), float(y0), float(x1), float(y1)))
        elif q:
            rects.extend(page.search_for(q.strip()[:80]))

        if rects:
            shape = page.new_shape()
            for r in rects:
                shape.draw_rect(r)
            shape.finish(color=(0.86, 0.22, 0.05), fill=(1.0, 0.88, 0.25), fill_opacity=0.35, width=1.8)
            shape.commit()

        pix = page.get_pixmap(dpi=140)
        return Response(content=pix.tobytes("png"), media_type="image/png")
    finally:
        doc.close()


def _store_extracted_facts(
    conn, project_id: int, document_id: int, facts: list[ExtractedFactDraft], now: str
) -> None:
    for fact in facts:
        conn.execute(
            """
            INSERT INTO extracted_facts (
                project_id, document_id, page_number, structure_id, structure_type,
                chainage_raw, chainage_m, span_raw, span_m, width_raw, width_m, width_label,
                cell_ref, structure_count, revision, confidence, uncertain, extraction_method, source_snippet,
                bbox_json, officer_corrected, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                project_id, document_id, fact.page_number, fact.structure_id, fact.structure_type,
                fact.chainage_raw, fact.chainage_m, fact.span_raw, fact.span_m,
                fact.width_raw, fact.width_m, fact.width_label, fact.cell_ref, fact.structure_count,
                fact.revision, fact.confidence, int(fact.uncertain), fact.extraction_method,
                fact.source_snippet, json.dumps(fact.bbox) if fact.bbox else None, now,
            ),
        )


@app.post("/api/projects/{project_id}/process")
def process_project(project_id: int, _: dict = Depends(require_officer)) -> dict:
    with get_conn() as conn:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise HTTPException(status_code=404, detail="Project not found")
        docs = conn.execute(
            "SELECT * FROM documents WHERE project_id = ? ORDER BY id ASC", (project_id,)
        ).fetchall()
        if not docs:
            raise HTTPException(status_code=400, detail="Upload at least one document first")

        # Clear previous auto-extracted facts (preserve findings/reviews until sync completes cleanly)
        conn.execute("DELETE FROM extracted_facts WHERE project_id = ?", (project_id,))
        conn.execute("DELETE FROM boq_items WHERE project_id = ?", (project_id,))

        now = utc_now()
        processed_count = 0
        failed_docs = 0
        unsupported_docs = 0
        for d in docs:
            doc_rev = d["revision"]
            conn.execute("SAVEPOINT process_document")
            try:
                file_path = ensure_local_document_file(conn, d)
                suffix = file_path.suffix.lower()
                if not file_path.exists():
                    raise FileNotFoundError(f"Stored file not found: {d['filename']}")

                if d["doc_type"] == "boq" and suffix in {".xlsx", ".xlsm", ".xltx"}:
                    boq_rows, sheet_cnt, boq_spans = parse_boq_workbook(file_path)
                    for item in boq_rows:
                        conn.execute(
                            """
                            INSERT INTO boq_items (
                                project_id, document_id, sheet_name, row_number, item_code,
                                description, unit, quantity, rate, stated_amount, computed_amount,
                                is_total_row, cell_ref, source_snippet, created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                project_id,
                                d["id"],
                                item.sheet_name,
                                item.row_number,
                                item.item_code,
                                item.description,
                                item.unit,
                                item.quantity,
                                item.rate,
                                item.stated_amount,
                                item.computed_amount,
                                int(item.is_total_row),
                                item.cell_ref,
                                item.source_snippet,
                                now,
                            ),
                        )
                    _store_extracted_facts(conn, project_id, d["id"], extract_boq_spans(boq_spans, doc_rev), now)
                    conn.execute(
                        "UPDATE documents SET page_count = ?, status = 'processed', parse_method = 'openpyxl' WHERE id = ?",
                        (sheet_cnt, d["id"]),
                    )
                    processed_count += 1
                elif suffix == ".pdf":
                    if d["doc_type"] == "gad_drawing":
                        parsed, detected_rev = parse_drawing_pdf(file_path)
                        if not doc_rev and detected_rev:
                            doc_rev = detected_rev
                    else:
                        parsed = parse_pdf(file_path)

                    facts = extract_facts_from_pdf(parsed, doc_revision=doc_rev)
                    _store_extracted_facts(conn, project_id, d["id"], facts, now)
                    conn.execute(
                        "UPDATE documents SET page_count = ?, revision = COALESCE(revision, ?), status = 'processed', parse_method = ? WHERE id = ?",
                        (parsed.page_count, doc_rev, parsed.parse_method, d["id"]),
                    )
                    processed_count += 1
                else:
                    conn.execute(
                        "UPDATE documents SET status = 'unsupported_format', parse_method = ? WHERE id = ?",
                        (f"unsupported:{suffix or 'unknown'}", d["id"]),
                    )
                    unsupported_docs += 1
            except Exception as exc:
                conn.execute("ROLLBACK TO SAVEPOINT process_document")
                err_tag = f"error:{type(exc).__name__}: {str(exc)[:140]}"
                conn.execute(
                    "UPDATE documents SET status = 'failed', parse_method = ? WHERE id = ?",
                    (err_tag, d["id"]),
                )
                failed_docs += 1
            finally:
                conn.execute("RELEASE SAVEPOINT process_document")

        # Reload normalized records and run validation
        doc_rows = conn.execute("SELECT * FROM documents WHERE project_id = ?", (project_id,)).fetchall()
        doc_map = {r["id"]: r for r in doc_rows}
        doc_dicts = [dict(r) for r in doc_rows]

        fact_rows = conn.execute("SELECT * FROM extracted_facts WHERE project_id = ?", (project_id,)).fetchall()
        facts_list = [row_to_fact(r, doc_map) for r in fact_rows]

        boq_rows_db = conn.execute("SELECT * FROM boq_items WHERE project_id = ?", (project_id,)).fetchall()
        boq_list = [dict(r) for r in boq_rows_db]

        finding_drafts = run_validation(facts_list, boq_list, doc_dicts)
        sync_stats = _sync_findings_transactional(conn, project_id, finding_drafts, now)

    return {
        "project_id": project_id,
        "documents_processed": len(docs),
        "documents_succeeded": processed_count,
        "documents_failed": failed_docs,
        "documents_unsupported": unsupported_docs,
        "facts_extracted": len(facts_list),
        "boq_items_parsed": len(boq_list),
        **sync_stats,
    }


@app.get("/api/projects/{project_id}/facts", response_model=list[ExtractedFactOut])
def list_facts(project_id: int, _: dict = Depends(require_officer)) -> list[ExtractedFactOut]:
    with get_conn() as conn:
        doc_rows = conn.execute("SELECT * FROM documents WHERE project_id = ?", (project_id,)).fetchall()
        doc_map = {r["id"]: r for r in doc_rows}
        fact_rows = conn.execute(
            "SELECT * FROM extracted_facts WHERE project_id = ? ORDER BY document_id, page_number, id",
            (project_id,),
        ).fetchall()
    return [ExtractedFactOut(**row_to_fact(r, doc_map)) for r in fact_rows]


@app.patch("/api/facts/{fact_id}", response_model=ExtractedFactOut)
def update_fact(fact_id: int, patch: FactPatch, _: dict = Depends(require_officer)) -> ExtractedFactOut:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM extracted_facts WHERE id = ?", (fact_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Extracted fact not found")
        if row["structure_count"] is not None:
            raise HTTPException(status_code=400, detail="Review reported totals through their findings")

        s_id = normalize_structure_id(patch.structure_id) if patch.structure_id is not None else row["structure_id"]
        s_type = normalize_structure_type(patch.structure_type) if patch.structure_type is not None else row["structure_type"]
        if patch.chainage_raw is not None:
            ch_m, ch_canon = normalize_chainage(patch.chainage_raw)
            ch_raw = ch_canon or patch.chainage_raw
        else:
            ch_m, ch_raw = row["chainage_m"], row["chainage_raw"]

        if patch.span_raw is not None:
            sp_raw = patch.span_raw
            sp_m = normalize_length_to_meters(sp_raw)
        else:
            sp_raw, sp_m = row["span_raw"], row["span_m"]

        if patch.width_raw is not None:
            wd_raw = patch.width_raw
            wd_m = normalize_length_to_meters(wd_raw)
        else:
            wd_raw, wd_m = row["width_raw"], row["width_m"]

        rev = patch.revision if patch.revision is not None else row["revision"]
        uncertain = int(patch.uncertain) if patch.uncertain is not None else 0

        conn.execute(
            """
            UPDATE extracted_facts
            SET structure_id = ?, structure_type = ?, chainage_raw = ?, chainage_m = ?,
                span_raw = ?, span_m = ?, width_raw = ?, width_m = ?, revision = ?,
                uncertain = ?, officer_corrected = 1
            WHERE id = ?
            """,
            (s_id, s_type, ch_raw, ch_m, sp_raw, sp_m, wd_raw, wd_m, rev, uncertain, fact_id),
        )
        updated = conn.execute("SELECT * FROM extracted_facts WHERE id = ?", (fact_id,)).fetchone()
        doc_rows = conn.execute("SELECT * FROM documents WHERE project_id = ?", (row["project_id"],)).fetchall()
        doc_map = {r["id"]: r for r in doc_rows}
    return ExtractedFactOut(**row_to_fact(updated, doc_map))


@app.post("/api/projects/{project_id}/revalidate")
def revalidate_project(project_id: int, _: dict = Depends(require_officer)) -> dict:
    """Re-run deterministic validation rules atomically while preserving unchanged reviews and history."""
    with get_conn() as conn:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise HTTPException(status_code=404, detail="Project not found")
        doc_rows = conn.execute("SELECT * FROM documents WHERE project_id = ?", (project_id,)).fetchall()
        doc_map = {r["id"]: r for r in doc_rows}
        fact_rows = conn.execute("SELECT * FROM extracted_facts WHERE project_id = ?", (project_id,)).fetchall()
        boq_rows = conn.execute("SELECT * FROM boq_items WHERE project_id = ?", (project_id,)).fetchall()

        facts_list = [row_to_fact(r, doc_map) for r in fact_rows]
        boq_list = [dict(r) for r in boq_rows]
        finding_drafts = run_validation(facts_list, boq_list, [dict(r) for r in doc_rows])
        sync_stats = _sync_findings_transactional(conn, project_id, finding_drafts, utc_now())
    return {"project_id": project_id, **sync_stats}


@app.get("/api/projects/{project_id}/findings", response_model=list[FindingOut])
def list_findings(
    project_id: int,
    severity: Optional[str] = None,
    category: Optional[str] = None,
    review_status: Optional[str] = None,
    _: dict = Depends(require_officer),
) -> list[FindingOut]:
    query = "SELECT * FROM findings WHERE project_id = ?"
    params: list = [project_id]
    if severity:
        query += " AND severity = ?"
        params.append(severity)
    if category:
        query += " AND category = ?"
        params.append(category)
    if review_status:
        query += " AND review_status = ?"
        params.append(review_status)
    query += " ORDER BY CASE severity WHEN 'Critical' THEN 1 WHEN 'Major' THEN 2 WHEN 'Minor' THEN 3 ELSE 4 END, id ASC"

    with get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
        items = _attach_review_history(conn, project_id, [row_to_finding(r) for r in rows])
    return [FindingOut(**item) for item in items]


@app.get("/api/projects/{project_id}/review-history", response_model=list[ReviewHistoryEntry])
def list_review_history(project_id: int, _: dict = Depends(require_officer)) -> list[ReviewHistoryEntry]:
    with get_conn() as conn:
        proj = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise HTTPException(status_code=404, detail="Project not found")
        rows = conn.execute(
            "SELECT * FROM finding_review_history WHERE project_id = ? ORDER BY id DESC",
            (project_id,),
        ).fetchall()
    return [ReviewHistoryEntry(**dict(r)) for r in rows]


@app.patch("/api/findings/{finding_id}/review", response_model=FindingOut)
def review_finding(
    finding_id: int,
    payload: FindingReviewPatch,
    officer: dict = Depends(require_officer),
) -> FindingOut:
    now = utc_now()
    reviewer = f"{officer['full_name']} ({officer['officer_id']})"
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM findings WHERE id = ?", (finding_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Finding not found")
        project_id = row["project_id"]
        all_rows = conn.execute(
            "SELECT * FROM findings WHERE project_id = ? ORDER BY id ASC", (project_id,)
        ).fetchall()
        tagged = _assign_unique_finding_keys([row_to_finding(r) for r in all_rows])
        match = next((t for t in tagged if t[2]["id"] == finding_id), None)
        uniq_key, c_hash, item_dict = match

        conn.execute(
            "UPDATE findings SET review_status = ?, officer_note = ?, reviewed_by = ?, reviewed_at = ? WHERE id = ?",
            (payload.review_status, payload.officer_note, reviewer, now, finding_id),
        )
        _insert_history_row(
            conn,
            project_id=project_id,
            finding_id=finding_id,
            finding_key=uniq_key,
            conclusion_hash=c_hash,
            rule_id=item_dict["rule_id"],
            severity=item_dict["severity"],
            title=item_dict["title"],
            summary=item_dict["summary"],
            review_status=payload.review_status,
            officer_note=payload.officer_note,
            reviewed_by=reviewer,
            reviewed_at=now,
            event_type="officer_review",
            superseded_reason=None,
            recorded_at=now,
        )
        updated = conn.execute("SELECT * FROM findings WHERE id = ?", (finding_id,)).fetchone()
        res_item = _attach_review_history(conn, project_id, [row_to_finding(updated)])[0]
    return FindingOut(**res_item)


@app.get("/api/projects/{project_id}/export")
def export_report(project_id: int, format: str = "pdf", _: dict = Depends(require_officer)):
    with get_conn() as conn:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise HTTPException(status_code=404, detail="Project not found")
        docs = [dict(r) for r in conn.execute("SELECT * FROM documents WHERE project_id = ?", (project_id,)).fetchall()]
        findings = _attach_review_history(
            conn,
            project_id,
            [row_to_finding(r) for r in conn.execute("SELECT * FROM findings WHERE project_id = ?", (project_id,)).fetchall()],
        )
        history_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM finding_review_history WHERE project_id = ? ORDER BY id DESC",
                (project_id,),
            ).fetchall()
        ]

    if format == "json":
        return {"project": dict(proj), "documents": docs, "findings": findings, "review_history": history_rows}

    out_path = EXPORT_DIR / f"audit_report_project_{project_id}.pdf"
    export_audit_pdf(out_path, dict(proj), docs, findings)
    return FileResponse(out_path, media_type="application/pdf", filename=out_path.name)


@app.get("/api/projects/{project_id}/boq", response_model=list[BOQItemOut])
def list_boq_items(project_id: int, _: dict = Depends(require_officer)) -> list[BOQItemOut]:
    with get_conn() as conn:
        doc_rows = conn.execute("SELECT * FROM documents WHERE project_id = ?", (project_id,)).fetchall()
        doc_map = {r["id"]: r["filename"] for r in doc_rows}
        rows = conn.execute(
            "SELECT * FROM boq_items WHERE project_id = ? ORDER BY document_id, row_number",
            (project_id,),
        ).fetchall()

    results: list[BOQItemOut] = []
    for r in rows:
        stated = r["stated_amount"]
        computed = r["computed_amount"]
        mismatch = (
            not bool(r["is_total_row"])
            and stated is not None
            and computed is not None
            and abs(stated - computed) > BOQ_AMOUNT_TOLERANCE_INR
        )
        results.append(
            BOQItemOut(
                id=r["id"],
                project_id=r["project_id"],
                document_id=r["document_id"],
                document_name=doc_map.get(r["document_id"], f"boq-{r['document_id']}"),
                sheet_name=r["sheet_name"],
                row_number=r["row_number"],
                item_code=r["item_code"],
                description=r["description"],
                unit=r["unit"],
                quantity=r["quantity"],
                rate=r["rate"],
                stated_amount=stated,
                computed_amount=computed,
                is_total_row=bool(r["is_total_row"]),
                cell_ref=r["cell_ref"],
                arithmetic_mismatch=mismatch,
                source_snippet=r["source_snippet"],
            )
        )
    return results


@app.delete("/api/projects/{project_id}/documents/{doc_id}")
def delete_document(project_id: int, doc_id: int, _: dict = Depends(require_officer)) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ? AND project_id = ?", (doc_id, project_id)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Document not found")
        stored_path = Path(row["stored_path"])
        conn.execute("DELETE FROM extracted_facts WHERE document_id = ?", (doc_id,))
        conn.execute("DELETE FROM boq_items WHERE document_id = ?", (doc_id,))
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    if stored_path.exists():
        stored_path.unlink(missing_ok=True)
    return {"deleted_document_id": doc_id}


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: int, _: dict = Depends(require_officer)) -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Project not found")
        conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    proj_dir = UPLOAD_DIR / f"project_{project_id}"
    if proj_dir.exists():
        shutil.rmtree(proj_dir, ignore_errors=True)
    return {"deleted_project_id": project_id}


@app.post("/api/demo/load")
def load_synthetic_demo(officer: dict = Depends(require_officer)) -> dict:
    """Create and process a ready-to-inspect project from fixtures/synthetic/ (generating on demand if needed)."""
    ensure_dirs()
    fixture_dir = BASE_DIR / "fixtures" / "synthetic"
    specs = [
        ("dpr_report", "R1", fixture_dir / "synthetic_dpr_report.pdf"),
        ("technical_schedule", "R1", fixture_dir / "synthetic_technical_schedule.pdf"),
        ("gad_drawing", None, fixture_dir / "synthetic_gad_drawing.pdf"),
        ("boq", "R1", fixture_dir / "synthetic_boq.xlsx"),
    ]
    if any(not p.exists() for _, _, p in specs):
        fixture_dir = DATA_DIR / "synthetic_cache"
        generate_synthetic_fixtures(fixture_dir)
        specs = [
            ("dpr_report", "R1", fixture_dir / "synthetic_dpr_report.pdf"),
            ("technical_schedule", "R1", fixture_dir / "synthetic_technical_schedule.pdf"),
            ("gad_drawing", None, fixture_dir / "synthetic_gad_drawing.pdf"),
            ("boq", "R1", fixture_dir / "synthetic_boq.xlsx"),
        ]
    now = utc_now()
    with get_conn() as conn:
        project_id = insert_and_get_id(
            conn,
            "INSERT INTO projects (name, highway_code, description, created_at) VALUES (?, ?, ?, ?)",
            (
                "Synthetic Demo — NH-48 DPR Package",
                "NH-48",
                "Pre-loaded synthetic DPR, Schedule, GAD, and BOQ demonstrating cross-document validation.",
                now,
            ),
        )
        proj_dir = UPLOAD_DIR / f"project_{project_id}"
        proj_dir.mkdir(parents=True, exist_ok=True)

        for doc_type, rev, src_path in specs:
            dst_path = proj_dir / f"{uuid.uuid4().hex[:8]}_{src_path.name}"
            file_bytes = src_path.read_bytes()
            dst_path.write_bytes(file_bytes)
            doc_id = insert_and_get_id(
                conn,
                """
                INSERT INTO documents (project_id, filename, stored_path, doc_type, revision, page_count, status, uploaded_at)
                VALUES (?, ?, ?, ?, ?, 0, 'uploaded', ?)
                """,
                (project_id, src_path.name, str(dst_path), doc_type, rev, now),
            )
            save_document_blob(conn, doc_id, file_bytes)

    summary = process_project(project_id, officer)
    return summary
