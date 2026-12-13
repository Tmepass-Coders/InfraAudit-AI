from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from generate_fixtures import generate_all  # noqa: E402


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    db_path = data_dir / "test_infraaudit.db"
    monkeypatch.setenv("INFRAAUDIT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("INFRAAUDIT_DB_PATH", str(db_path))
    monkeypatch.setenv("INFRAAUDIT_ENABLE_OLLAMA", "false")

    # Reload config & db-dependent modules with temp paths
    import importlib
    from app import config, db, main

    importlib.reload(config)
    importlib.reload(db)
    importlib.reload(main)
    db.init_db(db_path)

    fixtures_dir = tmp_path / "fixtures"
    import generate_fixtures as gf

    monkeypatch.setattr(gf, "FIXTURE_DIR", fixtures_dir)
    generate_all()
    return TestClient(main.app), fixtures_dir


def test_normalizers():
    from app.services.normalizer import (
        normalize_chainage,
        normalize_length_to_meters,
        normalize_structure_type,
    )

    assert normalize_chainage("12+450") == (12450.0, "12+450")
    assert normalize_chainage("Km 12.450") == (12450.0, "12+450")
    assert normalize_chainage("CH 14+200") == (14200.0, "14+200")
    assert normalize_length_to_meters("7500 mm") == 7.5
    assert normalize_length_to_meters("2 x 4.0 m") == 8.0
    assert normalize_structure_type("MNB") == "minor_bridge"
    assert normalize_structure_type("RCC Box Culvert") == "box_culvert"


def _login_demo(client: TestClient) -> dict[str, str]:
    resp = client.post(
        "/api/auth/login",
        json={"officer_id": "NHAI-OFF-001", "password": "nhai-demo-2026"},
    )
    assert resp.status_code == 200
    token = resp.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_officer_auth_flow(isolated_env):
    client, _ = isolated_env

    # Unauthenticated access to protected routes must fail
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/auth/me").status_code == 401

    # Demo officer login
    bad = client.post("/api/auth/login", json={"officer_id": "NHAI-OFF-001", "password": "wrong"})
    assert bad.status_code == 401

    headers = _login_demo(client)
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["officer_id"] == "NHAI-OFF-001"

    # Register a new officer
    reg = client.post(
        "/api/auth/register",
        json={
            "officer_id": "NHAI-OFF-009",
            "full_name": "R. Verma",
            "designation": "Project Director",
            "region": "RO Jaipur",
            "password": "secure-password-1",
        },
    )
    assert reg.status_code == 200
    reg_token = reg.json()["token"]
    assert reg.json()["officer"]["officer_id"] == "NHAI-OFF-009"

    # Logout invalidates token
    assert client.post("/api/auth/logout", headers={"Authorization": f"Bearer {reg_token}"}).status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {reg_token}"}).status_code == 401


def test_end_to_end_pipeline(isolated_env):
    client, fixtures_dir = isolated_env
    headers = _login_demo(client)
    token = headers["Authorization"].split(" ", 1)[1]

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    proj_resp = client.post(
        "/api/projects",
        headers=headers,
        json={"name": "NH-48 Synthetic Validation", "highway_code": "NH-48", "description": "Day 1 test"},
    )
    assert proj_resp.status_code == 200
    project_id = proj_resp.json()["id"]

    uploads = [
        ("dpr_report", "R1", fixtures_dir / "synthetic_dpr_report.pdf"),
        ("technical_schedule", "R1", fixtures_dir / "synthetic_technical_schedule.pdf"),
        ("gad_drawing", None, fixtures_dir / "synthetic_gad_drawing.pdf"),
        ("boq", "R1", fixtures_dir / "synthetic_boq.xlsx"),
    ]
    for doc_type, rev, path in uploads:
        with path.open("rb") as fh:
            data = {"doc_type": doc_type}
            if rev:
                data["revision"] = rev
            resp = client.post(
                f"/api/projects/{project_id}/documents",
                headers=headers,
                data=data,
                files={"file": (path.name, fh, "application/octet-stream")},
            )
            assert resp.status_code == 200

    proc = client.post(f"/api/projects/{project_id}/process", headers=headers)
    assert proc.status_code == 200
    proc_json = proc.json()
    assert proc_json["documents_processed"] == 4
    assert proc_json["facts_extracted"] >= 5
    assert proc_json["boq_items_parsed"] == 3

    findings = client.get(f"/api/projects/{project_id}/findings", headers=headers).json()
    rule_ids = {f["rule_id"] for f in findings}

    # Width mismatch (7.5 m vs 7.0 m), missing VUP-01 in schedule, duplicate BC-01, BOQ line + total, revision R1 vs R2
    assert "CORE-001" in rule_ids
    assert "CORE-003" in rule_ids
    assert "CORE-004" in rule_ids
    assert "NEXT-001" in rule_ids
    assert "NEXT-002" in rule_ids
    assert "NEXT-003" in rule_ids
    # Unverified IRC rule must stay disabled
    assert "ADV-IRC-001" not in rule_ids

    # Officer review update records reviewed_by
    first_finding_id = findings[0]["id"]
    rev_resp = client.patch(
        f"/api/findings/{first_finding_id}/review",
        headers=headers,
        json={"review_status": "accepted", "officer_note": "Confirmed width discrepancy with design wing."},
    )
    assert rev_resp.status_code == 200
    assert rev_resp.json()["review_status"] == "accepted"
    assert "NHAI-OFF-001" in (rev_resp.json()["reviewed_by"] or "")

    # Officer corrects a fact and revalidates
    facts = client.get(f"/api/projects/{project_id}/facts", headers=headers).json()
    sched_mnb = [f for f in facts if f["doc_type"] == "technical_schedule" and f["structure_id"] == "MNB-01"][0]
    patch_resp = client.patch(f"/api/facts/{sched_mnb['id']}", headers=headers, json={"width_raw": "7.5 m"})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["width_m"] == 7.5
    assert patch_resp.json()["officer_corrected"] is True

    reval = client.post(f"/api/projects/{project_id}/revalidate", headers=headers)
    assert reval.status_code == 200
    updated_findings = client.get(f"/api/projects/{project_id}/findings", headers=headers).json()
    assert "CORE-001" not in {f["rule_id"] for f in updated_findings}

    # Export PDF report using ?token= query auth (browser download flow)
    pdf_resp = client.get(f"/api/projects/{project_id}/export?format=pdf&token={token}")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content[:4] == b"%PDF"

    # Highlighted PNG page preview using ?token= query auth (browser <img> flow)
    docs = client.get(f"/api/projects/{project_id}/documents", headers=headers).json()
    dpr_doc = [d for d in docs if d["doc_type"] == "dpr_report"][0]
    prev_resp = client.get(
        f"/api/projects/{project_id}/documents/{dpr_doc['id']}/pages/1/preview?x0=50&y0=50&x1=300&y1=150&token={token}"
    )
    assert prev_resp.status_code == 200
    assert prev_resp.content[:8] == b"\x89PNG\r\n\x1a\n"

    # BOQ inspector & rules manifest
    boq_resp = client.get(f"/api/projects/{project_id}/boq", headers=headers)
    assert boq_resp.status_code == 200
    boq_items = boq_resp.json()
    assert len(boq_items) == 3
    assert any(item["arithmetic_mismatch"] for item in boq_items)

    rules_resp = client.get("/api/rules")
    assert rules_resp.status_code == 200
    assert rules_resp.json()["version"] == "1.0.0"

    # Delete document & project cleanup
    del_doc = client.delete(f"/api/projects/{project_id}/documents/{dpr_doc['id']}", headers=headers)
    assert del_doc.status_code == 200
    del_proj = client.delete(f"/api/projects/{project_id}", headers=headers)
    assert del_proj.status_code == 200


def test_demo_loader(isolated_env, monkeypatch: pytest.MonkeyPatch):
    client, fixtures_dir = isolated_env
    headers = _login_demo(client)
    from app import main

    monkeypatch.setattr(main, "BASE_DIR", fixtures_dir.parent)
    # Copy generated temp fixtures into BASE_DIR / fixtures / synthetic if needed
    expected_dir = fixtures_dir.parent / "fixtures" / "synthetic"
    expected_dir.mkdir(parents=True, exist_ok=True)
    for f in list(fixtures_dir.iterdir()):
        if f.is_file():
            (expected_dir / f.name).write_bytes(f.read_bytes())

    resp = client.post("/api/demo/load", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["documents_processed"] == 4
    assert body["findings_generated"] >= 6


def test_chainage_and_type_mismatch_rules():
    from app.services.validator import run_validation

    docs = [
        {"id": 1, "filename": "dpr.pdf", "doc_type": "dpr_report", "revision": "R1"},
        {"id": 2, "filename": "sched.pdf", "doc_type": "technical_schedule", "revision": "R1"},
    ]
    facts = [
        {
            "document_id": 1,
            "document_name": "dpr.pdf",
            "doc_type": "dpr_report",
            "page_number": 5,
            "structure_id": "MNB-02",
            "structure_type": "minor_bridge",
            "chainage_raw": "22+100",
            "chainage_m": 22100.0,
            "span_raw": "20 m",
            "span_m": 20.0,
            "width_raw": "7.5 m",
            "width_m": 7.5,
            "revision": "R1",
            "source_snippet": "MNB-02 Minor Bridge at 22+100",
            "bbox": None,
            "uncertain": False,
        },
        {
            "document_id": 2,
            "document_name": "sched.pdf",
            "doc_type": "technical_schedule",
            "page_number": 2,
            "structure_id": "MNB-02",
            "structure_type": "box_culvert",
            "chainage_raw": "22+180",
            "chainage_m": 22180.0,
            "span_raw": "20 m",
            "span_m": 20.0,
            "width_raw": "7.5 m",
            "width_m": 7.5,
            "revision": "R1",
            "source_snippet": "MNB-02 Box Culvert at 22+180",
            "bbox": None,
            "uncertain": False,
        },
    ]
    findings = run_validation(facts, [], docs)
    rule_ids = {f.rule_id for f in findings}
    assert "CORE-006" in rule_ids
    assert "CORE-007" in rule_ids


def test_non_structure_facility_tables_ignored():
    from app.parsers.pdf_parser import ParsedPDF, ParsedPDFPage, ParsedTable
    from app.services.extractor import extract_facts_from_pdf

    page = ParsedPDFPage(
        page_number=12,
        width=595.0,
        height=842.0,
        text="Transverse Markings",
        tables=[
            ParsedTable(
                page_number=12,
                table_index=1,
                headers=["Type", "Location", "Width", "Length", "No."],
                rows=[
                    ["STOP", "Junction", "2.05", "1.25", "57"],
                    ["Triangular", "Speed Breaker", "0.5", "1.0", "57"],
                ],
            ),
            ParsedTable(
                page_number=12,
                table_index=2,
                headers=["Sr. No.", "Road Signs", "Number", "Remarks"],
                rows=[["1", "Stop signs", "68", "At Minor Intersections"]],
            ),
        ],
    )
    parsed = ParsedPDF(filename="schedule_c.pdf", page_count=1, pages=[page], parse_method="pymupdf+pdfplumber")
    facts = extract_facts_from_pdf(parsed)
    assert facts == []
