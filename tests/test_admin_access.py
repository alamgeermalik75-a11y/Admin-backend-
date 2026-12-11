"""A super admin removes / restores another admin's access."""
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.core.security import create_access_token
from app.db.database import db
from app.db.supabase_client import SupabaseError, supabase_strict
import pytest


@pytest.fixture(autouse=True)
def remove_test_admin():
    yield
    db.admins.pop(ADMIN_ID, None)

ADMIN_ID = "13e007db-0000-4000-8000-000000000001"
EMAIL = "colleague@speakeasy.pk"


def add_admin(fake):
    db.admins[ADMIN_ID] = {
        "id": ADMIN_ID, "email": EMAIL, "hashed_password": "", "full_name": "Colleague",
        "role": "admin", "is_active": True, "created_at": datetime.now(timezone.utc),
    }
    fake.rows("users").append({"id": ADMIN_ID, "email": EMAIL, "role": "admin", "is_active": True})
    fake.rows("refresh_sessions").extend([
        {"id": "s1", "user_id": ADMIN_ID, "is_revoked": False},
        {"id": "s2", "user_id": "someone-else", "is_revoked": False},
    ])
    token = create_access_token({"sub": ADMIN_ID, "email": EMAIL, "role": "admin"})
    return {"Authorization": f"Bearer {token}"}


def test_super_admin_removes_and_restores_access(client: TestClient, super_admin_headers, fake_supabase):
    colleague = add_admin(fake_supabase)
    assert client.get("/api/v1/admin/auth/me", headers=colleague).status_code == 200

    resp = client.post(f"/api/v1/admin/admins/{ADMIN_ID}/deactivate", headers=super_admin_headers)
    assert resp.status_code == 200 and resp.json()["is_active"] is False

    # Saved to the column the startup sync reads, and their sessions are ended
    assert fake_supabase.rows("users")[0]["is_active"] is False
    sessions = {s["id"]: s["is_revoked"] for s in fake_supabase.rows("refresh_sessions")}
    assert sessions == {"s1": True, "s2": False}

    # Their open Admin Panel is signed out (401) and every admin route is closed to them
    assert client.get("/api/v1/admin/auth/me", headers=colleague).status_code == 401
    assert client.get("/api/v1/admin/patients", headers=colleague).status_code == 401

    resp = client.post(f"/api/v1/admin/admins/{ADMIN_ID}/reactivate", headers=super_admin_headers)
    assert resp.status_code == 200 and resp.json()["is_active"] is True
    assert fake_supabase.rows("users")[0]["is_active"] is True
    assert client.get("/api/v1/admin/auth/me", headers=colleague).status_code == 200


def test_only_super_admin_can_remove_access(client: TestClient, admin_headers, fake_supabase):
    add_admin(fake_supabase)
    resp = client.post(f"/api/v1/admin/admins/{ADMIN_ID}/deactivate", headers=admin_headers)
    assert resp.status_code == 403
    assert db.admins[ADMIN_ID]["is_active"] is True


def test_super_admin_cannot_remove_own_access(client: TestClient, super_admin_headers, fake_supabase):
    super_id = next(a["id"] for a in db.admins.values() if a["role"] == "super_admin")
    token = create_access_token({"sub": super_id, "email": db.admins[super_id]["email"], "role": "super_admin"})
    resp = client.post(f"/api/v1/admin/admins/{super_id}/deactivate", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 400


def test_failed_save_changes_nothing(client: TestClient, super_admin_headers, fake_supabase, monkeypatch):
    colleague = add_admin(fake_supabase)

    def fail(*args, **kwargs):
        raise SupabaseError("connection reset")
    monkeypatch.setattr(supabase_strict, "update", fail)

    resp = client.post(f"/api/v1/admin/admins/{ADMIN_ID}/deactivate", headers=super_admin_headers)
    assert resp.status_code == 502
    assert db.admins[ADMIN_ID]["is_active"] is True
    assert client.get("/api/v1/admin/auth/me", headers=colleague).status_code == 200
