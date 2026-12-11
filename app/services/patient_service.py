import json
import logging
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional, List, Tuple
import uuid
from app.repositories.patient_repository import patient_repo
from app.repositories.therapist_repository import therapist_repo
from app.db.database import db
from app.core.exceptions import NotFoundException, BadRequestException, UpstreamDatabaseException
from app.db.supabase_client import supabase_strict, SupabaseError
from app.db.live_sync import latest_logs_by_entity, log_snapshot, USER_SNAPSHOT_ACTIONS, parse_dt
from app.services.audit_service import audit_service
from app.schemas.patient import PatientCreateRequest, PatientUpdateRequest, PatientProfileUpdateRequest, FocusSoundUpdateRequest

logger = logging.getLogger("speecheasy.patients")

_PROFILE_FIELDS = ("parent_name", "child_name", "age", "phone")


def _db_write(action: str, fn, *args):
    try:
        return fn(*args)
    except SupabaseError as e:
        raise UpstreamDatabaseException(f"{action}: {e}")

VALID_URDU_ALPHABETS = {
    "alif", "bay", "pay", "tay", "ttay", "say", "jeem", "chay", "hay", "khay",
    "daal", "ddaal", "zaal", "ray", "rray", "zay", "zhay", "seen", "sheen", "saad",
    "zaad", "toey", "zoey", "ain", "ghain", "fay", "qaaf", "kaaf", "gaaf", "laam",
    "meem", "noon", "wao", "choti_ye", "badi_ye"
}

