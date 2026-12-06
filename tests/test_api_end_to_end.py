"""End-to-end FastAPI API workflow tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import make_xlsx_bytes


def test_full_api_workflow(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    # Upload spreadsheet
    xlsx_bytes = make_xlsx_bytes(
        {
            "Orders": [
                ["Reference", "Description", "Due Date", "Status", "Amount", "Owner"],
                ["ORD-100", "Urgent order", "2026-11-25", "Pending", "25000", "Team A"],
                ["ORD-101", "Normal order", "2026-12-30", "Completed", "450", "Team B"],
            ]
        }
    )
    up_res = client.post(
        "/api/upload",
        files={
            "file": (
                "orders.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert up_res.status_code == 200
    insp = up_res.json()
    sid = insp["session_id"]
    assert insp["row_count"] == 2

    # Process
    mapping = {
        s["business_field"]: s["suggested_column"]
        for s in insp["mapping_suggestions"]
    }
    proc_res = client.post(
        f"/api/sessions/{sid}/process",
        json={
            "mapping": mapping,
            "rules": {"processing_date": "2026-12-06"},
        },
    )
    assert proc_res.status_code == 200
    proc = proc_res.json()
    assert proc["summary"]["records_with_exceptions"] == 1
    assert proc["summary"]["total_exception_instances"] == 2  # Overdue + High Value

    # Update exception review
    rev_res = client.patch(
        f"/api/sessions/{sid}/exceptions/2",
        json={"review_status": "Approved", "reviewer_comment": "Checked with Team A"},
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["review_status"] == "Approved"

    # Approve status note
    note_res = client.post(
        f"/api/sessions/{sid}/note",
        json={"action": "approve", "content": proc["status_note"]["original_draft"] + "\n\nReviewed by Ops Lead."},
    )
    assert note_res.status_code == 200
    assert note_res.json()["approval_status"] == "Approved"

    # Exports
    for kind, expected_ct in (
        ("excel", "spreadsheetml.sheet"),
        ("pdf", "application/pdf"),
        ("status-note", "text/plain"),
        ("summary-csv", "text/csv"),
        ("summary-json", "application/json"),
    ):
        exp = client.get(f"/api/sessions/{sid}/export/{kind}")
        assert exp.status_code == 200
        assert expected_ct in exp.headers["content-type"]
        assert len(exp.content) > 50

    # Invalid session returns 404 without stack trace
    bad_sess = client.get("/api/sessions/nonexistent/export/pdf")
    assert bad_sess.status_code == 404
