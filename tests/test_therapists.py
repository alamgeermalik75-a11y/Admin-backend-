from fastapi.testclient import TestClient

def test_list_therapists(client: TestClient, admin_headers):
    response = client.get("/api/v1/admin/therapists", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert "items" in data
    assert data["total"] >= 2

def _db_therapist(fake, therapist_id, status="pending", doctor_code=None, **extra):
    row = {"id": therapist_id, "full_name": "Dr. Usman Tariq", "email": "usman.tariq@lahore-speech.pk",
           "status": status, "doctor_code": doctor_code, **extra}
    fake.rows("therapists").append(row)
    return row

def test_approve_persists_to_database_and_generates_doctor_code(client: TestClient, admin_headers, fake_supabase):
    row = _db_therapist(fake_supabase, "th-002")  # seeded pending therapist without a doctor code

    approve_resp = client.post("/api/v1/admin/therapists/th-002/approve", json={"reason": "Degree verified"}, headers=admin_headers)
    assert approve_resp.status_code == 200
    app_data = approve_resp.json()
    assert app_data["status"] == "approved"
    assert app_data["doctor_code"].startswith("SPK-")

    # Stored in public.therapists (what the Therapist App reads)
    assert row["status"] == "approved"
    assert row["doctor_code"] == app_data["doctor_code"]

    get_resp = client.get("/api/v1/admin/therapists/th-002", headers=admin_headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["status"] == "approved"
    assert get_resp.json()["doctor_code"] == app_data["doctor_code"]

def test_approve_keeps_existing_doctor_code(client: TestClient, admin_headers, fake_supabase):
    row = _db_therapist(fake_supabase, "th-002", doctor_code="DOC-77")
    from app.db.database import db
    db.therapists["th-002"]["doctor_code"] = "DOC-77"
    resp = client.post("/api/v1/admin/therapists/th-002/approve", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["doctor_code"] == "DOC-77"
    assert row["doctor_code"] == "DOC-77"

def test_approve_of_therapist_missing_from_database_is_refused(client: TestClient, admin_headers):
    # A therapist that only exists in memory (never stored in Supabase) cannot be approved
    resp = client.post("/api/v1/admin/therapists/th-002/approve", headers=admin_headers)
    assert resp.status_code == 404

def test_reject_stores_reason_and_deactivate_is_unsupported(client: TestClient, admin_headers, fake_supabase):
    row = _db_therapist(fake_supabase, "th-002")

    rej_resp = client.post("/api/v1/admin/therapists/th-002/reject", json={"reason": "Incomplete license details"}, headers=admin_headers)
    assert rej_resp.status_code == 200
    assert rej_resp.json()["status"] == "rejected"
    assert rej_resp.json()["rejection_reason"] == "Incomplete license details"
    assert row["status"] == "rejected"

    # The reason is kept in admin_activity_logs (therapists has no reason column)
    logs = client.get("/api/v1/admin/audit-logs?action=therapist:reject", headers=admin_headers).json()["items"]
    assert logs and logs[0]["entity_id"] == "th-002"

    # therapists.status only allows pending/approved/rejected: deactivation is not possible
    deact_resp = client.post("/api/v1/admin/therapists/th-002/deactivate", json={"reason": "Account closed"}, headers=admin_headers)
    assert deact_resp.status_code == 400

def test_remove_therapist_deletes_sessions_and_unlinks_patients(client: TestClient, admin_headers, fake_supabase):
    _db_therapist(fake_supabase, "th-001", status="approved", doctor_code="SPK-1001")
    fake_supabase.rows("patients").append({"id": "link-1", "doctor_id": "th-001", "name": "Zayd", "patient_uid": "pat-001"})
    fake_supabase.rows("appointments").append({"id": 1, "doctor_id": "th-001", "patient_uid": "pat-001"})
    fake_supabase.rows("availability").append({"id": 1, "doctor_id": "th-001", "day": "mon"})
    fake_supabase.rows("profiles").append({"id": 1, "patient_uid": "pat-001", "child_name": "Zayd"})

    response = client.delete("/api/v1/admin/therapists/th-001", headers=admin_headers)
    assert response.status_code == 200
    assert response.json()["removed_rows"]["patients"] == 1

    assert fake_supabase.rows("therapists") == []
    assert fake_supabase.rows("patients") == []
    assert fake_supabase.rows("appointments") == []
    assert fake_supabase.rows("availability") == []
    assert len(fake_supabase.rows("profiles")) == 1  # the child's own profile is untouched

    assert client.get("/api/v1/admin/therapists/th-001", headers=admin_headers).status_code == 404

def test_failed_database_write_is_reported_and_not_applied(client: TestClient, admin_headers, fake_supabase, monkeypatch):
    from app.db import supabase_client
    from app.db.database import db

    def boom(*args, **kwargs):
        raise supabase_client.SupabaseError("connection refused")
    monkeypatch.setattr(supabase_client.supabase_strict, "update", boom)

    resp = client.post("/api/v1/admin/therapists/th-002/approve", headers=admin_headers)
    assert resp.status_code == 502
    assert db.therapists["th-002"]["status"] == "pending"

def test_update_therapist_saves_database_columns(client: TestClient, admin_headers, fake_supabase):
    row = _db_therapist(fake_supabase, "th-001", status="approved", doctor_code="SPK-1001")
    resp = client.patch("/api/v1/admin/therapists/th-001", json={
        "phone": "03001112233", "qualification": "MS SLP", "consultation_fee": 2500,
        "languages_spoken": "Urdu, English", "years_of_experience": 6}, headers=admin_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["qualification"] == "MS SLP"
    assert body["consultation_fee"] == 2500
    assert body["languages_spoken"] == "Urdu, English"
    assert row["qualification"] == "MS SLP" and row["consultation_fee"] == 2500 and row["years_of_experience"] == 6
