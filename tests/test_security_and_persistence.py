"""
Deployment hardening: no master password, environment-only super admin credentials, debug codes only in
development, token-checked password reset, and admin writes that are saved to Supabase before they count.
"""
import pytest
from fastapi.testclient import TestClient

from app.core import config
from app.core.config import settings, validate_settings, Settings
from app.core.security import get_password_hash
from app.db.database import db
from app.db.supabase_client import SupabaseError, supabase_strict

LOGIN = "/api/v1/admin/auth/login"
ADMIN_UUID = "0aafc19c-0000-4000-8000-000000000002"
ADMIN_EMAIL = "team.admin@speakeasy.pk"
ADMIN_PASSWORD = "Team-Admin-Pass-2026"


@pytest.fixture
def stored_admin(fake_supabase):
    """An admin that exists in Supabase (users + admins rows), like the real ones."""
    pwd_hash = get_password_hash(ADMIN_PASSWORD)
    fake_supabase.rows("users").append({"id": ADMIN_UUID, "email": ADMIN_EMAIL, "role": "admin",
                                        "password_hash": pwd_hash, "is_active": True})
    fake_supabase.rows("admins").append({"id": ADMIN_UUID})
    db.admins[ADMIN_UUID] = {"id": ADMIN_UUID, "email": ADMIN_EMAIL, "hashed_password": pwd_hash,
                             "full_name": "Team Admin", "role": "admin", "is_active": True}
    yield
    db.admins.pop(ADMIN_UUID, None)


def login(client, email, password):
    return client.post(LOGIN, json={"identifier": email, "password": password})


# ------------------------------------------------------------------ master password / super admin
def test_super_admin_password_is_not_a_master_password(client: TestClient, stored_admin):
    assert login(client, ADMIN_EMAIL, settings.INITIAL_SUPER_ADMIN_PASSWORD).status_code == 401
    assert login(client, ADMIN_EMAIL, ADMIN_PASSWORD).status_code == 200


def test_super_admin_signs_in_with_environment_credentials_only(client: TestClient):
    ok = login(client, settings.INITIAL_SUPER_ADMIN_EMAIL, settings.INITIAL_SUPER_ADMIN_PASSWORD)
    assert ok.status_code == 200 and ok.json()["admin"]["role"] == "super_admin"
    # "secret" matched the bcrypt hash that used to be hard-coded for this account
    assert login(client, settings.INITIAL_SUPER_ADMIN_EMAIL, "secret").status_code == 401
    assert login(client, settings.INITIAL_SUPER_ADMIN_EMAIL, "wrong-password-123").status_code == 401


