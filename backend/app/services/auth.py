from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from . import __name__ as _pkg  # noqa: F401
from ..db import utc_now

SESSION_TTL_HOURS = 24
DEMO_OFFICER_ID = "NHAI-OFF-001"
DEMO_OFFICER_PASSWORD = "nhai-demo-2026"


def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 120_000
    )
    return f"{salt_hex}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt_hex, expected_hex = stored_hash.split("$", 1)
    candidate = hash_password(password, salt=salt_hex)
    return hmac.compare_digest(candidate, f"{salt_hex}${expected_hex}")


def seed_default_officer(conn: Any) -> None:
    count = conn.execute("SELECT COUNT(*) AS cnt FROM officers").fetchone()["cnt"]
    if count == 0:
        conn.execute(
            """
            INSERT INTO officers (officer_id, full_name, designation, region, password_hash, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT (officer_id) DO NOTHING
            """,
            (
                DEMO_OFFICER_ID,
                "A. K. Sharma",
                "DGM (Technical)",
                "HQ / Technical Appraisal Wing",
                hash_password(DEMO_OFFICER_PASSWORD),
                utc_now(),
            ),
        )


def row_to_officer(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "officer_id": row["officer_id"],
        "full_name": row["full_name"],
        "designation": row["designation"],
        "region": row["region"],
        "created_at": row["created_at"],
    }


def create_session(conn: Any, officer_pk: int) -> str:
    token = secrets.token_urlsafe(32)
    now_dt = datetime.now(timezone.utc)
    expires_dt = now_dt + timedelta(hours=SESSION_TTL_HOURS)
    conn.execute(
        "INSERT INTO officer_sessions (token, officer_pk, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (token, officer_pk, now_dt.isoformat(), expires_dt.isoformat()),
    )
    return token


def resolve_session(conn: Any, token: str) -> Optional[dict[str, Any]]:
    if not token:
        return None
    row = conn.execute(
        """
        SELECT o.*, s.expires_at
        FROM officer_sessions s
        JOIN officers o ON o.id = s.officer_pk
        WHERE s.token = ? AND o.is_active = 1
        """,
        (token,),
    ).fetchone()
    if not row:
        return None
    if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
        conn.execute("DELETE FROM officer_sessions WHERE token = ?", (token,))
        return None
    return row_to_officer(row)
