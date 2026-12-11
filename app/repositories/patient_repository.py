from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime, timezone
from app.db.database import db

class PatientRepository:
    def list_patients(
        self,
        search: Optional[str] = None,
        doctor_code: Optional[str] = None,
        focus_sound: Optional[str] = None,
        is_active: Optional[bool] = None,
        page: int = 1,
        limit: int = 10
    ) -> Tuple[List[Dict[str, Any]], int]:
        with db._lock:
            items = list(db.patients.values())

            if search:
                s = search.lower()
                items = [
                    p for p in items
                    if s in p.get("child_name", "").lower()
                    or s in p.get("parent_name", "").lower()
                    or s in p.get("phone", "").lower()
                    or s in p.get("patient_uid", "").lower()
                ]

            if doctor_code:
                items = [p for p in items if p.get("doctor_code") == doctor_code]

            if focus_sound:
                items = [p for p in items if p.get("focus_sound") == focus_sound]

            if is_active is not None:
                items = [p for p in items if p.get("is_active") == is_active]

            # Calculate stats for each patient
            enriched = []
            for p in items:
                uid = p["patient_uid"]
                pat_attempts = [a for a in db.attempts.values() if a["patient_uid"] == uid]
                total_att = len(pat_attempts)
                passed_att = len([a for a in pat_attempts if a.get("passed")])
                avg_score = sum(a.get("score", 0) for a in pat_attempts) / total_att if total_att > 0 else 0.0
                mastery = (passed_att / total_att * 100.0) if total_att > 0 else 0.0

                p_copy = p.copy()
                p_copy["total_attempts"] = total_att
                p_copy["average_score"] = round(avg_score, 1)
                p_copy["mastery_percentage"] = round(mastery, 1)
                enriched.append(p_copy)

            enriched.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)

            total = len(enriched)
            start = (page - 1) * limit
            end = start + limit
            paged = enriched[start:end]

            return paged, total

    def get_by_uid(self, patient_uid: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            p = db.patients.get(patient_uid)
            if not p:
                return None
            
            pat_attempts = [a for a in db.attempts.values() if a["patient_uid"] == patient_uid]
            total_att = len(pat_attempts)
            passed_att = len([a for a in pat_attempts if a.get("passed")])
            avg_score = sum(a.get("score", 0) for a in pat_attempts) / total_att if total_att > 0 else 0.0
            mastery = (passed_att / total_att * 100.0) if total_att > 0 else 0.0

            p_copy = p.copy()
            p_copy["total_attempts"] = total_att
            p_copy["average_score"] = round(avg_score, 1)
            p_copy["mastery_percentage"] = round(mastery, 1)
            return p_copy

    def create(self, data: Dict[str, Any]) -> Dict[str, Any]:
        with db._lock:
            db.patients[data["patient_uid"]] = data
            return data

    def update(self, patient_uid: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        with db._lock:
            if patient_uid not in db.patients:
                return None
            updates["updated_at"] = datetime.now(timezone.utc)
            db.patients[patient_uid].update(updates)
            return db.patients[patient_uid]

    def delete(self, patient_uid: str) -> bool:
        with db._lock:
            if patient_uid in db.patients:
                del db.patients[patient_uid]
                return True
            return False

patient_repo = PatientRepository()
