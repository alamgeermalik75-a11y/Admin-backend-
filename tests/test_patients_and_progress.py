from fastapi.testclient import TestClient

def test_list_patients_and_get_details(client: TestClient, admin_headers):
    response = client.get("/api/v1/admin/patients", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()
    assert "items" in data
    assert data["total"] >= 2

    # Get single patient
    single_resp = client.get("/api/v1/admin/patients/pat-001", headers=admin_headers)
    assert single_resp.status_code == 200
    assert single_resp.json()["patient_uid"] == "pat-001"
    assert single_resp.json()["child_name"] == "Zayd Ahmed"

def test_patient_pakistan_phone_validation(client: TestClient, admin_headers):
    # Valid Pakistan phone format: 03001234567
    valid_payload = {
        "parent_name": "Tariq Mahmood",
        "child_name": "Ayaan Mahmood",
        "age": 7,
        "phone": "03001234567"
    }
    resp = client.post("/api/v1/admin/patients", json=valid_payload, headers=admin_headers)
    assert resp.status_code == 201
    assert resp.json()["phone"] == "+923001234567"

    # Invalid phone format
    invalid_payload = {
        "parent_name": "Tariq Mahmood",
        "child_name": "Ayaan Mahmood",
        "age": 7,
        "phone": "12345"
    }
    bad_resp = client.post("/api/v1/admin/patients", json=invalid_payload, headers=admin_headers)
    assert bad_resp.status_code == 422

def test_update_patient_profile(client: TestClient, admin_headers):
    payload = {
        "parent_name": "Bilal Ahmed Updated",
        "child_name": "Zayd Ahmed Updated",
        "age": 7,
        "phone": "+923335551234"
    }
    resp = client.patch("/api/v1/admin/patients/pat-001/profile", json=payload, headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["parent_name"] == "Bilal Ahmed Updated"

def test_update_focus_sound(client: TestClient, admin_headers):
    resp = client.patch("/api/v1/admin/patients/pat-001/focus-sound", json={"focus_sound": "pay"}, headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["focus_sound"] == "pay"

    # Invalid Urdu alphabet
    bad_resp = client.patch("/api/v1/admin/patients/pat-001/focus-sound", json={"focus_sound": "invalid_xyz"}, headers=admin_headers)
    assert bad_resp.status_code == 400

def test_read_progress_summary_and_period(client: TestClient, admin_headers):
    resp = client.get("/api/v1/admin/patients/pat-001/progress", headers=admin_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["patient_uid"] == "pat-001"
    assert "categories" in data
    assert "alphabets" in data

    # Daily progress
    daily_resp = client.get("/api/v1/admin/patients/pat-001/progress/daily", headers=admin_headers)
    assert daily_resp.status_code == 200
    assert len(daily_resp.json()["data"]) == 7

def test_controlled_progress_correction_super_admin_vs_normal_admin(client: TestClient, super_admin_headers, admin_headers):
    corr_payload = {
        "alphabet_name": "bay",
        "level_key": "level_1",
        "category": "Words",
        "item_id": "bay_word_billi",
        "corrected_score": 95.0,
        "reason": "Audio recording reviewed by Senior Clinical Lead - speech articulation verified."
    }

    # Normal Admin must be denied (403 Forbidden)
    denied_resp = client.post("/api/v1/admin/patients/pat-001/progress/correction", json=corr_payload, headers=admin_headers)
    assert denied_resp.status_code == 403
    assert "Super Administrator privilege is required" in denied_resp.json()["detail"]

    # Super Admin must be allowed (200 OK)
    allowed_resp = client.post("/api/v1/admin/patients/pat-001/progress/correction", json=corr_payload, headers=super_admin_headers)
    assert allowed_resp.status_code == 200
    assert allowed_resp.json()["corrected_score"] == 95.0
    assert "correction_id" in allowed_resp.json()
