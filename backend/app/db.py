from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import DB_PATH, UPLOAD_DIR, ensure_dirs

_PG_INITIALIZED = False


def get_database_url() -> str | None:
    return (
        os.getenv("DATABASE_URL")
        or os.getenv("POSTGRES_URL")
        or os.getenv("POSTGRES_URL_NON_POOLING")
    )


def is_postgres() -> bool:
    return bool(get_database_url())


class _PgConnWrapper:
    """Thin psycopg connection wrapper translating '?' placeholders to '%s'."""

    def __init__(self, conn: Any):
        self._conn = conn
        self.is_pg = True

    def execute(self, sql: str, params: tuple | list = ()):
        pg_sql = sql.replace("?", "%s")
        cur = self._conn.cursor()
        cur.execute(pg_sql, tuple(params) if params else None)
        return cur

    def commit(self) -> None:
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _init_postgres(db_url: str) -> None:
    global _PG_INITIALIZED
    import psycopg
    from psycopg.rows import dict_row

    ddl_statements = [
        """
        CREATE TABLE IF NOT EXISTS projects (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            highway_code TEXT NOT NULL DEFAULT 'NH',
            description TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS documents (
            id SERIAL PRIMARY KEY,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            filename TEXT NOT NULL,
            stored_path TEXT NOT NULL,
            doc_type TEXT NOT NULL,
            revision TEXT,
            page_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'uploaded',
            parse_method TEXT,
            uploaded_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS document_blobs (
            document_id INTEGER PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
            content BYTEA NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS extracted_facts (
            id SERIAL PRIMARY KEY,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            page_number INTEGER NOT NULL,
            structure_id TEXT,
            structure_type TEXT,
            chainage_raw TEXT,
            chainage_m DOUBLE PRECISION,
            span_raw TEXT,
            span_m DOUBLE PRECISION,
            width_raw TEXT,
            width_m DOUBLE PRECISION,
            width_label TEXT,
            cell_ref TEXT,
            structure_count INTEGER,
            revision TEXT,
            confidence DOUBLE PRECISION NOT NULL DEFAULT 1.0,
            uncertain INTEGER NOT NULL DEFAULT 0,
            extraction_method TEXT NOT NULL DEFAULT 'deterministic',
            source_snippet TEXT NOT NULL,
            bbox_json TEXT,
            officer_corrected INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS boq_items (
            id SERIAL PRIMARY KEY,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            sheet_name TEXT NOT NULL,
            row_number INTEGER NOT NULL,
            item_code TEXT,
            description TEXT NOT NULL,
            unit TEXT,
            quantity DOUBLE PRECISION,
            rate DOUBLE PRECISION,
            stated_amount DOUBLE PRECISION,
            computed_amount DOUBLE PRECISION,
            is_total_row INTEGER NOT NULL DEFAULT 0,
            cell_ref TEXT NOT NULL,
            source_snippet TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS findings (
            id SERIAL PRIMARY KEY,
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
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS officers (
            id SERIAL PRIMARY KEY,
            officer_id TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            designation TEXT NOT NULL DEFAULT 'Reviewing Officer',
            region TEXT NOT NULL DEFAULT 'NHAI Regional Office',
            password_hash TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS officer_sessions (
            token TEXT PRIMARY KEY,
            officer_pk INTEGER NOT NULL REFERENCES officers(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS upload_chunks (
            upload_id TEXT NOT NULL,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            chunk_index INTEGER NOT NULL,
            chunk_bytes BYTEA NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (upload_id, chunk_index)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS finding_review_history (
            id SERIAL PRIMARY KEY,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            finding_id INTEGER REFERENCES findings(id) ON DELETE SET NULL,
            finding_key TEXT NOT NULL,
            conclusion_hash TEXT NOT NULL,
            rule_id TEXT NOT NULL,
            severity TEXT NOT NULL,
            title TEXT NOT NULL,
            summary TEXT NOT NULL,
            review_status TEXT NOT NULL,
            officer_note TEXT NOT NULL DEFAULT '',
            reviewed_by TEXT,
            reviewed_at TEXT,
            event_type TEXT NOT NULL,
            superseded_reason TEXT,
            recorded_at TEXT NOT NULL
        )
        """,
    ]

    with psycopg.connect(db_url, row_factory=dict_row) as raw_conn:
        wrapped = _PgConnWrapper(raw_conn)
        # Check the current schema before taking the migration lock.
        schema = wrapped.execute(
            """
            SELECT to_regclass('public.finding_review_history') AS history_table,
                   COUNT(*) AS fact_columns
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'extracted_facts'
                  AND column_name IN ('width_label', 'cell_ref', 'structure_count')
            """
        ).fetchone()
        if schema["history_table"] is not None and schema["fact_columns"] == 3:
            _PG_INITIALIZED = True
            return

        wrapped.execute("SELECT pg_advisory_lock(88421001)")
        try:
            for stmt in ddl_statements:
                wrapped.execute(stmt)
            wrapped.execute("ALTER TABLE extracted_facts ADD COLUMN IF NOT EXISTS width_label TEXT")
            wrapped.execute("ALTER TABLE extracted_facts ADD COLUMN IF NOT EXISTS cell_ref TEXT")
            wrapped.execute("ALTER TABLE extracted_facts ADD COLUMN IF NOT EXISTS structure_count INTEGER")
            from .services.auth import seed_default_officer

            seed_default_officer(wrapped)
            raw_conn.commit()
        finally:
            wrapped.execute("SELECT pg_advisory_unlock(88421001)")
            raw_conn.commit()
    _PG_INITIALIZED = True


