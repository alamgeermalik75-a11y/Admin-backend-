"""
End-to-end tests for live user/therapist management against an in-memory fake of Supabase
(shaped like the real tables in speecheasy_exact_schema.sql).
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.db.database import db
from app.db.live_sync import refresh_live_data

NOW = datetime.now(timezone.utc)
U1 = "11111111-1111-1111-1111-111111111111"   # parent with profile, linked to therapist by parent_email
U2 = "22222222-2222-2222-2222-222222222222"   # parent with profile, not linked
U3 = "33333333-3333-3333-3333-333333333333"   # signed up, never created a profile
U4 = "44444444-4444-4444-4444-444444444444"   # profile only (users row already deleted)
ADMIN = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
T1 = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
T2 = "cccccccc-cccc-cccc-cccc-cccccccccccc"


def iso(dt):
    return dt.isoformat()


def seed(fake):
    fake.tables.update({
        "users": [
            {"id": U1, "email": "amna@example.pk", "role": "patient", "auth_provider": "google", "is_active": True, "is_verified": True, "created_at": iso(NOW - timedelta(days=30)), "updated_at": iso(NOW - timedelta(days=30)), "password_hash": "secret"},
            {"id": U2, "email": "bilal@example.pk", "role": "patient", "auth_provider": "password", "is_active": True, "is_verified": True, "created_at": iso(NOW - timedelta(days=20)), "updated_at": iso(NOW - timedelta(days=20))},
            {"id": U3, "email": "new@example.pk", "role": "patient", "auth_provider": "password", "is_active": True, "is_verified": False, "created_at": iso(NOW), "updated_at": iso(NOW)},
            {"id": ADMIN, "email": "admin@example.pk", "role": "admin", "is_active": True, "created_at": iso(NOW), "updated_at": iso(NOW)},
        ],
        "profiles": [
            {"id": 1, "patient_uid": U1, "parent_name": "Amna", "child_name": "Hadi", "age": 6, "phone": "03001234567", "doctor_uid": None, "created_at": iso(NOW - timedelta(days=30)), "updated_at": iso(NOW - timedelta(days=2))},
            {"id": 2, "patient_uid": U2, "parent_name": "Bilal", "child_name": "Sara", "age": None, "phone": None, "doctor_uid": None, "created_at": iso(NOW - timedelta(days=20)), "updated_at": iso(NOW - timedelta(days=20))},
            {"id": 3, "patient_uid": U4, "parent_name": "Old", "child_name": "Ghost", "age": 5, "phone": None, "doctor_uid": None, "created_at": iso(NOW - timedelta(days=60)), "updated_at": iso(NOW - timedelta(days=60))},
        ],
        "patients": [
            {"id": "link-1", "doctor_id": T1, "name": "Hadi", "age": 6, "phone": None, "parent_email": "AMNA@example.pk", "patient_uid": None, "created_at": iso(NOW - timedelta(days=10))},
            {"id": "link-2", "doctor_id": T1, "name": "Walk-in child", "age": 4, "phone": None, "parent_email": None, "patient_uid": None, "created_at": iso(NOW - timedelta(days=5))},
        ],
        "focus_sound": [
            {"id": 1, "patient_uid": U1, "sound": "ب", "alphabet_name": "bay", "progress": 0.23, "created_at": iso(NOW - timedelta(days=9)), "updated_at": iso(NOW - timedelta(days=1))},
        ],
        "attempts": [
            {"id": 1, "patient_uid": U1, "item_id": "w1", "alphabet_name": "bay", "level_key": "words", "score": 80, "attempted_at": iso(NOW)},
            {"id": 2, "patient_uid": U1, "item_id": "w2", "alphabet_name": "bay", "level_key": "words", "score": 60, "attempted_at": iso(NOW - timedelta(days=1))},
            {"id": 3, "patient_uid": U1, "item_id": "s1", "alphabet_name": "ttay", "level_key": "sentences", "score": 90, "attempted_at": iso(NOW - timedelta(days=9))},
        ],
        "progress_events": [
            {"id": 1, "patient_uid": U1, "item_id": "w1", "alphabet_name": "bay", "level_key": "words", "previous_score": 60, "new_score": 80, "progress_earned": 100, "earned_at": iso(NOW)},
        ],
        "therapists": [
            {"id": T1, "full_name": "Dr. Ayesha", "email": "ayesha@clinic.pk", "phone": "0300", "qualification": "MS SLP", "license_number": "L-1", "years_of_experience": 5, "languages_spoken": "Urdu, English", "consultation_fee": 2000, "status": "approved", "doctor_code": "SPK-2001", "rating": 0, "email_verified": True, "password_hash": "x", "created_at": iso(NOW - timedelta(days=40)), "updated_at": iso(NOW - timedelta(days=40))},
            {"id": T2, "full_name": "Dr. Pending", "email": "pending@clinic.pk", "phone": "", "qualification": "BS SLP", "license_number": "", "years_of_experience": 1, "languages_spoken": "Urdu", "consultation_fee": 0, "status": "pending", "doctor_code": "SPK-2002", "rating": 0, "email_verified": False, "created_at": iso(NOW - timedelta(days=1)), "updated_at": iso(NOW - timedelta(days=1))},
        ],
        "ratings": [
            {"id": 1, "doctor_id": T1, "patient_uid": U1, "rating": 4, "created_at": iso(NOW), "updated_at": iso(NOW)},
        ],
        "notifications": [{"id": 1, "patient_uid": U1, "created_at": iso(NOW)}],
        "admin_activity_logs": [],
        "refresh_sessions": [{"id": 1, "user_id": U1, "is_revoked": False}],
    })


def refresh(initial=False):
    return asyncio.run(refresh_live_data(initial=initial))


@pytest.fixture
def live(fake_supabase):
    seed(fake_supabase)
    refresh(initial=True)
    return fake_supabase


def patients(client, headers):
    resp = client.get("/api/v1/admin/patients?page=1&limit=100", headers=headers)
    assert resp.status_code == 200
    return {p["patient_uid"]: p for p in resp.json()["items"]}


def therapists(client, headers):
    resp = client.get("/api/v1/admin/therapists?page=1&limit=100", headers=headers)
    assert resp.status_code == 200
    return {t["id"]: t for t in resp.json()["items"]}


# ---------------------------------------------------------------- registered users
def test_all_registered_users_listed_once_with_traced_fields(client: TestClient, admin_headers, live):
    items = patients(client, admin_headers)
    # Every patient-role user plus the orphan profile; admins are excluded; no duplicates
    assert set(items) == {U1, U2, U3, U4}

    hadi = items[U1]
    assert hadi["email"] == "amna@example.pk"            # users.email
    assert hadi["auth_provider"] == "google"              # users.auth_provider
    assert hadi["parent_name"] == "Amna" and hadi["child_name"] == "Hadi" and hadi["age_value"] == 6  # profiles
    assert hadi["focus_sound"] == "ب" and hadi["focus_alphabet"] == "bay"   # focus_sound
    assert hadi["overall_progress"] == 23.0                # focus_sound.progress * 100
    assert hadi["total_attempts"] == 3 and hadi["average_score"] == 76.7   # attempts
    assert hadi["streak_days"] == 2                       # attempts today and yesterday
    assert hadi["doctor_id"] == T1 and hadi["therapist_name"] == "Dr. Ayesha"  # patients.parent_email -> users.email
    assert hadi["account_status"] == "active" and hadi["is_active"] is True

    assert items[U2]["age_value"] is None and items[U2]["doctor_id"] is None   # real nulls, no invented values
    assert items[U3]["account_status"] == "pending" and items[U3]["status_reason"] == "profile_not_created"
    assert items[U4]["account_status"] == "deleted" and items[U4]["has_account"] is False


def test_complete_profile_overview(client: TestClient, admin_headers, live):
    live.rows("patient_requests").append({"id": "r1", "doctor_id": T1, "patient_uid": U1, "patient_name": "Hadi", "status": "accepted"})
    live.rows("appointments").append({"id": 1, "doctor_id": T1, "patient_uid": U1, "appointment_date": "2026-12-20", "status": "confirmed"})
    resp = client.get(f"/api/v1/admin/patients/{U1}/overview", headers=admin_headers)
    assert resp.status_code == 200
    body = resp.json()
    alphas = {a["alphabet_name"]: a for a in body["alphabet_progress"]}
    assert alphas["bay"]["attempts"] == 2 and alphas["bay"]["progress_points_earned"] == 100
    assert len(body["daily_history"]) == 14 and body["daily_history"][-1]["attempts"] == 1
    assert len(body["weekly_history"]) == 8 and sum(w["attempts"] for w in body["weekly_history"]) == 3
    assert body["therapist_links"][0]["therapist_name"] == "Dr. Ayesha"
    assert body["ratings_given"][0]["rating"] == 4
    assert body["patient_requests"][0]["status"] == "accepted"
    assert body["appointments"][0]["status"] == "confirmed"
    assert body["notifications_count"] == 1


# ---------------------------------------------------------------- app-side changes
def test_user_deletes_profile_in_app_shows_inactive_and_keeps_snapshot(client: TestClient, admin_headers, live):
    v0 = client.get("/api/v1/admin/sync/status", headers=admin_headers).json()["version"]
    live.tables["profiles"] = [p for p in live.rows("profiles") if p["patient_uid"] != U1]
    assert refresh() is True

    v1 = client.get("/api/v1/admin/sync/status", headers=admin_headers).json()["version"]
    assert v1 > v0

    item = patients(client, admin_headers)[U1]
    assert item["account_status"] == "inactive" and item["status_reason"] == "profile_removed"
    assert item["is_active"] is False
    assert item["child_name"] == "Hadi"   # still inspectable from the logged snapshot
    assert any(r["action"] == "user:profile_removed" and r["entity_id"] == U1 for r in live.rows("admin_activity_logs"))

    # The users row is untouched: profile removal is not account deletion
    assert next(u for u in live.rows("users") if u["id"] == U1)["is_active"] is True


def test_user_deletes_account_in_app_shows_deleted(client: TestClient, admin_headers, live):
    live.tables["users"] = [u for u in live.rows("users") if u["id"] != U2]
    refresh()
    item = patients(client, admin_headers)[U2]
    assert item["account_status"] == "deleted" and item["email"] == "bilal@example.pk"
    log = next(r for r in live.rows("admin_activity_logs") if r["action"] == "user:account_deleted")
    assert "password_hash" not in (log["before_data"]["user"] or {})


def test_user_deactivated_in_database_shows_inactive(client: TestClient, admin_headers, live):
    next(u for u in live.rows("users") if u["id"] == U2)["is_active"] = False
    refresh()
    item = patients(client, admin_headers)[U2]
    assert item["account_status"] == "inactive" and item["status_reason"] == "deactivated"


def test_logout_does_not_change_status(client: TestClient, admin_headers, live):
    live.rows("refresh_sessions")[0]["is_revoked"] = True   # logout only revokes the session
    refresh()
    assert patients(client, admin_headers)[U1]["account_status"] == "active"
    assert not [r for r in live.rows("admin_activity_logs") if r["entity_id"] == U1]


def test_therapist_removes_account_in_app(client: TestClient, admin_headers, live):
    live.tables["therapists"] = [t for t in live.rows("therapists") if t["id"] != T2]
    refresh()
    items = therapists(client, admin_headers)
    assert items[T2]["status"] == "removed" and items[T2]["is_active"] is False
    assert items[T2]["qualification"] == "BS SLP"     # still inspectable
    assert items[T1]["status"] == "approved"
    log = next(r for r in live.rows("admin_activity_logs") if r["action"] == "therapist:account_removed")
    assert "password_hash" not in log["before_data"]
    # A removed therapist cannot be approved and does not count as pending
    assert client.post(f"/api/v1/admin/therapists/{T2}/approve", headers=admin_headers).status_code == 400
    dash = client.get("/api/v1/admin/dashboard", headers=admin_headers).json()
    assert dash["statistics"]["pending_therapists"] == 0


def test_supabase_outage_keeps_current_data(client: TestClient, admin_headers, live, monkeypatch):
    from app.db import supabase_client

    async def down(*args, **kwargs):
        raise supabase_client.SupabaseError("timeout")
    monkeypatch.setattr(supabase_client.supabase_strict, "fetch_all", down)
    with pytest.raises(supabase_client.SupabaseError):
        refresh()
    assert len(patients(client, admin_headers)) == 4
    assert len(therapists(client, admin_headers)) == 2


# ---------------------------------------------------------------- therapist profile
def test_therapist_profile_has_real_columns_and_assigned_patients(client: TestClient, admin_headers, live):
    t = client.get(f"/api/v1/admin/therapists/{T1}", headers=admin_headers).json()
    assert t["qualification"] == "MS SLP" and t["license_number"] == "L-1"
    assert t["years_of_experience"] == 5 and t["consultation_fee"] == 2000 and t["email_verified"] is True
    assert t["rating"] == 4.0 and t["total_reviews"] == 1
    assert t["assigned_patients_count"] == 2
    names = {p["name"]: p for p in t["assigned_patients"]}
    assert names["Hadi"]["patient_uid"] == U1 and names["Hadi"]["has_app_account"] is True
    assert names["Walk-in child"]["has_app_account"] is False


def test_approve_and_reject_update_database_and_version(client: TestClient, admin_headers, live):
    v0 = db.data_version
    assert client.post(f"/api/v1/admin/therapists/{T2}/approve", headers=admin_headers).status_code == 200
    assert next(t for t in live.rows("therapists") if t["id"] == T2)["status"] == "approved"
    assert db.data_version > v0
    # The next refresh agrees with the stored state
    refresh()
    assert therapists(client, admin_headers)[T2]["status"] == "approved"

    assert client.post(f"/api/v1/admin/therapists/{T2}/reject", json={"reason": "License could not be verified"}, headers=admin_headers).status_code == 200
    refresh()
    t = therapists(client, admin_headers)[T2]
    assert t["status"] == "rejected" and t["rejection_reason"] == "License could not be verified"


# ---------------------------------------------------------------- admin actions on users
def test_admin_deletes_user_profile(client: TestClient, admin_headers, live):
    resp = client.delete(f"/api/v1/admin/patients/{U1}", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["account_disabled"] is True

    for table in ("profiles", "focus_sound", "attempts", "progress_events", "ratings", "notifications"):
        assert not [r for r in live.rows(table) if r.get("patient_uid") == U1], table
    assert not [r for r in live.rows("patients") if r["id"] == "link-1"]          # link found by parent_email
    assert [r for r in live.rows("patients") if r["id"] == "link-2"]              # other links untouched
    user = next(u for u in live.rows("users") if u["id"] == U1)
    assert user["is_active"] is False                                             # account kept, disabled
    assert live.rows("refresh_sessions")[0]["is_revoked"] is True

    item = patients(client, admin_headers)[U1]
    assert item["account_status"] == "inactive" and item["status_reason"] == "deleted_by_admin"

    # The next refresh agrees and does not report an app-side removal
    refresh()
    item = patients(client, admin_headers)[U1]
    assert item["account_status"] == "inactive" and item["status_reason"] == "deleted_by_admin"
    assert item["child_name"] == "Hadi"
    assert not [r for r in live.rows("admin_activity_logs") if r["action"] == "user:profile_removed"]


def test_admin_deletes_orphan_profile_removes_record(client: TestClient, admin_headers, live):
    assert client.delete(f"/api/v1/admin/patients/{U4}", headers=admin_headers).status_code == 200
    assert not [p for p in live.rows("profiles") if p["patient_uid"] == U4]
    refresh()
    assert U4 not in patients(client, admin_headers)


def test_admin_unlinks_child_from_therapist(client: TestClient, admin_headers, live):
    resp = client.patch(f"/api/v1/admin/patients/{U1}", json={"doctor_code": None}, headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["doctor_id"] is None
    assert not [r for r in live.rows("patients") if r["id"] == "link-1"]
    refresh()
    assert patients(client, admin_headers)[U1]["doctor_id"] is None


def test_admin_deactivate_and_restore_account(client: TestClient, admin_headers, live):
    assert client.post(f"/api/v1/admin/patients/{U2}/deactivate", headers=admin_headers).json()["account_status"] == "inactive"
    assert next(u for u in live.rows("users") if u["id"] == U2)["is_active"] is False
    assert client.post(f"/api/v1/admin/patients/{U2}/restore", headers=admin_headers).json()["account_status"] == "active"
    assert next(u for u in live.rows("users") if u["id"] == U2)["is_active"] is True


def test_stale_refresh_is_not_applied_after_admin_write(client: TestClient, admin_headers, live, monkeypatch):
    from app.db import supabase_client
    real_fetch = supabase_client.supabase_strict.fetch_all
    state = {"done": False}

    async def slow_fetch(table, select="*"):
        rows = await real_fetch(table, select)
        if not state["done"]:
            state["done"] = True
            # an admin action lands while the refresh is still fetching
            client.post(f"/api/v1/admin/therapists/{T2}/approve", headers=admin_headers)
        return rows
    monkeypatch.setattr(supabase_client.supabase_strict, "fetch_all", slow_fetch)
    assert refresh() is False
    assert db.therapists[T2]["status"] == "approved"
