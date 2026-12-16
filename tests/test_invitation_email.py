"""Invitation emails: success is reported only when the email server accepted the message."""
import smtplib
import uuid

from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.database import db
from app.services.email_service import email_service

import pytest

# The autouse no_real_email fixture stubs _send_smtp_email; these tests call the real method with smtplib faked.
real_send = type(email_service)._send_smtp_email


@pytest.fixture
def invite():
    return {"email": f"mail.{uuid.uuid4().hex[:8]}@speakeasy.pk", "full_name": "Mail Check"}


def _fail_sending(monkeypatch, reason="the email server could not be reached."):
    def fail(to_email, subject, html_body, plain_text):
        email_service._local.error = reason
        return False
    monkeypatch.setattr(email_service, "_send_smtp_email", fail)


def test_invite_succeeds_only_when_the_email_is_accepted(client: TestClient, invite, super_admin_headers, fake_supabase, no_real_email):
    resp = client.post("/api/v1/admin/invitations", json=invite, headers=super_admin_headers)
    assert resp.status_code == 201
    assert [to for to, _ in no_real_email] == [invite["email"]]


def test_invite_reports_email_failure_and_cancels_the_invitation(client: TestClient, invite, super_admin_headers, fake_supabase, monkeypatch):
    _fail_sending(monkeypatch)
    resp = client.post("/api/v1/admin/invitations", json=invite, headers=super_admin_headers)
    assert resp.status_code == 502
    assert "could not be sent" in resp.json()["detail"] and "could not be reached" in resp.json()["detail"]
    rows = [r for r in fake_supabase.rows("admin_invitations") if r["email"] == invite["email"]]
    assert rows and all(r["status"] == "revoked" for r in rows)
    # Once email works again, the same address can be invited straight away
    monkeypatch.setattr(email_service, "_send_smtp_email", lambda *a, **k: True)
    assert client.post("/api/v1/admin/invitations", json=invite, headers=super_admin_headers).status_code == 201


def test_resend_reports_email_failure(client: TestClient, invite, super_admin_headers, fake_supabase, monkeypatch, no_real_email):
    invite_id = client.post("/api/v1/admin/invitations", json=invite, headers=super_admin_headers).json()["id"]
    _fail_sending(monkeypatch)
    resp = client.post(f"/api/v1/admin/invitations/{invite_id}/resend", headers=super_admin_headers)
    assert resp.status_code == 502 and "still pending" in resp.json()["detail"]
    assert db.invitations[invite_id]["status"] == "pending"


def test_production_never_simulates_sending(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "SMTP_USER", "")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    assert real_send(email_service, "a@speakeasy.pk", "s", "<p>h</p>", "t") is False
    assert "not configured" in email_service.last_error


def test_unreachable_server_is_explained_without_secrets(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_USER", "sender@speakeasy.pk")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "app-password-value")

    class Unreachable:
        def __init__(self, *a, **k):
            raise TimeoutError("timed out")
    monkeypatch.setattr(smtplib, "SMTP", Unreachable)
    assert real_send(email_service, "a@speakeasy.pk", "s", "<p>h</p>", "t") is False
    assert "could not be reached" in email_service.last_error and "app-password-value" not in email_service.last_error


def test_rejected_login_is_explained(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_USER", "sender@speakeasy.pk")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "app-password-value")

    class RejectsLogin:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): pass
        def login(self, user, pwd): raise smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")
    monkeypatch.setattr(smtplib, "SMTP", RejectsLogin)
    assert real_send(email_service, "a@speakeasy.pk", "s", "<p>h</p>", "t") is False
    assert "SMTP 535" in email_service.last_error


def test_invitations_read_back_from_supabase_are_listed(client: TestClient, super_admin_headers):
    """Rows loaded from Supabase have no full_name/token and may have no inviting admin: the list must still load."""
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    invite_id = str(uuid.uuid4())
    db.invitations[invite_id] = {"id": invite_id, "email": "from.db@speakeasy.pk", "invited_by_admin_id": None,
                                 "token_hash": "x", "role": "admin", "status": "pending",
                                 "expires_at": now + timedelta(hours=24), "created_at": now,
                                 "accepted_at": None, "revoked_at": None}
    try:
        resp = client.get("/api/v1/admin/invitations", headers=super_admin_headers)
        assert resp.status_code == 200
        row = next(i for i in resp.json()["items"] if i["id"] == invite_id)
        assert row["status"] == "pending" and row["full_name"] == "" and row["invited_by_admin_id"] == ""
    finally:
        db.invitations.pop(invite_id, None)