class PatientService:
    def list_patients(
        self,
        search: Optional[str] = None,
        doctor_code: Optional[str] = None,
        focus_sound: Optional[str] = None,
        is_active: Optional[bool] = None,
        page: int = 1,
        limit: int = 10
    ) -> Tuple[List[Dict[str, Any]], int]:
        return patient_repo.list_patients(
            search=search,
            doctor_code=doctor_code,
            focus_sound=focus_sound,
            is_active=is_active,
            page=page,
            limit=limit
        )

    def get_patient_by_uid(self, patient_uid: str) -> Dict[str, Any]:
        p = patient_repo.get_by_uid(patient_uid)
        if not p:
            raise NotFoundException("Patient", patient_uid)
        return p

    def create_patient(self, request: PatientCreateRequest, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        if request.doctor_code:
            therapist = therapist_repo.get_by_doctor_code(request.doctor_code)
            if not therapist:
                raise BadRequestException(f"Doctor code '{request.doctor_code}' does not exist.")

        patient_uid = f"pat-{uuid.uuid4().hex[:8]}"
        patient_data = {
            "patient_uid": patient_uid,
            "parent_name": request.parent_name,
            "child_name": request.child_name,
            "age": request.age,
            "phone": request.phone,
            "doctor_code": request.doctor_code,
            "focus_sound": request.focus_sound or "alif",
            "is_active": True,
            "created_at": datetime.now(timezone.utc),
            "updated_at": None
        }

        result = patient_repo.create(patient_data)

        audit_service.log(
            admin=current_admin,
            action="patient:create",
            entity_type="patient",
            entity_id=patient_uid,
            details={"child_name": request.child_name, "parent_name": request.parent_name},
            ip_address=ip_address
        )

        return patient_repo.get_by_uid(patient_uid)

    # ------------------------------------------------------------------ helpers
    def _record(self, patient_uid: str) -> Dict[str, Any]:
        """The in-memory record itself (not a copy)."""
        with db._lock:
            p = db.patients.get(patient_uid)
        if not p:
            raise NotFoundException("Patient", patient_uid)
        return p

    @staticmethod
    def _status_for(p: Dict[str, Any]) -> tuple:
        if p.get("has_account", True) and not p.get("user_is_active", True):
            return "inactive", "deactivated"
        if p.get("has_profile", True):
            return "active", None
        return "inactive", "profile_removed"

    def _write_profile(self, patient_uid: str, updates: Dict[str, Any]) -> None:
        p = self._record(patient_uid)
        if "has_account" not in p:  # seed/demo record without a live profile row
            return
        if not p.get("has_profile"):
            raise BadRequestException("This user has no profile in the User App, so profile details cannot be edited.")
        payload = {**updates, "updated_at": datetime.now(timezone.utc).isoformat()}
        rows = _db_write("Profile could not be updated", supabase_strict.update, "profiles", {"patient_uid": f"eq.{patient_uid}"}, payload)
        if not rows:
            raise UpstreamDatabaseException("The profile was not found in the database.")

    def _set_account_active(self, patient_uid: str, active: bool) -> None:
        p = self._record(patient_uid)
        if not p.get("has_account", True):
            raise BadRequestException("This profile has no app account (users row), so its account status cannot be changed.")
        if "has_account" in p:  # live record
            rows = _db_write("Account status could not be updated", supabase_strict.update, "users",
                             {"id": f"eq.{patient_uid}"},
                             {"is_active": active, "updated_at": datetime.now(timezone.utc).isoformat()})
            if not rows:
                raise UpstreamDatabaseException("The user account was not found in the database.")
            if not active:
                # End the user's open sessions so the disabled account is signed out of the User App
                _db_write("Sessions could not be revoked", supabase_strict.update, "refresh_sessions",
                          {"user_id": f"eq.{patient_uid}", "is_revoked": "eq.false"}, {"is_revoked": True})
        with db._lock:
            p["user_is_active"] = active
            status, reason = self._status_for(p)
            p.update({"account_status": status, "status_reason": reason, "is_active": status == "active"})

    def _unlink(self, p: Dict[str, Any]) -> int:
        link_ids = list(p.get("link_ids") or [])
        for link_id in link_ids:
            _db_write("Therapist link could not be removed", supabase_strict.delete, "patients", {"id": f"eq.{link_id}"})
        with db._lock:
            for link_id in link_ids:
                db.patient_links.pop(link_id, None)
            p.update({"doctor_id": None, "doctor_code": None, "therapist_name": None, "link_ids": []})
        return len(link_ids)

    def _link(self, p: Dict[str, Any], therapist: Dict[str, Any]) -> None:
        if therapist.get("status") != "approved":
            raise BadRequestException("Patients can only be linked to an approved therapist.")
        self._unlink(p)
        row = {
            "doctor_id": therapist["id"],
            "name": p.get("child_name") or p.get("parent_name") or "Child",
            "age": p.get("age_value"),
            "phone": p.get("phone") or None,
            "parent_email": p.get("email") or None,
            "patient_uid": p["patient_uid"],
        }
        rows = _db_write("Therapist link could not be created", supabase_strict.insert, "patients", row)
        link_id = str(rows[0]["id"]) if rows and rows[0].get("id") else None
        with db._lock:
            if link_id:
                db.patient_links[link_id] = {**row, "id": link_id, "resolved_patient_uid": p["patient_uid"],
                                             "created_at": datetime.now(timezone.utc)}
            p.update({"doctor_id": therapist["id"], "doctor_code": therapist.get("doctor_code"),
                      "therapist_name": therapist.get("full_name"), "link_ids": [link_id] if link_id else []})

    # ------------------------------------------------------------------ updates
    def update_patient(self, patient_uid: str, request: PatientUpdateRequest, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        p = self._record(patient_uid)
        live = "has_account" in p

        updates = request.model_dump(exclude_unset=True)
        if not updates:
            return self.get_patient_by_uid(patient_uid)

        therapist = None
        if "doctor_code" in updates and updates["doctor_code"]:
            therapist = therapist_repo.get_by_doctor_code(updates["doctor_code"])
            if not therapist:
                raise BadRequestException(f"Doctor code '{updates['doctor_code']}' does not exist.")

        profile_updates = {k: updates[k] for k in _PROFILE_FIELDS if k in updates}
        if live:
            if profile_updates:
                self._write_profile(patient_uid, profile_updates)
                with db._lock:
                    p.update(profile_updates)
                    if "child_name" in profile_updates:
                        p["name"] = profile_updates["child_name"]
                    if "age" in profile_updates:
                        p["age_value"] = profile_updates["age"]
            if "doctor_code" in updates:
                if therapist:
                    self._link(p, therapist)
                else:
                    self._unlink(p)
            if "is_active" in updates and updates["is_active"] is not None:
                self._set_account_active(patient_uid, bool(updates["is_active"]))
            if "focus_sound" in updates:
                # focus_sound rows are written by the User App (sound letter + alphabet + progress);
                # the admin value is kept in memory only, as before.
                with db._lock:
                    p["focus_sound"] = updates["focus_sound"]
            db.mark_admin_mutation()
        else:
            patient_repo.update(patient_uid, updates)

        audit_service.log(
            admin=current_admin,
            action="patient:update",
            entity_type="patient",
            entity_id=patient_uid,
            details={"after": updates},
            ip_address=ip_address
        )

        return self.get_patient_by_uid(patient_uid)

    def update_profile(self, patient_uid: str, request: PatientProfileUpdateRequest, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        p = self._record(patient_uid)

        updates = {
            "parent_name": request.parent_name,
            "child_name": request.child_name,
            "age": request.age,
            "phone": request.phone
        }
        if "has_account" in p:
            self._write_profile(patient_uid, updates)
            with db._lock:
                p.update(updates)
                p["name"] = request.child_name
                p["age_value"] = request.age
            db.mark_admin_mutation()
        else:
            patient_repo.update(patient_uid, updates)

        audit_service.log(
            admin=current_admin,
            action="patient:profile_update",
            entity_type="patient",
            entity_id=patient_uid,
            details={"after": updates},
            ip_address=ip_address
        )

        return self.get_patient_by_uid(patient_uid)

    def update_focus_sound(self, patient_uid: str, request: FocusSoundUpdateRequest, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        self.get_patient_by_uid(patient_uid)

        sound = request.focus_sound.lower().strip()
        if sound not in VALID_URDU_ALPHABETS:
            raise BadRequestException(f"'{sound}' is not recognized as a valid Urdu phonetic alphabet.")

        updates = {"focus_sound": sound}
        patient_repo.update(patient_uid, updates)

        audit_service.log(
            admin=current_admin,
            action="patient:focus_sound_update",
            entity_type="patient",
            entity_id=patient_uid,
            details={"focus_sound": sound},
            ip_address=ip_address
        )

        return self.get_patient_by_uid(patient_uid)

    def deactivate_patient(self, patient_uid: str, current_admin: Dict[str, Any], reason: Optional[str] = None, ip_address: Optional[str] = None) -> Dict[str, Any]:
        """Sets users.is_active = false (the existing account status field) and ends open sessions."""
        self._set_account_active(patient_uid, False)
        db.mark_admin_mutation()
        audit_service.log(
            admin=current_admin, action="patient:deactivate", entity_type="patient", entity_id=patient_uid,
            details={"after": {"is_active": False, "reason": reason}}, reason=reason, ip_address=ip_address
        )
        return self.get_patient_by_uid(patient_uid)

    def restore_patient(self, patient_uid: str, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        self._set_account_active(patient_uid, True)
        db.mark_admin_mutation()
        audit_service.log(
            admin=current_admin, action="patient:restore", entity_type="patient", entity_id=patient_uid,
            details={"after": {"is_active": True}}, ip_address=ip_address
        )
        return self.get_patient_by_uid(patient_uid)

    # Child data keyed by patient_uid. ratings first: ratings.patient_uid references profiles.patient_uid.
    _CHILD_TABLES = ("ratings", "notifications", "attempts", "progress_events", "focus_sound", "patient_requests", "patients")

    def delete_patient(self, patient_uid: str, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        """Deletes the family's profile and the child's practice data. The users row (authentication
        account) is kept but disabled (users.is_active = false) so the account stays inspectable."""
        p = self._record(patient_uid)
        patient = self.get_patient_by_uid(patient_uid)

        if "has_account" not in p:  # seed/demo record
            patient_repo.delete(patient_uid)
            audit_service.log(admin=current_admin, action="patient:delete", entity_type="patient", entity_id=patient_uid,
                              details={"child_name": patient.get("child_name"), "parent_name": patient.get("parent_name")},
                              ip_address=ip_address)
            return {"message": f"Patient '{patient.get('child_name')}' deleted successfully."}

        snapshot = {
            "user": {"email": p.get("email"), "auth_provider": p.get("auth_provider"), "created_at": p.get("created_at")} if p.get("has_account") else None,
            "profile": {"parent_name": p.get("parent_name"), "child_name": p.get("child_name"), "age": p.get("age_value"),
                        "phone": p.get("phone"), "patient_uid": patient_uid} if (p.get("has_profile") or p.get("child_name")) else None,
            "focus_sound": {"sound": p.get("focus_sound"), "alphabet_name": p.get("focus_alphabet"),
                            "progress": (p.get("overall_progress") or 0) / 100.0} if p.get("focus_sound") else None,
        }

        uid_filter = {"patient_uid": f"eq.{patient_uid}"}
        removed: Dict[str, int] = {}
        for table in self._CHILD_TABLES:
            removed[table] = len(_db_write(f"Could not delete {table}", supabase_strict.delete, table, uid_filter))
        for link_id in p.get("link_ids") or []:  # links matched by parent_email (patient_uid NULL)
            removed["patients"] += len(_db_write("Could not delete therapist link", supabase_strict.delete, "patients", {"id": f"eq.{link_id}"}))
        removed["profiles"] = len(_db_write("Could not delete profile", supabase_strict.delete, "profiles", uid_filter))
        if p.get("has_account"):
            self._set_account_active(patient_uid, False)

        with db._lock:
            for store in (db.attempts, db.progress_events, db.ratings):
                for k in [k for k, v in store.items() if v.get("patient_uid") == patient_uid]:
                    store.pop(k, None)
            for link_id in p.get("link_ids") or []:
                db.patient_links.pop(link_id, None)
            if p.get("has_account"):
                p.update({"has_profile": False, "account_status": "inactive", "status_reason": "deleted_by_admin",
                          "is_active": False, "doctor_id": None, "doctor_code": None, "therapist_name": None,
                          "link_ids": [], "focus_sound": "", "focus_alphabet": "", "overall_progress": 0.0,
                          "mastery_percentage": 0.0, "streak_days": 0, "last_practice_at": None,
                          "status_changed_at": datetime.now(timezone.utc)})
            else:
                db.patients.pop(patient_uid, None)
        db.mark_admin_mutation(removed_ids=[patient_uid])

        audit_service.log(
            admin=current_admin,
            action="patient:delete",
            entity_type="patient",
            entity_id=patient_uid,
            details={"before": json.loads(json.dumps(snapshot, default=str)), "after": {"removed_rows": removed, "account_disabled": bool(p.get("has_account"))}},
            description=f"Deleted profile of '{patient.get('child_name') or patient.get('parent_name') or patient_uid}' and the child's practice data",
            ip_address=ip_address
        )

        return {"message": f"Patient '{patient.get('child_name')}' deleted successfully.", "removed_rows": removed,
                "account_disabled": bool(p.get("has_account"))}

    # ------------------------------------------------------------------ detail
    def get_patient_detail(self, patient_uid: str) -> Dict[str, Any]:
        """Complete user profile traced across users, profiles, focus_sound, attempts, progress_events,
        patients (therapist links), ratings, patient_requests, appointments and notifications."""
        base = self.get_patient_by_uid(patient_uid)
        with db._lock:
            attempts = sorted([a for a in db.attempts.values() if a.get("patient_uid") == patient_uid],
                              key=lambda a: parse_dt(a.get("created_at")), reverse=True)
            events = sorted([e for e in db.progress_events.values() if e.get("patient_uid") == patient_uid],
                            key=lambda e: parse_dt(e.get("created_at")), reverse=True)
            links = [l for l in db.patient_links.values() if l.get("resolved_patient_uid") == patient_uid]
            ratings = [r for r in db.ratings.values() if r.get("patient_uid") == patient_uid]
            snap_log = latest_logs_by_entity(db.audit_logs, USER_SNAPSHOT_ACTIONS).get(patient_uid)

        by_alpha: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for a in attempts:
            by_alpha[a.get("alphabet_name") or "unknown"].append(a)
        alphabet_progress = []
        for alpha, rows in sorted(by_alpha.items()):
            scores = [float(r.get("score") or 0) for r in rows]
            earned = sum(float(e.get("progress_earned") or 0) for e in events if e.get("alphabet_name") == alpha)
            alphabet_progress.append({
                "alphabet_name": alpha,
                "attempts": len(rows),
                "items_practised": len({r.get("item_id") for r in rows}),
                "passed_attempts": sum(1 for r in rows if r.get("passed")),
                "average_score": round(sum(scores) / len(scores), 1),
                "best_score": max(scores),
                "progress_points_earned": round(earned, 1),
                "levels": sorted({r.get("level_key") for r in rows if r.get("level_key")}),
                "last_attempt_at": parse_dt(rows[0].get("created_at")),
            })

        today = datetime.now(timezone.utc).date()
        def _bucket(rows):
            scores = [float(r.get("score") or 0) for r in rows]
            return len(rows), (round(sum(scores) / len(scores), 1) if scores else 0.0)
        daily = []
        for i in range(13, -1, -1):
            day = today - timedelta(days=i)
            rows = [a for a in attempts if parse_dt(a.get("created_at")).date() == day]
            n, avg = _bucket(rows)
            daily.append({"date": day.isoformat(), "attempts": n, "average_score": avg})
        weekly = []
        week_start = today - timedelta(days=today.weekday())
        for i in range(7, -1, -1):
            start = week_start - timedelta(weeks=i)
            rows = [a for a in attempts if start <= parse_dt(a.get("created_at")).date() < start + timedelta(days=7)]
            n, avg = _bucket(rows)
            weekly.append({"week_start": start.isoformat(), "attempts": n, "average_score": avg,
                           "active_days": len({parse_dt(a.get("created_at")).date() for a in rows})})

        therapist_links = []
        for l in links:
            t = db.therapists.get(l.get("doctor_id")) or {}
            therapist_links.append({"link_id": l.get("id"), "therapist_id": l.get("doctor_id"), "therapist_name": t.get("full_name"),
                                    "doctor_code": t.get("doctor_code"), "therapist_status": t.get("status"),
                                    "child_name": l.get("name"), "linked_at": l.get("created_at")})

        requests_rows, appointments_rows, notifications_count = [], [], 0
        try:
            flt = {"patient_uid": f"eq.{patient_uid}"}
            requests_rows = [{k: r.get(k) for k in ("doctor_id", "patient_name", "status", "created_at", "updated_at")}
                             for r in supabase_strict.select("patient_requests", flt)]
            appointments_rows = [{k: r.get(k) for k in ("doctor_id", "appointment_date", "start_time", "end_time", "status")}
                                 for r in supabase_strict.select("appointments", flt)]
            notifications_count = len(supabase_strict.select("notifications", flt, select="id"))
        except SupabaseError as e:
            logger.warning(f"Could not load live extras for patient {patient_uid}: {e}")

        focus = [{"sound": base.get("focus_sound"), "alphabet_name": base.get("focus_alphabet"),
                  "progress_percent": base.get("overall_progress")}] if base.get("focus_sound") or base.get("focus_alphabet") else []

        return {
            **base,
            "focus_sounds": focus,
            "alphabet_progress": alphabet_progress,
            "daily_history": daily,
            "weekly_history": weekly,
            "recent_attempts": [{k: a.get(k) for k in ("id", "alphabet_name", "level_key", "item_id", "score", "passed", "created_at")} for a in attempts[:25]],
            "progress_events": [{k: e.get(k) for k in ("alphabet_name", "level_key", "item_id", "previous_score", "new_score", "progress_earned", "created_at")} for e in events[:25]],
            "therapist_links": therapist_links,
            "ratings_given": [{"therapist_id": r.get("doctor_id"), "therapist_name": r.get("therapist_name"), "rating": r.get("rating"), "created_at": r.get("created_at")} for r in ratings],
            "patient_requests": requests_rows,
            "appointments": appointments_rows,
            "notifications_count": notifications_count,
            "removal_snapshot": ({"action": snap_log.get("action"), "recorded_at": snap_log.get("created_at"), "data": log_snapshot(snap_log)} if snap_log else None),
        }

patient_service = PatientService()
