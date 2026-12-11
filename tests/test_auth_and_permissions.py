from fastapi.testclient import TestClient
from app.core.config import settings

def test_root_and_health(client: TestClient):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "operational"

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

def test_admin_login_success(client: TestClient):
    payload = {
        "identifier": settings.INITIAL_SUPER_ADMIN_EMAIL,
        "password": settings.INITIAL_SUPER_ADMIN_PASSWORD,
        "remember_me": True
    }
    response = client.post("/api/v1/admin/auth/login", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["admin"]["role"] == "super_admin"
    assert data["admin"]["email"] == settings.INITIAL_SUPER_ADMIN_EMAIL

def test_admin_login_invalid_password(client: TestClient):
    payload = {
        "identifier": settings.INITIAL_SUPER_ADMIN_EMAIL,
        "password": "WrongPassword123!"
    }
    response = client.post("/api/v1/admin/auth/login", json=payload)
    assert response.status_code == 401
    assert "Invalid username or password" in response.json()["detail"]

def test_unauthenticated_access_denied(client: TestClient):
    response = client.get("/api/v1/admin/therapists")
    assert response.status_code == 401

def test_patient_token_access_denied_403(client: TestClient, patient_headers):
    response = client.get("/api/v1/admin/therapists", headers=patient_headers)
    assert response.status_code == 403
    assert "Non-administrative accounts are not authorized" in response.json()["detail"]

def test_therapist_token_access_denied_403(client: TestClient, therapist_headers):
    response = client.get("/api/v1/admin/patients", headers=therapist_headers)
    assert response.status_code == 403
    assert "Non-administrative accounts are not authorized" in response.json()["detail"]

def test_get_me_profile(client: TestClient, admin_headers):
    response = client.get("/api/v1/admin/auth/me", headers=admin_headers)
    assert response.status_code == 200
    assert response.json()["role"] == "admin"
    assert response.json()["email"] == "clinical.admin@speakeasy.internal"

def test_forgot_password_flow(client: TestClient):
    response = client.post("/api/v1/admin/auth/forgot-password", json={"email": settings.INITIAL_SUPER_ADMIN_EMAIL})
    assert response.status_code == 200
    assert "dispatched" in response.json()["message"]
