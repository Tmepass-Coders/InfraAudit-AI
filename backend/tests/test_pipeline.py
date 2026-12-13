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


def test_odd_chainage_and_unit_edge_cases():
    from app.services.normalizer import (
        normalize_chainage,
        normalize_length_to_meters,
        normalize_structure_type,
    )

    assert normalize_chainage("0+050") == (50.0, "0+050")
    assert normalize_chainage("km 141.800") == (141800.0, "141+800")
    assert normalize_chainage("Ch: 14 + 025") == (14025.0, "14+025")
    assert normalize_chainage("near village") == (None, None)

    assert normalize_length_to_meters("850 cm") == 8.5
    assert normalize_length_to_meters("12500 mm") == 12.5
    assert normalize_length_to_meters("3 x 12.0 mtrs") == 36.0
    assert normalize_length_to_meters("N/A") is None

    assert normalize_structure_type("Light Vehicular Underpass") == "lvup"
    assert normalize_structure_type("LVUP") == "lvup"
    assert normalize_structure_type("Bus Shelter", strict=True) is None


def test_multipage_table_extraction():
    from app.parsers.pdf_parser import ParsedPDF, ParsedPDFPage, ParsedTable
    from app.services.extractor import extract_facts_from_pdf

    headers = ["Structure ID", "Structure Type", "Chainage", "Span", "Carriageway Width"]
    p1 = ParsedPDFPage(
        page_number=1,
        width=595.0,
        height=842.0,
        text="Appendix Structures",
        tables=[
            ParsedTable(
                page_number=1,
                table_index=1,
                headers=headers,
                rows=[["MNB-01", "Minor Bridge", "12+400", "20 m", "11.0 m"]],
            )
        ],
    )
    p2 = ParsedPDFPage(
        page_number=2,
        width=595.0,
        height=842.0,
        text="Appendix Structures (contd.)",
        tables=[
            ParsedTable(
                page_number=2,
                table_index=1,
                headers=headers,
                rows=[["VUP-02", "VUP", "18+650", "30 m", "12.0 m"]],
            )
        ],
    )
    parsed = ParsedPDF(
        filename="multipage_schedule.pdf",
        page_count=2,
        pages=[p1, p2],
        parse_method="pymupdf+pdfplumber",
    )
    facts = extract_facts_from_pdf(parsed)
    assert [(f.structure_id, f.page_number, f.chainage_m) for f in facts] == [
        ("MNB-01", 1, 12400.0),
        ("VUP-02", 2, 18650.0),
    ]


def test_raster_pdf_emits_explicit_ocr_warning(isolated_env):
    import pymupdf

    client, tmp_dir = isolated_env
    raster_pdf = tmp_dir / "scanned_gad.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 100), False)
    pix.clear_with(245)
    page.insert_image(pymupdf.Rect(40, 40, 240, 140), pixmap=pix)
    doc.save(raster_pdf)
    doc.close()

    headers = _login_demo(client)
    proj_id = client.post(
        "/api/projects", json={"name": "Raster GAD Check", "highway_code": "NH-48"}
    , headers=headers).json()["id"]
    with raster_pdf.open("rb") as fh:
        up = client.post(
            f"/api/projects/{proj_id}/documents",
            data={"doc_type": "gad_drawing", "revision": "R1"},
            files={"file": ("scanned_gad.pdf", fh, "application/pdf")},
            headers=headers,
        )
    assert up.status_code == 200

    proc = client.post(f"/api/projects/{proj_id}/process", headers=headers)
    assert proc.status_code == 200

    docs = client.get(f"/api/projects/{proj_id}/documents", headers=headers).json()
    assert "ocr_candidates=1" in (docs[0]["parse_method"] or "")

    findings = client.get(f"/api/projects/{proj_id}/findings", headers=headers).json()
    assert any(
        f["rule_id"] == "CORE-005" and "Scanned / raster PDF pages" in f["title"]
        for f in findings
    )


