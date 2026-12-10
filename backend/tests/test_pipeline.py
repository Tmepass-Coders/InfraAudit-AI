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


def test_end_to_end_pipeline(isolated_env):
    client, fixtures_dir = isolated_env

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    proj_resp = client.post(
        "/api/projects",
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
                data=data,
                files={"file": (path.name, fh, "application/octet-stream")},
            )
            assert resp.status_code == 200

    proc = client.post(f"/api/projects/{project_id}/process")
    assert proc.status_code == 200
    proc_json = proc.json()
    assert proc_json["documents_processed"] == 4
    assert proc_json["facts_extracted"] >= 5
    assert proc_json["boq_items_parsed"] == 3

    findings = client.get(f"/api/projects/{project_id}/findings").json()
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

    # Officer review update
    first_finding_id = findings[0]["id"]
    rev_resp = client.patch(
        f"/api/findings/{first_finding_id}/review",
        json={"review_status": "accepted", "officer_note": "Confirmed width discrepancy with design wing."},
    )
    assert rev_resp.status_code == 200
    assert rev_resp.json()["review_status"] == "accepted"

    # Officer corrects a fact and revalidates
    facts = client.get(f"/api/projects/{project_id}/facts").json()
    sched_mnb = [f for f in facts if f["doc_type"] == "technical_schedule" and f["structure_id"] == "MNB-01"][0]
    patch_resp = client.patch(f"/api/facts/{sched_mnb['id']}", json={"width_raw": "7.5 m"})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["width_m"] == 7.5
    assert patch_resp.json()["officer_corrected"] is True

    reval = client.post(f"/api/projects/{project_id}/revalidate")
    assert reval.status_code == 200
    updated_findings = client.get(f"/api/projects/{project_id}/findings").json()
    assert "CORE-001" not in {f["rule_id"] for f in updated_findings}

    # Export PDF report
    pdf_resp = client.get(f"/api/projects/{project_id}/export?format=pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content[:4] == b"%PDF"
