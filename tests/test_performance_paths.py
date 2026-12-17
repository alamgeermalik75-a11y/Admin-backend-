"""Performance changes keep their behaviour: background audit writes stay in order and still happen,
and the alphabet-content synced-ids list is reused briefly and updated by saves. No network is used."""
import asyncio
import threading
import time

from app.db.supabase_client import background_writes
import importlib
audit_module = importlib.import_module("app.services.audit_service")
from app.services.firebase_alphabet_service import FirebaseAlphabetService


def _wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_background_writes_run_in_submission_order():
    done = []
    lock = threading.Lock()

    async def write(i, delay):
        await asyncio.sleep(delay)
        with lock:
            done.append(i)

    # The first write is the slowest; it must still finish first.
    for i, delay in enumerate([0.2, 0.0, 0.05, 0.0]):
        background_writes.submit(write(i, delay))
    assert _wait_for(lambda: len(done) == 4)
    assert done == [0, 1, 2, 3]


def test_audit_log_does_not_wait_for_supabase(monkeypatch):
    inserted = []

    async def slow_insert(table, payload):
        await asyncio.sleep(0.5)
        inserted.append((table, payload["id"]))
        return payload

    monkeypatch.setattr(audit_module.supabase, "insert", slow_insert)
    started = time.perf_counter()
    entry = audit_module.audit_service.log(
        admin={"id": "admin-std-01", "email": "clinical.admin@speakeasy.internal", "full_name": "Admin"},
        action="test:perf", entity_type="test", entity_id="x1")
    assert time.perf_counter() - started < 0.3          # the request no longer waits for Supabase
    assert entry["action"] == "test:perf"               # the entry is recorded in memory right away
    assert _wait_for(lambda: inserted)                  # and is still persisted
    assert inserted[0][0] == "admin_activity_logs"


class _Resp:
    def __init__(self, status, data):
        self.status_code, self._data, self.text = status, data, ""

    def json(self):
        return self._data


class _FakeHttp:
    def __init__(self):
        self.gets = 0

    def get(self, url, **kwargs):
        self.gets += 1
        return _Resp(200, [{"doc_id": "alif"}])

    def post(self, url, **kwargs):
        return _Resp(201, [])


def _service(monkeypatch):
    svc = FirebaseAlphabetService()
    svc._http = _FakeHttp()
    doc = {"alphabet": "ا", "words": [], "sentences": [], "fillBlanks": [], "poem": [], "story": []}
    monkeypatch.setattr(svc, "_documents", lambda: [("alif", doc), ("bay", doc)])
    return svc


def test_synced_ids_are_reused_then_refreshed(monkeypatch):
    svc = _service(monkeypatch)
    first = svc.list_all()
    second = svc.list_all()
    assert svc._http.gets == 1                          # second list reuses the recent read
    assert first == second
    assert {d["doc_id"]: d["supabase_synced"] for d in first} == {"alif": True, "bay": False}

    svc._synced_cache = (time.monotonic() - 31, svc._synced_cache[1])  # older than the 30 s window
    svc.list_all()
    assert svc._http.gets == 2


def test_successful_upsert_marks_document_synced_at_once(monkeypatch):
    svc = _service(monkeypatch)
    svc.list_all()
    assert svc._upsert_supabase("bay", {"alphabet": "ب"}) is None
    synced = {d["doc_id"]: d["supabase_synced"] for d in svc.list_all()}
    assert synced == {"alif": True, "bay": True}
    assert svc._http.gets == 1