def test_production_seeds_only_the_super_admin(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    db.admins.clear()
    db.therapists.clear()
    db.patients.clear()
    db.seed_initial_data()
    assert [a["role"] for a in db.admins.values()] == ["super_admin"]
    assert not db.therapists and not db.patients  # no demo families/therapists can leak into production
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    db.seed_initial_data()


# ------------------------------------------------------------------ configuration checks
def _cfg(**values):
    base = dict(ENVIRONMENT="production", SECRET_KEY="k" * 48, INITIAL_SUPER_ADMIN_PASSWORD="A-new-strong-pass-2026",
                INITIAL_SUPER_ADMIN_EMAIL="owner@speakeasy.pk", SUPABASE_URL="https://abc.supabase.co",
                SUPABASE_SERVICE_ROLE_KEY="service-key", SMTP_USER="", SMTP_PASSWORD="")
    base.update(values)
    return Settings(_env_file=None, **base)


def test_production_refuses_missing_weak_or_published_secrets(monkeypatch):
    import hashlib
    # Stand-ins for leaked values: only their fingerprints are listed, exactly like the real published ones
    leaked_key, leaked_pwd = "x" * 40 + "-leaked-signing-key", "Leaked-Password-2026!"
    monkeypatch.setattr(config, "_PUBLISHED_SECRET_KEY_HASHES", {hashlib.sha256(leaked_key.encode()).hexdigest()})
    monkeypatch.setattr(config, "_PUBLISHED_PASSWORD_HASHES", {hashlib.sha256(leaked_pwd.encode()).hexdigest()})
    validate_settings(_cfg())  # strong values pass
    for bad in (dict(SECRET_KEY=""), dict(SECRET_KEY="short"), dict(SECRET_KEY=leaked_key),
                dict(INITIAL_SUPER_ADMIN_PASSWORD=""), dict(INITIAL_SUPER_ADMIN_PASSWORD="short"),
                dict(INITIAL_SUPER_ADMIN_PASSWORD=leaked_pwd), dict(SUPABASE_URL="https://mock.supabase.co")):
        with pytest.raises(RuntimeError):
            validate_settings(_cfg(**bad))


def test_development_fills_missing_jwt_key():
    cfg = _cfg(ENVIRONMENT="development", SECRET_KEY="")
    validate_settings(cfg)
    assert len(cfg.SECRET_KEY) >= 32


# ------------------------------------------------------------------ debug_otp
def test_debug_otp_only_in_development(client: TestClient, monkeypatch, stored_admin):
    dev = client.post("/api/v1/admin/auth/forgot-password", json={"email": ADMIN_EMAIL}).json()
    assert dev.get("debug_otp")
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    prod = client.post("/api/v1/admin/auth/forgot-password", json={"email": ADMIN_EMAIL}).json()
    assert prod["success"] is True and "debug_otp" not in prod


# ------------------------------------------------------------------ password reset
def _reset_token(client, email):
    otp = client.post("/api/v1/admin/auth/forgot-password", json={"email": email}).json()["debug_otp"]
    verified = client.post("/api/v1/admin/auth/verify-forgot-otp", json={"email": email, "otp": otp})
    assert verified.status_code == 200
    return verified.json()["token"]


def test_reset_password_requires_the_verified_token(client: TestClient, fake_supabase, stored_admin):
    new_pwd = "Brand-New-Pass-2026"
    # No token / wrong token / no email: refused, nothing changes
    assert client.post("/api/v1/admin/auth/reset-password", json={"email": ADMIN_EMAIL, "new_password": new_pwd}).status_code == 400
    client.post("/api/v1/admin/auth/forgot-password", json={"email": ADMIN_EMAIL})
    assert client.post("/api/v1/admin/auth/reset-password", json={"email": ADMIN_EMAIL, "token": "rst_guess", "new_password": new_pwd}).status_code == 400
    assert client.post("/api/v1/admin/auth/reset-password", json={"new_password": new_pwd}).status_code == 400
    assert login(client, ADMIN_EMAIL, ADMIN_PASSWORD).status_code == 200

    token = _reset_token(client, ADMIN_EMAIL)
    ok = client.post("/api/v1/admin/auth/reset-password", json={"email": ADMIN_EMAIL, "token": token, "new_password": new_pwd})
    assert ok.status_code == 200
    # Saved where the startup sync reads it, and usable immediately
    assert fake_supabase.rows("users")[0]["password_hash"] == db.admins[ADMIN_UUID]["hashed_password"]
    assert login(client, ADMIN_EMAIL, new_pwd).status_code == 200
    assert login(client, ADMIN_EMAIL, ADMIN_PASSWORD).status_code == 401
    # Single use
    again = client.post("/api/v1/admin/auth/reset-password", json={"email": ADMIN_EMAIL, "token": token, "new_password": "Another-Pass-2026"})
    assert again.status_code == 400


def test_token_for_one_email_cannot_reset_another(client: TestClient, stored_admin):
    token = _reset_token(client, ADMIN_EMAIL)
    before = db.admins["admin-std-01"]["hashed_password"]
    resp = client.post("/api/v1/admin/auth/reset-password",
                       json={"email": "clinical.admin@speakeasy.internal", "token": token, "new_password": "Takeover-Pass-2026"})
    assert resp.status_code == 400
    assert db.admins["admin-std-01"]["hashed_password"] == before


def test_therapist_reset_never_changes_an_admin_password(client: TestClient):
    before = {k: a["hashed_password"] for k, a in db.admins.items()}
    therapist_email = next(t["email"] for t in db.therapists.values())
    token = _reset_token(client, therapist_email)
    resp = client.post("/api/v1/admin/auth/reset-password", json={"email": therapist_email, "token": token, "new_password": "Takeover-Pass-2026"})
    assert resp.status_code == 400
    assert {k: a["hashed_password"] for k, a in db.admins.items()} == before


def test_reset_password_database_failure_changes_nothing(client: TestClient, monkeypatch, stored_admin):
    token = _reset_token(client, ADMIN_EMAIL)
    monkeypatch.setattr(supabase_strict, "update", lambda *a, **k: (_ for _ in ()).throw(SupabaseError("down")))
    resp = client.post("/api/v1/admin/auth/reset-password", json={"email": ADMIN_EMAIL, "token": token, "new_password": "Brand-New-Pass-2026"})
    assert resp.status_code == 502
    assert login(client, ADMIN_EMAIL, ADMIN_PASSWORD).status_code == 200


# ------------------------------------------------------------------ invitations + signup
def _invite(client, headers, email="new.admin@speakeasy.pk"):
    resp = client.post("/api/v1/admin/invitations", json={"email": email, "full_name": "New Admin"}, headers=headers)
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


def test_invitation_is_saved_and_survives_a_restart(client: TestClient, super_admin_headers, fake_supabase, no_real_email):
    invite_id = _invite(client, super_admin_headers)
    row = next(r for r in fake_supabase.rows("admin_invitations") if r["id"] == invite_id)
    assert row["status"] == "pending" and row["token_hash"]
    # The built-in super admin has no public.admins row, so the reference is left empty (FK-safe)
    assert row["invited_by_admin_id"] is None
    # Email link points at the Admin Panel address from FRONTEND_URL
    assert no_real_email and no_real_email[-1][0] == "new.admin@speakeasy.pk"

    revoke = client.post(f"/api/v1/admin/invitations/{invite_id}/revoke", headers=super_admin_headers)
    assert revoke.status_code == 200
    row = next(r for r in fake_supabase.rows("admin_invitations") if r["id"] == invite_id)
    assert row["status"] == "revoked" and row["revoked_at"]


def test_invitation_not_created_when_database_fails(client: TestClient, super_admin_headers, monkeypatch, no_real_email):
    monkeypatch.setattr(supabase_strict, "insert", lambda *a, **k: (_ for _ in ()).throw(SupabaseError("down")))
    resp = client.post("/api/v1/admin/invitations", json={"email": "x.admin@speakeasy.pk", "full_name": "X Admin"}, headers=super_admin_headers)
    assert resp.status_code == 502
    assert not [i for i in db.invitations.values() if i["email"] == "x.admin@speakeasy.pk"]
    assert not no_real_email


def test_signup_saves_the_new_admin_to_supabase(client: TestClient, super_admin_headers, fake_supabase):
    invite_id = _invite(client, super_admin_headers)
    raw = db.invitations[invite_id]["token"]
    body = {"token": raw, "email": "new.admin@speakeasy.pk", "full_name": "New Admin", "password": "New-Admin-Pass-2026"}
    otp = client.post("/api/v1/admin/auth/signup/request-otp", json=body).json()["debug_otp"]
    done = client.post("/api/v1/admin/auth/signup/verify-otp", json={"token": raw, "email": body["email"], "otp": otp})
    assert done.status_code == 200, done.text

    user = next(u for u in fake_supabase.rows("users") if u["email"] == "new.admin@speakeasy.pk")
    assert user["role"] == "admin" and user["password_hash"]
    assert any(a["id"] == user["id"] for a in fake_supabase.rows("admins"))
    assert next(r for r in fake_supabase.rows("admin_invitations") if r["id"] == invite_id)["status"] == "accepted"
    assert login(client, "new.admin@speakeasy.pk", "New-Admin-Pass-2026").status_code == 200
    db.admins.pop(user["id"], None)


def test_signup_database_failure_creates_no_account(client: TestClient, super_admin_headers, fake_supabase, monkeypatch):
    invite_id = _invite(client, super_admin_headers)
    raw = db.invitations[invite_id]["token"]
    body = {"token": raw, "email": "new.admin@speakeasy.pk", "full_name": "New Admin", "password": "New-Admin-Pass-2026"}
    otp = client.post("/api/v1/admin/auth/signup/request-otp", json=body).json()["debug_otp"]

    real_insert = fake_supabase.insert
    def failing_admins_insert(table, data):
        if table == "admins":
            raise SupabaseError("down")
        return real_insert(table, data)
    monkeypatch.setattr(supabase_strict, "insert", failing_admins_insert)

    resp = client.post("/api/v1/admin/auth/signup/verify-otp", json={"token": raw, "email": body["email"], "otp": otp})
    assert resp.status_code == 502
    assert not [u for u in fake_supabase.rows("users") if u["email"] == "new.admin@speakeasy.pk"]  # rolled back
    assert not [a for a in db.admins.values() if a["email"] == "new.admin@speakeasy.pk"]


# ------------------------------------------------------------------ daily tips
def test_daily_tips_are_saved_with_database_ids(client: TestClient, admin_headers, fake_supabase):
    fake_supabase.insert = (lambda orig: (lambda table, data: orig(table, {**data, "id": 501}) if table == "daily_tips" else orig(table, data)))(fake_supabase.insert)
    import app.db.supabase_client as sc
    sc.supabase_strict.insert = fake_supabase.insert

    created = client.post("/api/v1/admin/daily-tips", json={"tip_text": "Practise slowly", "sort_order": 2}, headers=admin_headers)
    assert created.status_code in (200, 201) and created.json()["id"] == "501"
    assert fake_supabase.rows("daily_tips")[0]["tip_text"] == "Practise slowly"

    upd = client.patch("/api/v1/admin/daily-tips/501", json={"tip_text": "Practise slowly every day"}, headers=admin_headers)
    assert upd.status_code == 200
    assert fake_supabase.rows("daily_tips")[0]["tip_text"] == "Practise slowly every day"

    assert client.post("/api/v1/admin/daily-tips/501/toggle", headers=admin_headers).status_code == 200
    assert fake_supabase.rows("daily_tips")[0]["is_active"] is False

    assert client.delete("/api/v1/admin/daily-tips/501", headers=admin_headers).status_code == 200
    assert fake_supabase.rows("daily_tips") == []


def test_daily_tip_database_failure_changes_nothing(client: TestClient, admin_headers, monkeypatch):
    before = len(db.daily_tips)
    monkeypatch.setattr(supabase_strict, "insert", lambda *a, **k: (_ for _ in ()).throw(SupabaseError("down")))
    resp = client.post("/api/v1/admin/daily-tips", json={"tip_text": "Will not be saved"}, headers=admin_headers)
    assert resp.status_code == 502
    assert len(db.daily_tips) == before
