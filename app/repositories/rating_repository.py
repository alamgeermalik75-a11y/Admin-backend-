from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime
from app.db.database import db

class RatingRepository:
    def list_ratings(
        self,
        therapist_id: Optional[str] = None,
        patient_uid: Optional[str] = None,
        rating_value: Optional[int] = None,
        moderation_status: Optional[str] = None,
        page: int = 1,
        limit: int = 20
    ) -> Tuple[List[Dict[str, Any]], int, float]:
        with db._lock:
            items = list(db.ratings.values())

            if therapist_id:
                items = [r for r in items if r.get("therapist_id") == therapist_id]

            if patient_uid:
                items = [r for r in items if r.get("patient_uid") == patient_uid]

            if rating_value:
                items = [r for r in items if r.get("rating_value") == rating_value]

            if moderation_status:
                items = [r for r in items if r.get("moderation_status") == moderation_status]

            avg_rating = sum(r.get("rating_value", r.get("rating", 5)) for r in items) / len(items) if items else 0.0

            items.sort(key=lambda x: x.get("created_at", datetime.min), reverse=True)
            total = len(items)
            start = (page - 1) * limit
            end = start + limit
            paged = items[start:end]

            enriched = []
            for r in paged:
                r_copy = r.copy()
                doc_id = r.get("therapist_id") or r.get("doctor_id") or ""
                r_copy["therapist_id"] = doc_id
                r_copy["doctor_id"] = doc_id
                therapist = db.therapists.get(doc_id)
                if therapist:
                    r_copy["therapist_name"] = therapist.get("full_name") or "Assigned Therapist"
                    r_copy["doctor_code"] = therapist.get("doctor_code") or ""
                
                p_uid = r.get("patient_uid") or ""
                patient = db.patients.get(p_uid)
                if patient:
                    r_copy["patient_name"] = patient.get("child_name") or patient.get("parent_name") or "Learner"

                val = r.get("rating_value") or r.get("rating") or 5
                val = max(1, min(5, int(val)))
                r_copy["rating"] = val
                r_copy["rating_value"] = val
                enriched.append(r_copy)

            return enriched, total, round(avg_rating, 2)

    def get_by_id(self, rating_id: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            return db.ratings.get(rating_id)

    def update_moderation(
        self,
        rating_id: str,
        status: str,
        notes: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        with db._lock:
            if rating_id not in db.ratings:
                return None
            db.ratings[rating_id]["moderation_status"] = status
            db.ratings[rating_id]["is_moderated"] = True
            db.ratings[rating_id]["moderation_notes"] = notes
            return db.ratings[rating_id]

    def delete(self, rating_id: str) -> bool:
        with db._lock:
            if rating_id in db.ratings:
                del db.ratings[rating_id]
                return True
            return False

rating_repo = RatingRepository()