def init_db(db_path: Path | None = None) -> None:
    ensure_dirs()
    db_url = get_database_url()
    if db_url and db_path is None:
        _init_postgres(db_url)
        return

    target = db_path or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(target) as conn:
        conn.row_factory = sqlite3.Row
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

            CREATE TABLE IF NOT EXISTS document_blobs (
                document_id INTEGER PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
                content BLOB NOT NULL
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
                width_label TEXT,
                cell_ref TEXT,
                structure_count INTEGER,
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

            CREATE TABLE IF NOT EXISTS upload_chunks (
                upload_id TEXT NOT NULL,
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                chunk_index INTEGER NOT NULL,
                chunk_bytes BLOB NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (upload_id, chunk_index)
            );

            CREATE TABLE IF NOT EXISTS finding_review_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                finding_id INTEGER REFERENCES findings(id) ON DELETE SET NULL,
                finding_key TEXT NOT NULL,
                conclusion_hash TEXT NOT NULL,
                rule_id TEXT NOT NULL,
                severity TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL,
                review_status TEXT NOT NULL,
                officer_note TEXT NOT NULL DEFAULT '',
                reviewed_by TEXT,
                reviewed_at TEXT,
                event_type TEXT NOT NULL,
                superseded_reason TEXT,
                recorded_at TEXT NOT NULL
            );
            """
        )
        conn.execute("BEGIN IMMEDIATE")
        cols = {r[1] for r in conn.execute("PRAGMA table_info(findings)").fetchall()}
        if "reviewed_by" not in cols:
            conn.execute("ALTER TABLE findings ADD COLUMN reviewed_by TEXT")
        fact_columns = {r[1] for r in conn.execute("PRAGMA table_info(extracted_facts)").fetchall()}
        if "width_label" not in fact_columns:
            conn.execute("ALTER TABLE extracted_facts ADD COLUMN width_label TEXT")
        if "cell_ref" not in fact_columns:
            conn.execute("ALTER TABLE extracted_facts ADD COLUMN cell_ref TEXT")
        if "structure_count" not in fact_columns:
            conn.execute("ALTER TABLE extracted_facts ADD COLUMN structure_count INTEGER")

        from .services.auth import seed_default_officer
        seed_default_officer(conn)


@contextmanager
def get_conn(db_path: Path | None = None) -> Iterator[Any]:
    db_url = get_database_url()
    if db_url and db_path is None:
        if not _PG_INITIALIZED:
            _init_postgres(db_url)
        import psycopg
        from psycopg.rows import dict_row

        raw_conn = psycopg.connect(db_url, row_factory=dict_row)
        wrapped = _PgConnWrapper(raw_conn)
        try:
            yield wrapped
            raw_conn.commit()
        except Exception:
            raw_conn.rollback()
            raise
        finally:
            raw_conn.close()
        return

    target = db_path or DB_PATH
    if not target.exists():
        init_db(target)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS upload_chunks (
            upload_id TEXT NOT NULL,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            chunk_index INTEGER NOT NULL,
            chunk_bytes BLOB NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (upload_id, chunk_index)
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS finding_review_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            finding_id INTEGER REFERENCES findings(id) ON DELETE SET NULL,
            finding_key TEXT NOT NULL,
            conclusion_hash TEXT NOT NULL,
            rule_id TEXT NOT NULL,
            severity TEXT NOT NULL,
            title TEXT NOT NULL,
            summary TEXT NOT NULL,
            review_status TEXT NOT NULL,
            officer_note TEXT NOT NULL DEFAULT '',
            reviewed_by TEXT,
            reviewed_at TEXT,
            event_type TEXT NOT NULL,
            superseded_reason TEXT,
            recorded_at TEXT NOT NULL
        );
        """
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def insert_and_get_id(conn: Any, sql: str, params: tuple | list) -> int:
    if getattr(conn, "is_pg", False):
        cur = conn.execute(f"{sql} RETURNING id", params)
        row = cur.fetchone()
        return int(row["id"])
    cur = conn.execute(sql, params)
    return int(cur.lastrowid)


