import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import firebase_admin
from firebase_admin import credentials, firestore
import httpx
from app.core.config import settings
from app.core.exceptions import BadRequestException, NotFoundException
from app.services.audit_service import audit_service

logger = logging.getLogger("speecheasy.firebase_alphabets")

COLLECTION_NAME = "alphabets"
SUPABASE_TABLE = "alphabet_content"
# How long the list of documents already copied to Supabase is reused when listing content.
# Saves done here update it immediately; it only lags for changes made to Supabase directly.
SYNCED_IDS_TTL_SECONDS = 30.0


class FirebaseAlphabetService:
    def __init__(self):
        self._db = None
        # Live mirror of the Firestore collection, kept current by a Firestore listener (pushes every change),
        # so listing does not re-download all documents on each request. Falls back to a direct read when the
        # listener is not running or has not delivered its first snapshot yet.
        self._mirror: Optional[Dict[str, Dict[str, Any]]] = None
        self._watch = None
        self._watch_lock = threading.Lock()
        self._http = httpx.Client(timeout=10.0)  # reused connection to Supabase (no new TLS handshake per call)
        self._synced_cache: Optional[tuple] = None  # (monotonic time read, set of doc ids)
        self._synced_lock = threading.Lock()

    def _get_firestore(self):
        if self._db is not None:
            return self._db
        cred_path = settings.FIREBASE_CREDENTIALS_PATH.strip()
        if not cred_path or not Path(cred_path).exists():
            raise RuntimeError(
                "FIREBASE_CREDENTIALS_PATH is not configured or file does not exist."
            )
        if not firebase_admin._apps:
            cred = credentials.Certificate(cred_path)
            firebase_admin.initialize_app(cred)
        self._db = firestore.client()
        return self._db

    def _on_snapshot(self, docs, changes, read_time) -> None:
        self._mirror = {d.id: (d.to_dict() or {}) for d in docs if d.exists}

    def _documents(self) -> List[tuple]:
        fs = self._get_firestore()
        with self._watch_lock:
            if self._watch is None or not self._watch.is_active:
                self._mirror = None
                try:
                    self._watch = fs.collection(COLLECTION_NAME).on_snapshot(self._on_snapshot)
                except Exception as ex:
                    self._watch = None
                    logger.warning(f"Firestore listener could not start; reading directly: {ex}")
            mirror = self._mirror if self._watch is not None and self._watch.is_active else None
        if mirror is not None:
            return list(mirror.items())
        started = time.perf_counter()
        docs = [(d.id, d.to_dict() or {}) for d in fs.collection(COLLECTION_NAME).stream() if d.exists]
        logger.info(f"Read {len(docs)} Firestore documents directly in {1000 * (time.perf_counter() - started):.0f} ms")
        return docs

    def _supa_headers(self) -> Dict[str, str]:
        return {
            "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
            "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=representation",
        }

    def _normalize_doc(self, doc_id: str, raw: Dict[str, Any]) -> Dict[str, Any]:
        words = raw.get("words") or {}
        fill_blanks = raw.get("fillBlanks") or []
        return {
            "doc_id": doc_id,
            "alphabet": str(raw.get("alphabet") or doc_id),
            "words": {
                "initial": list(words.get("initial") or []),
                "middle": list(words.get("middle") or []),
                "final": list(words.get("final") or []),
            },
            "sentences": list(raw.get("sentences") or []),
            "fillBlanks": [
                {
                    "question": str(fb.get("question") or ""),
                    "options": list(fb.get("options") or []),
                    "answer": str(fb.get("answer") or ""),
                }
                for fb in fill_blanks
                if isinstance(fb, dict)
            ],
            "poem": str(raw.get("poem") or ""),
            "story": str(raw.get("story") or ""),
        }

    def _validate_doc(self, data: Dict[str, Any]) -> Dict[str, Any]:
        alphabet = str(data.get("alphabet") or "").strip()
        if not alphabet:
            raise BadRequestException("Alphabet is required.")

        words = data.get("words") or {}
        clean_words = {}
        for pos in ("initial", "middle", "final"):
            seen = set()
            items = []
            for w in (words.get(pos) or []):
                val = str(w).strip()
                if not val:
                    raise BadRequestException(f"Words in '{pos}' cannot be empty.")
                if val not in seen:
                    seen.add(val)
                    items.append(val)
            clean_words[pos] = items

        clean_sentences = []
        seen_sent = set()
        for s in (data.get("sentences") or []):
            val = str(s).strip()
            if not val:
                raise BadRequestException("Sentences cannot be empty.")
            if val not in seen_sent:
                seen_sent.add(val)
                clean_sentences.append(val)

        clean_blanks = []
        for idx, fb in enumerate(data.get("fillBlanks") or []):
            q = str(fb.get("question") or "").strip()
            opts = [str(o).strip() for o in (fb.get("options") or []) if str(o).strip()]
            ans = str(fb.get("answer") or "").strip()
            if not q:
                raise BadRequestException(f"Fill-in-the-blank #{idx + 1} question cannot be empty.")
            if len(opts) != 3:
                raise BadRequestException(f"Fill-in-the-blank #{idx + 1} must have exactly 3 options.")
            if ans not in opts:
                raise BadRequestException(f"Fill-in-the-blank #{idx + 1} correct answer must match one of the 3 options.")
            clean_blanks.append({"question": q, "options": opts, "answer": ans})

        return {
            "alphabet": alphabet,
            "words": clean_words,
            "sentences": clean_sentences,
            "fillBlanks": clean_blanks,
            "poem": str(data.get("poem") or "").strip(),
            "story": str(data.get("story") or "").strip(),
        }

    def _upsert_supabase(self, doc_id: str, doc_payload: Dict[str, Any]) -> Optional[str]:
        """Upserts the exact JSON document into Supabase public.alphabet_content. Returns error string or None."""
        try:
            url = f"{settings.SUPABASE_URL.rstrip('/')}/rest/v1/{SUPABASE_TABLE}?on_conflict=doc_id"
            row = {
                "doc_id": doc_id,
                "alphabet": doc_payload["alphabet"],
                "content": doc_payload,
                "sync_status": "synced",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            resp = self._http.post(url, headers=self._supa_headers(), json=row)
            if resp.status_code in (200, 201):
                with self._synced_lock:
                    if self._synced_cache is not None:
                        self._synced_cache = (self._synced_cache[0], self._synced_cache[1] | {doc_id})
                return None
            return f"Supabase HTTP {resp.status_code}: {resp.text[:160]}"
        except Exception as e:
            return str(e)

    def _get_supabase_synced_ids(self) -> set:
        try:
            url = f"{settings.SUPABASE_URL.rstrip('/')}/rest/v1/{SUPABASE_TABLE}?select=doc_id"
            resp = self._http.get(url, headers=self._supa_headers(), timeout=8.0)
            if resp.status_code == 200:
                ids = {str(r["doc_id"]) for r in resp.json() if r.get("doc_id")}
                with self._synced_lock:
                    self._synced_cache = (time.monotonic(), ids)
                return ids
            logger.warning(f"Supabase {SUPABASE_TABLE} read failed: HTTP {resp.status_code}")
        except Exception as ex:
            logger.warning(f"Supabase {SUPABASE_TABLE} read failed: {type(ex).__name__}: {ex}")
        return set()

    def _recent_synced_ids(self) -> set:
        """Synced ids read within the last SYNCED_IDS_TTL_SECONDS, otherwise a fresh read (failed reads are not reused)."""
        with self._synced_lock:
            cached = self._synced_cache
        if cached is not None and time.monotonic() - cached[0] < SYNCED_IDS_TTL_SECONDS:
            return cached[1]
        return self._get_supabase_synced_ids()

    def list_all(self) -> List[Dict[str, Any]]:
        docs = self._documents()
        synced_ids = self._recent_synced_ids()
        items = []
        for doc_id, raw in docs:
            norm = self._normalize_doc(doc_id, raw)
            norm["supabase_synced"] = doc_id in synced_ids
            items.append(norm)
        items.sort(key=lambda x: x["doc_id"])
        return items

    def get_one(self, doc_id: str) -> Dict[str, Any]:
        fs = self._get_firestore()
        doc = fs.collection(COLLECTION_NAME).document(doc_id).get()
        if not doc.exists:
            raise NotFoundException("Alphabet", doc_id)
        norm = self._normalize_doc(doc.id, doc.to_dict() or {})
        norm["supabase_synced"] = doc.id in self._get_supabase_synced_ids()
        return norm

    def save_document(
        self,
        doc_id: str,
        payload: Dict[str, Any],
        current_admin: Dict[str, Any],
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        clean_doc = self._validate_doc(payload)
        firebase_saved = False
        firebase_error: Optional[str] = None
        supabase_saved = False
        supabase_error: Optional[str] = None

        try:
            fs = self._get_firestore()
            fs.collection(COLLECTION_NAME).document(doc_id).set(clean_doc)
            firebase_saved = True
            if self._mirror is not None:  # the listener also delivers it; this makes the next list current at once
                self._mirror = {**self._mirror, doc_id: clean_doc}
        except Exception as e:
            firebase_error = str(e)

        supabase_error = self._upsert_supabase(doc_id, clean_doc)
        supabase_saved = supabase_error is None

        audit_service.log(
            admin=current_admin,
            action="alphabet_content:save",
            entity_type="alphabet_content",
            entity_id=doc_id,
            details={
                "alphabet": clean_doc["alphabet"],
                "firebase_saved": firebase_saved,
                "supabase_saved": supabase_saved,
            },
            ip_address=ip_address,
        )

        return {
            "document": self._normalize_doc(doc_id, clean_doc),
            "sync": {
                "firebase_saved": firebase_saved,
                "supabase_saved": supabase_saved,
                "firebase_error": firebase_error,
                "supabase_error": supabase_error,
            },
        }

    def retry_supabase_sync(
        self,
        doc_id: str,
        current_admin: Dict[str, Any],
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        doc = self.get_one(doc_id)
        payload = {
            "alphabet": doc["alphabet"],
            "words": doc["words"],
            "sentences": doc["sentences"],
            "fillBlanks": doc["fillBlanks"],
            "poem": doc["poem"],
            "story": doc["story"],
        }
        supabase_error = self._upsert_supabase(doc_id, payload)
        return {
            "doc_id": doc_id,
            "supabase_saved": supabase_error is None,
            "supabase_error": supabase_error,
        }


firebase_alphabet_service = FirebaseAlphabetService()
