import os

# Tests always run as development, independent of the developer's .env
os.environ["ENVIRONMENT"] = "development"
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.core.security import create_access_token
from app.db.database import db
from app.db import supabase_client


class FakeSupabase:
    """In-memory stand-in for Supabase REST so tests never touch the real database.
    Supports eq.<value> filters, which is all the backend uses."""

    def __init__(self):
        self.tables = {}
        self.calls = []

    @staticmethod
    def _match(row, filters):
        for col, cond in (filters or {}).items():
            if col == "select":
                continue
            assert cond.startswith("eq."), cond
            val = cond[3:]
            cell = row.get(col)
            if val in ("true", "false"):
                if bool(cell) != (val == "true"):
                    return False
            elif str(cell) != val:
                return False
        return True

    def rows(self, table):
        return self.tables.setdefault(table, [])

    def select(self, table, filters, select="*"):
        self.calls.append(("select", table, dict(filters)))
        return [dict(r) for r in self.rows(table) if self._match(r, filters)]

    def insert(self, table, data):
        self.calls.append(("insert", table, dict(data)))
        row = dict(data)
        row.setdefault("id", f"{table}-{len(self.rows(table)) + 1}")
        self.rows(table).append(row)
        return [dict(row)]

    def update(self, table, filters, updates):
        self.calls.append(("update", table, dict(filters)))
        out = []
        for r in self.rows(table):
            if self._match(r, filters):
                r.update(updates)
                out.append(dict(r))
        return out

    def delete(self, table, filters):
        self.calls.append(("delete", table, dict(filters)))
        keep, gone = [], []
        for r in self.rows(table):
            (gone if self._match(r, filters) else keep).append(r)
        self.tables[table] = keep
        return [dict(r) for r in gone]

    async def fetch_all(self, table, select="*"):
        return [dict(r) for r in self.rows(table)]

    async def insert_async(self, table, data):
        return self.insert(table, data)


@pytest.fixture(autouse=True)
def fake_supabase(monkeypatch):
    fake = FakeSupabase()
    strict = supabase_client.supabase_strict
    for name in ("select", "insert", "update", "delete", "fetch_all", "insert_async"):
        monkeypatch.setattr(strict, name, getattr(fake, name))

    async def _none(*args, **kwargs):
        return None

    async def _empty(*args, **kwargs):
        return []

    legacy = supabase_client.supabase
    monkeypatch.setattr(legacy, "get_all", _empty)
    monkeypatch.setattr(legacy, "get_by_id", _none)
    monkeypatch.setattr(legacy, "insert", _none)
    monkeypatch.setattr(legacy, "update", _none)
    monkeypatch.setattr(legacy, "delete", _none)
    return fake


@pytest.fixture(autouse=True)
def no_real_email(monkeypatch):
    """Tests never send real email, even when SMTP credentials are present in .env."""
    from app.services.email_service import email_service
    sent = []
    monkeypatch.setattr(email_service, "_send_smtp_email",
                        lambda to_email, subject, html_body, plain_text: sent.append((to_email, subject)) or True)
    return sent


@pytest.fixture(autouse=True)
def reset_db_state():
    """Resets the in-memory database to seed state before each test."""
    db.seed_initial_data()
    with db._lock:
        db.patient_links.clear()
        db.live_state = {}
        db.admin_removed_ids.clear()
    yield

@pytest.fixture
def client():
    return TestClient(app)

@pytest.fixture
def super_admin_token():
    payload = {
        "sub": "admin-super-01",
        "email": "superadmin@speakeasy.internal",
        "role": "super_admin",
        "full_name": "Chief Clinical Officer"
    }
    return create_access_token(payload)

@pytest.fixture
def admin_token():
    payload = {
        "sub": "admin-std-01",
        "email": "clinical.admin@speakeasy.internal",
        "role": "admin",
        "full_name": "Dr. Sarah Khan"
    }
    return create_access_token(payload)

@pytest.fixture
def therapist_token():
    payload = {
        "sub": "th-001",
        "email": "therapist@clinic.pk",
        "role": "therapist",
        "full_name": "Dr. Ayesha Malik"
    }
    return create_access_token(payload)

@pytest.fixture
def patient_token():
    payload = {
        "sub": "pat-001",
        "email": "patient@parent.pk",
        "role": "patient",
        "full_name": "Parent User"
    }
    return create_access_token(payload)

@pytest.fixture
def super_admin_headers(super_admin_token):
    return {"Authorization": f"Bearer {super_admin_token}"}

@pytest.fixture
def admin_headers(admin_token):
    return {"Authorization": f"Bearer {admin_token}"}

@pytest.fixture
def therapist_headers(therapist_token):
    return {"Authorization": f"Bearer {therapist_token}"}

@pytest.fixture
def patient_headers(patient_token):
    return {"Authorization": f"Bearer {patient_token}"}
