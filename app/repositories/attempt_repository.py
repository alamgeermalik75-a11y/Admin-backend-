from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime, timezone
from app.db.database import db


def _to_dt(val: Any) -> datetime:
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    if isinstance(val, str) and val.strip():
        try:
            dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            pass
    return datetime.min.replace(tzinfo=timezone.utc)


class AttemptRepository:
    def list_attempts(
        self,
        patient_uid: Optional[str] = None,
        alphabet_name: Optional[str] = None,
        category: Optional[str] = None,
        passed: Optional[bool] = None,
        min_score: Optional[float] = None,
        max_score: Optional[float] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        page: int = 1,
        limit: int = 20
    ) -> Tuple[List[Dict[str, Any]], int]:
        with db._lock:
            items = list(db.attempts.values())

            if patient_uid:
                items = [a for a in items if a.get("patient_uid") == patient_uid]

            if alphabet_name:
                items = [a for a in items if a.get("alphabet_name", "").lower() == alphabet_name.lower()]

            if category:
                items = [a for a in items if a.get("category", "").lower() == category.lower()]

            if passed is not None:
                items = [a for a in items if a.get("passed") == passed]

            if min_score is not None:
                items = [a for a in items if a.get("score", 0) >= min_score]

            if max_score is not None:
                items = [a for a in items if a.get("score", 0) <= max_score]

            if start_date:
                items = [a for a in items if _to_dt(a.get("created_at")) >= _to_dt(start_date)]

            if end_date:
                items = [a for a in items if _to_dt(a.get("created_at")) <= _to_dt(end_date)]

            items.sort(key=lambda x: _to_dt(x.get("created_at")), reverse=True)

            total = len(items)
            start = (page - 1) * limit
            end = start + limit
            paged = items[start:end]

            return paged, total

    def get_by_id(self, attempt_id: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            return db.attempts.get(attempt_id)

    def get_best_scores_for_patient(self, patient_uid: str) -> Dict[str, Dict[str, Any]]:
        """
        Maintains best score per (item_id, alphabet_name, level_key).
        Pass rule: score >= 70.
        """
        with db._lock:
            patient_attempts = [a for a in db.attempts.values() if a.get("patient_uid") == patient_uid]
            best_map: Dict[str, Dict[str, Any]] = {}
            
            for att in patient_attempts:
                key = f"{att.get('alphabet_name')}_{att.get('level_key')}_{att.get('category')}_{att.get('item_id')}"
                if key not in best_map or att.get("score", 0) > best_map[key].get("score", 0):
                    best_map[key] = att

            return best_map

    def list_progress_events(
        self,
        patient_uid: Optional[str] = None,
        page: int = 1,
        limit: int = 20
    ) -> Tuple[List[Dict[str, Any]], int]:
        with db._lock:
            items = list(db.progress_events.values())
            if patient_uid:
                items = [e for e in items if e.get("patient_uid") == patient_uid]

            items.sort(key=lambda x: x.get("created_at", datetime.min), reverse=True)

            total = len(items)
            start = (page - 1) * limit
            end = start + limit
            return items[start:end], total

    def get_progress_event_by_id(self, event_id: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            return db.progress_events.get(event_id)

attempt_repo = AttemptRepository()
