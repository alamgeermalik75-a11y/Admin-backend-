import asyncio
import json
import logging
from collections import Counter
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List, Tuple
import uuid
from app.repositories.therapist_repository import therapist_repo
from app.repositories.patient_repository import patient_repo
from app.db.database import db
from app.db.supabase_client import supabase, supabase_strict, SupabaseError
from app.core.exceptions import NotFoundException, ConflictException, BadRequestException, UpstreamDatabaseException
from app.services.audit_service import audit_service
from app.schemas.therapist import TherapistCreateRequest, TherapistUpdateRequest, TherapistApproveResponse

logger = logging.getLogger("speecheasy.therapists")

_ALLOWED_THERAPIST_FIELDS = {
    "full_name", "email", "phone", "qualification", "license_number",
    "years_of_experience", "languages_spoken", "consultation_fee",
    "status", "doctor_code", "email_verified"
}

def _fire_and_forget(coro):
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except RuntimeError:
        try:
            asyncio.run(coro)
        except Exception as e:
            logger.warning(f"Error executing therapist Supabase task: {e}")

class TherapistService:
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
        return therapist_repo.list_therapists(
            search=search,
            status=status,
            is_active=is_active,
            sort_by=sort_by,
            sort_desc=sort_desc,
            page=page,
            limit=limit
        )

    def get_therapist_by_id(self, therapist_id: str) -> Dict[str, Any]:
        t = therapist_repo.get_by_id(therapist_id)
        if not t:
            raise NotFoundException("Therapist", therapist_id)
        return t

    def create_therapist(self, request: TherapistCreateRequest, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        if therapist_repo.get_by_email(request.email):
            raise ConflictException(f"Therapist with email '{request.email}' already exists.")

        therapist_id = f"th-{uuid.uuid4().hex[:8]}"
        therapist_data = {
            "id": therapist_id,
            "full_name": request.full_name,
            "email": request.email,
            "phone": request.phone,
            "status": "pending",
            "doctor_code": None,
            "specialization": request.specialization,
            "qualifications": request.qualifications,
            "clinic_address": request.clinic_address,
            "is_active": True,
            "created_at": datetime.now(timezone.utc),
            "updated_at": None
        }

        result = therapist_repo.create(therapist_data)

        audit_service.log(
            admin=current_admin,
            action="therapist:create",
            entity_type="therapist",
            entity_id=therapist_id,
            details={"email": request.email, "full_name": request.full_name},
            ip_address=ip_address
        )

        return result

    def get_therapist_detail(self, therapist_id: str) -> Dict[str, Any]:
        """Complete therapist profile: therapists row, assigned patients (public.patients), ratings,
        plus availability, appointments and patient requests read live from Supabase."""
        detail = therapist_repo.enrich(self.get_therapist_by_id(therapist_id))
        if detail.get("account_state") == "removed":
            return detail
        flt = {"doctor_id": f"eq.{therapist_id}"}
        try:
            detail["availability"] = [
                {k: a.get(k) for k in ("day", "start_time", "end_time", "is_active")}
                for a in supabase_strict.select("availability", flt)
            ]
            appts = supabase_strict.select("appointments", flt, select="status")
            detail["appointment_counts"] = dict(Counter((a.get("status") or "unknown") for a in appts))
            reqs = supabase_strict.select("patient_requests", flt, select="status")
            detail["patient_request_counts"] = dict(Counter((r.get("status") or "unknown") for r in reqs))
        except SupabaseError as e:
            logger.warning(f"Could not load therapist extras for {therapist_id}: {e}")
        return detail

    def _require_live(self, therapist_id: str) -> Dict[str, Any]:
        therapist = self.get_therapist_by_id(therapist_id)
        if therapist.get("account_state") == "removed":
            raise BadRequestException("This therapist removed their account from the Therapist App; it can no longer be changed.")
        return therapist

    def _write_therapist(self, therapist_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Writes to public.therapists and returns the stored row. Raises when the change was not saved."""
        payload = {**updates, "updated_at": datetime.now(timezone.utc).isoformat()}
        try:
            rows = supabase_strict.update("therapists", {"id": f"eq.{therapist_id}"}, payload)
        except SupabaseError as e:
            raise UpstreamDatabaseException(f"Therapist could not be updated: {e}")
        if not rows:
            raise NotFoundException("Therapist", therapist_id)
        return rows[0]

    def update_therapist(self, therapist_id: str, request: TherapistUpdateRequest, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        existing = self._require_live(therapist_id)

        raw_updates = request.model_dump(exclude_unset=True)
        updates = {k: v for k, v in raw_updates.items() if k in _ALLOWED_THERAPIST_FIELDS}
        if not updates:
            return existing

        if "status" in updates and updates["status"] not in ("pending", "approved", "rejected"):
            raise BadRequestException("Therapist status must be 'pending', 'approved', or 'rejected'.")

        if "email" in updates and updates["email"] and updates["email"].lower() != existing.get("email", "").lower():
            if therapist_repo.get_by_email(updates["email"]):
                raise ConflictException(f"Therapist with email '{updates['email']}' already exists.")

        for key in ("phone", "qualification", "license_number", "languages_spoken", "full_name"):
            if key in updates and updates[key] is not None:
                updates[key] = str(updates[key]).strip()

        before = {k: existing.get(k) for k in updates}
        self._write_therapist(therapist_id, updates)
        updated = therapist_repo.update(therapist_id, updates)
        db.mark_admin_mutation()

        audit_service.log(
            admin=current_admin,
            action="therapist:update",
            entity_type="therapist",
            entity_id=therapist_id,
            details={"before": before, "after": updates},
            description=f"Updated details of therapist '{existing.get('full_name')}'",
            ip_address=ip_address
        )

        return therapist_repo.enrich(updated)

    def approve_therapist(self, therapist_id: str, current_admin: Dict[str, Any], reason: Optional[str] = None, ip_address: Optional[str] = None) -> TherapistApproveResponse:
        therapist = self._require_live(therapist_id)

        # Keep the doctor code assigned at registration; generate a unique SPK-XXXX code only if missing
        doctor_code = therapist.get("doctor_code") or db.generate_unique_doctor_code()
        row = self._write_therapist(therapist_id, {"status": "approved", "doctor_code": doctor_code})
        if row.get("status") != "approved":
            raise UpstreamDatabaseException("The approval was not stored by the database.")
        doctor_code = row.get("doctor_code") or doctor_code
        therapist_repo.update(therapist_id, {"status": "approved", "doctor_code": doctor_code, "rejection_reason": None})
        db.mark_admin_mutation()

        audit_service.log(
            admin=current_admin,
            action="therapist:approve",
            entity_type="therapist",
            entity_id=therapist_id,
            details={"before": {"status": therapist.get("status")}, "after": {"status": "approved", "doctor_code": doctor_code}},
            description=f"Approved therapist '{therapist.get('full_name')}' (doctor code {doctor_code})",
            reason=reason or "Clinical credentials and licensing verified.",
            ip_address=ip_address
        )

        return TherapistApproveResponse(
            id=therapist_id,
            status="approved",
            doctor_code=doctor_code,
            message=f"Therapist '{therapist.get('full_name')}' approved successfully with Doctor Code {doctor_code}."
        )

    def reject_therapist(self, therapist_id: str, current_admin: Dict[str, Any], reason: Optional[str] = None, ip_address: Optional[str] = None) -> Dict[str, Any]:
        therapist = self._require_live(therapist_id)
        reason = (reason or "").strip() or "Did not meet clinical licensing criteria."

        row = self._write_therapist(therapist_id, {"status": "rejected"})
        if row.get("status") != "rejected":
            raise UpstreamDatabaseException("The rejection was not stored by the database.")
        updated = therapist_repo.update(therapist_id, {"status": "rejected", "rejection_reason": reason})
        db.mark_admin_mutation()

        # therapists has no reason column: the reason is kept in admin_activity_logs.after_data
        audit_service.log(
            admin=current_admin,
            action="therapist:reject",
            entity_type="therapist",
            entity_id=therapist_id,
            details={"before": {"status": therapist.get("status")}, "after": {"status": "rejected", "reason": reason}},
            description=f"Rejected therapist '{therapist.get('full_name')}': {reason}",
            reason=reason,
            ip_address=ip_address
        )

        return therapist_repo.enrich(updated)

    def deactivate_therapist(self, therapist_id: str, current_admin: Dict[str, Any], reason: Optional[str] = None, ip_address: Optional[str] = None) -> Dict[str, Any]:
        raise BadRequestException("Therapist deactivation is not supported by the current database schema (therapists status only allows pending, approved, rejected).")

    # Tables that reference therapists.id through doctor_id (speecheasy_exact_schema.sql); children first.
    _THERAPIST_CHILD_TABLES = ("availability", "appointments", "email_tokens", "ratings", "patient_requests", "patients")

    def delete_therapist(self, therapist_id: str, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        """Removes the therapist as described in the admin panel: profile and sessions are deleted and
        their patients become unlinked (public.patients link rows are removed; children's own records stay)."""
        therapist = therapist_repo.enrich(self.get_therapist_by_id(therapist_id))
        if therapist.get("account_state") == "removed":
            raise BadRequestException("This therapist already removed their account from the Therapist App.")

        flt = {"doctor_id": f"eq.{therapist_id}"}
        removed_counts: Dict[str, int] = {}
        try:
            for table in self._THERAPIST_CHILD_TABLES:
                removed_counts[table] = len(supabase_strict.delete(table, flt))
            deleted = supabase_strict.delete("therapists", {"id": f"eq.{therapist_id}"})
        except SupabaseError as e:
            raise UpstreamDatabaseException(f"Therapist could not be removed: {e}")
        if not deleted:
            raise UpstreamDatabaseException("The therapist record was not removed by the database.")

        therapist_repo.delete(therapist_id)
        with db._lock:
            for link_id in [l["id"] for l in db.patient_links.values() if l.get("doctor_id") == therapist_id]:
                db.patient_links.pop(link_id, None)
            for p in db.patients.values():
                if p.get("doctor_id") == therapist_id:
                    p.update({"doctor_id": None, "doctor_code": None, "therapist_name": None, "link_ids": []})
            for r_id in [r for r, v in db.ratings.items() if v.get("doctor_id") == therapist_id]:
                db.ratings.pop(r_id, None)
        db.mark_admin_mutation(removed_ids=[therapist_id])

        snapshot = {k: v for k, v in therapist.items() if k not in ("assigned_patients", "has_password")}
        audit_service.log(
            admin=current_admin,
            action="therapist:delete",
            entity_type="therapist",
            entity_id=therapist_id,
            details={"before": json.loads(json.dumps(snapshot, default=str)), "after": {"removed_rows": removed_counts}},
            description=f"Removed therapist '{therapist.get('full_name')}' and unlinked {removed_counts.get('patients', 0)} patient(s)",
            ip_address=ip_address
        )

        return {"message": f"Therapist '{therapist.get('full_name')}' deleted successfully.", "removed_rows": removed_counts}

therapist_service = TherapistService()
