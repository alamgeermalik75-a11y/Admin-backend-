from fastapi.testclient import TestClient

def test_list_and_get_admins(client: TestClient, admin_headers):
    resp = client.get("/api/v1/admin/admins", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["total"] >= 2

def test_normal_admin_cannot_promote_to_super_admin(client: TestClient, admin_headers):
    resp = client.patch(
        "/api/v1/admin/admins/admin-std-01",
        json={"role": "super_admin"},
        headers=admin_headers
    )
    assert resp.status_code == 403
    assert "Only Super Administrators can modify administrator roles" in resp.json()["detail"]

def test_admin_invitation_flow(client: TestClient, super_admin_headers):
    # 1. Create invitation
    invite_payload = {
        "email": "new.clinical.lead@speakeasy.internal",
        "full_name": "Dr. Zainab Qureshi",
        "role": "admin"
    }
    inv_resp = client.post("/api/v1/admin/invitations", json=invite_payload, headers=super_admin_headers)
    assert inv_resp.status_code == 201
    inv_data = inv_resp.json()
    token = inv_data["token"]
    invite_id = inv_data["id"]
    assert inv_data["status"] == "pending"

    # 2. Resend invitation
    resend_resp = client.post(f"/api/v1/admin/invitations/{invite_id}/resend", headers=super_admin_headers)
    assert resend_resp.status_code == 200
    new_token = resend_resp.json()["token"]

    # 3. Accept invitation (Public registration with valid token)
    accept_payload = {
        "token": new_token,
        "password": "SecureAdminPassword2026!",
        "full_name": "Dr. Zainab Qureshi"
    }
    accept_resp = client.post("/api/v1/admin/auth/accept-invitation", json=accept_payload)
    assert accept_resp.status_code == 200
    assert "access_token" in accept_resp.json()
    assert accept_resp.json()["admin"]["email"] == "new.clinical.lead@speakeasy.internal"

    # 4. Attempt reusing accepted invitation (must fail)
    reuse_resp = client.post("/api/v1/admin/auth/accept-invitation", json=accept_payload)
    assert reuse_resp.status_code == 400

def test_audit_logs_read_only(client: TestClient, admin_headers):
    # List audit logs
    resp = client.get("/api/v1/admin/audit-logs", headers=admin_headers)
    assert resp.status_code == 200
    assert "items" in resp.json()
    assert resp.json()["total"] >= 1

    # Verify no POST or DELETE on audit logs
    post_resp = client.post("/api/v1/admin/audit-logs", json={"test": "data"}, headers=admin_headers)
    assert post_resp.status_code in [404, 405]

    del_resp = client.delete("/api/v1/admin/audit-logs/audit-001", headers=admin_headers)
    assert del_resp.status_code in [404, 405]
