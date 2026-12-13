from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import DB_PATH, ensure_dirs


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_db(db_path: Path | None = None) -> None:
    ensure_dirs()
    target = db_path or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(target) as conn:
        conn.executescript(
            """
            PRAGMA foreign_keys = ON;

            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                highway_code TEXT NOT NULL DEFAULT 'NH',
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                filename TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                doc_type TEXT NOT NULL,
                revision TEXT,
                page_count INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'uploaded',
                parse_method TEXT,
                uploaded_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS extracted_facts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                page_number INTEGER NOT NULL,
                structure_id TEXT,
                structure_type TEXT,
                chainage_raw TEXT,
                chainage_m REAL,
                span_raw TEXT,
                span_m REAL,
                width_raw TEXT,
                width_m REAL,
                revision TEXT,
                confidence REAL NOT NULL DEFAULT 1.0,
                uncertain INTEGER NOT NULL DEFAULT 0,
                extraction_method TEXT NOT NULL DEFAULT 'deterministic',
                source_snippet TEXT NOT NULL,
                bbox_json TEXT,
                officer_corrected INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS boq_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                sheet_name TEXT NOT NULL,
                row_number INTEGER NOT NULL,
                item_code TEXT,
                description TEXT NOT NULL,
                unit TEXT,
                quantity REAL,
                rate REAL,
                stated_amount REAL,
                computed_amount REAL,
                is_total_row INTEGER NOT NULL DEFAULT 0,
                cell_ref TEXT NOT NULL,
                source_snippet TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS findings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                rule_id TEXT NOT NULL,
                category TEXT NOT NULL,
                severity TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL,
                structure_key TEXT,
                chainage_display TEXT,
                suggested_action TEXT NOT NULL,
                clause_ref TEXT,
                evidence_json TEXT NOT NULL,
                review_status TEXT NOT NULL DEFAULT 'pending_review',
                officer_note TEXT NOT NULL DEFAULT '',
                reviewed_by TEXT,
                reviewed_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS officers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                officer_id TEXT NOT NULL UNIQUE,
                full_name TEXT NOT NULL,
                designation TEXT NOT NULL DEFAULT 'Reviewing Officer',
                region TEXT NOT NULL DEFAULT 'NHAI Regional Office',
                password_hash TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS officer_sessions (
                token TEXT PRIMARY KEY,
                officer_pk INTEGER NOT NULL REFERENCES officers(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            """
        )
        # Safe schema migration for pre-existing local SQLite databases
        cols = {r[1] for r in conn.execute("PRAGMA table_info(findings)").fetchall()}
        if "reviewed_by" not in cols:
            conn.execute("ALTER TABLE findings ADD COLUMN reviewed_by TEXT")

        from .services.auth import seed_default_officer
        seed_default_officer(conn)


@contextmanager
def get_conn(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    target = db_path or DB_PATH
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def row_to_fact(row: sqlite3.Row, doc_map: dict[int, sqlite3.Row]) -> dict[str, Any]:
    doc = doc_map.get(row["document_id"])
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "document_id": row["document_id"],
        "document_name": doc["filename"] if doc else f"doc-{row['document_id']}",
        "doc_type": doc["doc_type"] if doc else "other",
        "page_number": row["page_number"],
        "structure_id": row["structure_id"],
        "structure_type": row["structure_type"],
        "chainage_raw": row["chainage_raw"],
        "chainage_m": row["chainage_m"],
        "span_raw": row["span_raw"],
        "span_m": row["span_m"],
        "width_raw": row["width_raw"],
        "width_m": row["width_m"],
        "revision": row["revision"],
        "confidence": row["confidence"],
        "uncertain": bool(row["uncertain"]),
        "extraction_method": row["extraction_method"],
        "source_snippet": row["source_snippet"],
        "bbox": json.loads(row["bbox_json"]) if row["bbox_json"] else None,
        "officer_corrected": bool(row["officer_corrected"]),
    }


def row_to_finding(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "rule_id": row["rule_id"],
        "category": row["category"],
        "severity": row["severity"],
        "title": row["title"],
        "summary": row["summary"],
        "structure_key": row["structure_key"],
        "chainage_display": row["chainage_display"],
        "suggested_action": row["suggested_action"],
        "clause_ref": row["clause_ref"],
        "evidence": json.loads(row["evidence_json"]),
        "review_status": row["review_status"],
        "officer_note": row["officer_note"],
        "reviewed_by": row["reviewed_by"] if "reviewed_by" in row.keys() else None,
        "reviewed_at": row["reviewed_at"],
        "created_at": row["created_at"],
    }