def save_upload_chunk(
    conn: Any,
    upload_id: str,
    project_id: int,
    chunk_index: int,
    chunk_bytes: bytes,
    created_at: str,
) -> None:
    if getattr(conn, "is_pg", False):
        import psycopg

        conn.execute(
            "INSERT INTO upload_chunks (upload_id, project_id, chunk_index, chunk_bytes, created_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (upload_id, chunk_index) DO UPDATE SET chunk_bytes = EXCLUDED.chunk_bytes, created_at = EXCLUDED.created_at",
            (upload_id, project_id, chunk_index, psycopg.Binary(chunk_bytes), created_at),
        )
    else:
        conn.execute(
            "INSERT OR REPLACE INTO upload_chunks (upload_id, project_id, chunk_index, chunk_bytes, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (upload_id, project_id, chunk_index, sqlite3.Binary(chunk_bytes), created_at),
        )


def assemble_upload_chunks(
    conn: Any, upload_id: str, project_id: int, total_chunks: int
) -> Optional[bytes]:
    rows = conn.execute(
        "SELECT chunk_index, chunk_bytes FROM upload_chunks WHERE upload_id = ? AND project_id = ? ORDER BY chunk_index ASC",
        (upload_id, project_id),
    ).fetchall()
    if len(rows) != total_chunks:
        return None
    indices = [int(r["chunk_index"]) for r in rows]
    if indices != list(range(total_chunks)):
        return None
    return b"".join(bytes(r["chunk_bytes"]) for r in rows)


def delete_upload_chunks(conn: Any, upload_id: str) -> None:
    conn.execute("DELETE FROM upload_chunks WHERE upload_id = ?", (upload_id,))


def save_document_blob(conn: Any, document_id: int, content: bytes) -> None:
    if getattr(conn, "is_pg", False):
        import psycopg

        conn.execute(
            "INSERT INTO document_blobs (document_id, content) VALUES (?, ?) "
            "ON CONFLICT (document_id) DO UPDATE SET content = EXCLUDED.content",
            (document_id, psycopg.Binary(content)),
        )
    else:
        conn.execute(
            "INSERT OR REPLACE INTO document_blobs (document_id, content) VALUES (?, ?)",
            (document_id, sqlite3.Binary(content)),
        )


def ensure_local_document_file(conn: Any, doc_row: Any) -> Path:
    """Return local Path to document file, hydrating from DB blob if needed on serverless."""
    path = Path(doc_row["stored_path"])
    if path.exists():
        return path

    blob_row = conn.execute(
        "SELECT content FROM document_blobs WHERE document_id = ?", (doc_row["id"],)
    ).fetchone()
    if not blob_row:
        return path

    ensure_dirs()
    proj_dir = UPLOAD_DIR / f"project_{doc_row['project_id']}"
    proj_dir.mkdir(parents=True, exist_ok=True)
    hydrated_path = proj_dir / path.name
    hydrated_path.write_bytes(bytes(blob_row["content"]))
    return hydrated_path


def row_to_fact(row: Any, doc_map: dict[int, Any]) -> dict[str, Any]:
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
        "width_label": row["width_label"],
        "cell_ref": row["cell_ref"],
        "structure_count": row["structure_count"],
        "revision": row["revision"],
        "confidence": row["confidence"],
        "uncertain": bool(row["uncertain"]),
        "extraction_method": row["extraction_method"],
        "source_snippet": row["source_snippet"],
        "bbox": json.loads(row["bbox_json"]) if row["bbox_json"] else None,
        "officer_corrected": bool(row["officer_corrected"]),
    }


def row_to_finding(row: Any) -> dict[str, Any]:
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