def test_auth_cookie_bearer_and_rejects_query_token(isolated_env):
    client, _ = isolated_env

    # Unauthenticated fails
    assert client.get("/api/projects").status_code == 401

    login_resp = client.post(
        "/api/auth/login",
        json={"officer_id": "NHAI-OFF-001", "password": "nhai-demo-2026"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["token"]
    assert login_resp.cookies.get("infraaudit_session") == token

    # Cookie auth works without Authorization header
    demo = client.post("/api/demo/load")
    assert demo.status_code == 200
    pid = demo.json()["project_id"]

    pdf_resp = client.get(f"/api/projects/{pid}/export?format=pdf")
    assert pdf_resp.status_code == 200 and pdf_resp.content[:4] == b"%PDF"

    # Logout clears session cookie & invalidates session
    out_resp = client.post("/api/auth/logout")
    assert out_resp.status_code == 200

    # Passing token via ?token= query parameter must NOT authenticate
    client.cookies.clear()
    q_resp = client.get(f"/api/projects?token={token}")
    assert q_resp.status_code == 401

    # Even with a fresh token, query parameter ?token= is rejected
    fresh_token = client.post(
        "/api/auth/login",
        json={"officer_id": "NHAI-OFF-001", "password": "nhai-demo-2026"},
    ).json()["token"]
    client.cookies.clear()
    assert client.get(f"/api/projects?token={fresh_token}").status_code == 401
    assert (
        client.get(
            "/api/projects", headers={"Authorization": f"Bearer {fresh_token}"}
        ).status_code
        == 200
    )


def test_revision_mismatch_flag():
    from app.services.validator import run_validation

    docs = [
        {"id": 1, "filename": "dpr.pdf", "doc_type": "dpr_report", "revision": "R1"},
        {"id": 2, "filename": "gad.pdf", "doc_type": "gad_drawing", "revision": "R2"},
    ]
    findings = run_validation([], [], docs)
    next3 = [f for f in findings if f.rule_id == "NEXT-003"]
    assert len(next3) == 1
    assert "R1" in next3[0].summary and "R2" in next3[0].summary


def test_pdf_parser_falls_back_when_pdfplumber_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import pymupdf
    from app.parsers import pdf_parser

    pdf_path = tmp_path / "cad_export.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Minor Bridge MNB-05 at Chainage 14+200 Width 12.0 m")
    doc.save(pdf_path)
    doc.close()

    def _boom(*_args, **_kwargs):
        raise RuntimeError("Invalid dictionary construct")

    monkeypatch.setattr(pdf_parser.pdfplumber, "open", _boom)
    parsed = pdf_parser.parse_pdf(pdf_path)
    assert parsed.page_count == 1
    assert parsed.parse_method == "pymupdf"
    assert "MNB-05" in parsed.pages[0].text


def test_boq_parser_skips_column_index_subheader_and_dimension_totals(tmp_path: Path):
    import openpyxl
    from app.parsers.boq_parser import parse_boq_excel

    xlsx_path = tmp_path / "nhai_boq.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "ABS Retaining"
    ws.append(["Sr. No.", "Quantity", "Unit", "Description of Items", "Rate", "Amount"])
    ws.append([1, 2, 3, 4, 5, 7])
    ws.append([1, 10, "Cum", "PCC M15 Foundation", 5000, 50000])
    ws.append([None, None, None, "Total Barrel Length", None, 12.5])
    ws.append([None, None, None, "Total Amount", None, 50000])
    wb.save(xlsx_path)

    rows, sheets = parse_boq_excel(xlsx_path)
    assert sheets == 1
    descs = [r.description for r in rows]
    assert "4" not in descs
    total_descs = [r.description for r in rows if r.is_total_row]
    assert total_descs == ["Total Amount"]


def test_chunked_upload_reassembles_and_processes_pdf(isolated_env):
    client, fixtures_dir = isolated_env
    headers = _login_demo(client)

    proj_id = client.post(
        "/api/projects",
        json={"name": "Chunked Upload Test", "highway_code": "NH-48"},
        headers=headers,
    ).json()["id"]

    pdf_bytes = (fixtures_dir / "synthetic_dpr_report.pdf").read_bytes()
    split_at = len(pdf_bytes) // 2
    parts = [pdf_bytes[:split_at], pdf_bytes[split_at:]]
    upload_id = "test-chunked-001"

    for idx, part in enumerate(parts):
        resp = client.post(
            f"/api/projects/{proj_id}/documents/chunks",
            data={"upload_id": upload_id, "chunk_index": idx, "total_chunks": len(parts)},
            files={"chunk": (f"dpr.pdf.part{idx}", part, "application/octet-stream")},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text

    # Reject incomplete chunk count
    bad = client.post(
        f"/api/projects/{proj_id}/documents/complete",
        json={
            "upload_id": upload_id,
            "filename": "synthetic_dpr_report.pdf",
            "doc_type": "dpr_report",
            "revision": "R1",
            "total_chunks": 3,
        },
        headers=headers,
    )
    assert bad.status_code == 400

    done = client.post(
        f"/api/projects/{proj_id}/documents/complete",
        json={
            "upload_id": upload_id,
            "filename": "synthetic_dpr_report.pdf",
            "doc_type": "dpr_report",
            "revision": "R1",
            "total_chunks": len(parts),
        },
        headers=headers,
    )
    assert done.status_code == 200, done.text
    doc_id = done.json()["id"]

    # Assembled PDF must process and render page preview
    proc = client.post(f"/api/projects/{proj_id}/process", headers=headers)
    assert proc.status_code == 200 and proc.json()["facts_extracted"] >= 1
    prev = client.get(
        f"/api/projects/{proj_id}/documents/{doc_id}/pages/1/preview", headers=headers
    )
    assert prev.status_code == 200 and prev.content[:4] == b"\x89PNG"
