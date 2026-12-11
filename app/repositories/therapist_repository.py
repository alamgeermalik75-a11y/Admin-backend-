from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime, timezone
from app.db.database import db

class TherapistRepository:
    def list_therapists(
        self,
        search: Optional[str] = None,
        status: Optional[str] = None,
        is_active: Optional[bool] = None,
        sort_by: str = "created_at",
        sort_desc: bool = True,
        page: int = 1,
        limit: int = 10
    ) -> Tuple[List[Dict[str, Any]], int]:
        with db._lock:
            items = list(db.therapists.values())

            if search:
                s = search.lower()
                items = [
                    t for t in items
                    if s in t.get("full_name", "").lower()
                    or s in t.get("email", "").lower()
                    or (t.get("doctor_code") and s in t.get("doctor_code", "").lower())
                    or (t.get("specialization") and s in t.get("specialization", "").lower())
                ]

            if status:
                items = [t for t in items if t.get("status", "").lower() == status.lower()]

            if is_active is not None:
                items = [t for t in items if t.get("is_active") == is_active]

            # Sorting
            def sort_key(item):
                val = item.get(sort_by)
                if val is None:
                    return ""
                return val

            items.sort(key=sort_key, reverse=sort_desc)

            total = len(items)
            start = (page - 1) * limit
            end = start + limit
            paged = items[start:end]

            enriched = [self.enrich(t) for t in paged]

            return enriched, total

    def enrich(self, t: Dict[str, Any]) -> Dict[str, Any]:
        """Adds assigned patients (public.patients links) and rating statistics (public.ratings)."""
        with db._lock:
            t_copy = t.copy()
            t_id = t["id"]
            links = [l for l in db.patient_links.values() if l.get("doctor_id") == t_id]
            if not db.patient_links:
                # Seed/demo data (no live links loaded): fall back to doctor-code matching
                links = [
                    {"id": p.get("patient_uid"), "resolved_patient_uid": p.get("patient_uid"), "name": p.get("child_name"),
                     "age": p.get("age"), "phone": p.get("phone"), "parent_email": None, "created_at": p.get("created_at")}
                    for p in db.patients.values()
                    if (t.get("doctor_code") and p.get("doctor_code") == t.get("doctor_code")) or p.get("doctor_id") == t_id
                ]
            assigned = []
            for l in sorted(links, key=lambda x: str(x.get("created_at") or ""), reverse=True):
                person = db.patients.get(l.get("resolved_patient_uid") or "") or {}
                assigned.append({
                    "link_id": str(l.get("id") or ""),
                    "patient_uid": l.get("resolved_patient_uid") or l.get("patient_uid"),
                    "name": l.get("name") or person.get("child_name") or "",
                    "age": l.get("age") if l.get("age") is not None else person.get("age_value"),
                    "phone": l.get("phone") or person.get("phone"),
                    "parent_email": l.get("parent_email") or person.get("email"),
                    "focus_sound": person.get("focus_sound") or None,
                    "account_status": person.get("account_status"),
                    "has_app_account": bool(person.get("has_account")),
                    "linked_at": l.get("created_at"),
                })
            t_copy["assigned_patients"] = assigned
            t_copy["assigned_patients_count"] = len(assigned)

            t_ratings = [r for r in db.ratings.values() if r.get("therapist_id") == t_id or r.get("doctor_id") == t_id]
            t_copy["total_reviews"] = len(t_ratings)
            if t_ratings:
                t_copy["rating"] = round(sum(r.get("rating_value", r.get("rating", 0)) for r in t_ratings) / len(t_ratings), 1)
            else:
                t_copy["rating"] = float(t.get("db_rating", t.get("rating")) or 0.0)
            return t_copy

    def get_by_id(self, therapist_id: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            return db.therapists.get(therapist_id)

    def get_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            for t in db.therapists.values():
                if t.get("email", "").lower() == email.lower():
                    return t
            return None

    def get_by_doctor_code(self, doctor_code: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            for t in db.therapists.values():
                if t.get("doctor_code") == doctor_code:
                    return t
            return None

    def create(self, data: Dict[str, Any]) -> Dict[str, Any]:
        with db._lock:
            db.therapists[data["id"]] = data
            return data

    def update(self, therapist_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        with db._lock:
            if therapist_id not in db.therapists:
                return None
            updates["updated_at"] = datetime.now(timezone.utc)
            db.therapists[therapist_id].update(updates)
            return db.therapists[therapist_id]

    def delete(self, therapist_id: str) -> bool:
        with db._lock:
            if therapist_id in db.therapists:
                del db.therapists[therapist_id]
                return True
            return False

therapist_repo = TherapistRepository()
