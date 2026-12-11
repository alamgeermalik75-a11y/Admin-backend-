import asyncio
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List, Tuple
import uuid
from app.repositories.notification_repository import notification_repo
from app.db.database import db
from app.core.exceptions import NotFoundException, BadRequestException
from app.services.audit_service import audit_service
from app.schemas.notification import NotificationCreateRequest, NotificationUpdateRequest, NotificationSendRequest
from app.db.supabase_client import supabase

logger = logging.getLogger("speecheasy.notifications")

def _fire_and_forget(coro):
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except RuntimeError:
        try:
            asyncio.run(coro)
        except Exception as e:
            logger.warning(f"Error executing notification async task: {e}")

class NotificationService:
    def _enrich_notification(self, notif: Dict[str, Any]) -> Dict[str, Any]:
        """Resolves recipient name, role, and details based on patient_uid."""
        data = dict(notif)
        p_uid = data.get("patient_uid")
        
        # Check if matched with a patient
        if p_uid and p_uid in db.patients:
            patient = db.patients[p_uid]
            data["recipient_name"] = patient.get("child_name") or patient.get("name") or f"Patient ({p_uid[:8]})"
            data["recipient_type"] = "patient"
        # Check if matched with a therapist (therapist id passed in patient_uid field)
        elif p_uid and p_uid in db.therapists:
            therapist = db.therapists[p_uid]
            data["recipient_name"] = f"Dr. {therapist.get('full_name')}"
            data["recipient_type"] = "therapist"
        elif not p_uid or p_uid == "all":
            data["recipient_name"] = "All System Users"
            data["recipient_type"] = "broadcast"
        else:
            data["recipient_name"] = f"User ({p_uid})"
            data["recipient_type"] = "patient"

        # Resolve admin name who sent it
        admin_id = data.get("sent_by_admin_id")
        if admin_id and admin_id in db.admins:
            data["sent_by_admin_name"] = db.admins[admin_id].get("full_name") or db.admins[admin_id].get("email")
        else:
            data["sent_by_admin_name"] = "Super Admin"

        return data

    def list_notifications(self, page: int = 1, limit: int = 20) -> Tuple[List[Dict[str, Any]], int]:
        items, total = notification_repo.list_notifications(page=page, limit=limit)
        enriched = [self._enrich_notification(item) for item in items]
        return enriched, total

    def get_by_id(self, notif_id: str) -> Dict[str, Any]:
        notif = notification_repo.get_by_id(notif_id)
        if not notif:
            raise NotFoundException("Notification", notif_id)
        return self._enrich_notification(notif)

    def create(self, request: NotificationCreateRequest, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        return self.send(request, current_admin, ip_address=ip_address)

    def send(self, request: NotificationSendRequest, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        target_type = request.target_type.lower() if request.target_type else "all"
        icon = request.icon or "📢"
        message = request.message
        title = request.title or (message[:40] + "..." if len(message) > 40 else message)

        recipients_to_create: List[Dict[str, Any]] = []

        if target_type == "patient" or target_type == "individual":
            p_uid = request.patient_uid or (request.target_patient_uids[0] if request.target_patient_uids else None)
            if not p_uid:
                raise BadRequestException("A valid patient UID is required.")
            recipients_to_create.append({"patient_uid": p_uid, "type": "patient"})

        elif target_type == "therapist" or target_type == "therapists":
            raise BadRequestException("Therapist notification targeting is not supported because public.notifications only stores patient_uid.")

        elif target_type == "selected":
            uids = request.target_patient_uids or request.target_uids or []
            if not uids:
                raise BadRequestException("Target recipient list cannot be empty.")
            for u in uids:
                recipients_to_create.append({"patient_uid": u, "type": "patient"})

        elif target_type == "patients":
            # Send to all registered patients
            if not db.patients:
                raise BadRequestException("No patients available to notify.")
            for p_uid, patient in db.patients.items():
                # Only families with an active account and profile (skip removed/deleted accounts)
                if not patient.get("is_active", True):
                    continue
                recipients_to_create.append({"patient_uid": p_uid, "type": "patient"})

        else:
            raise BadRequestException("Broadcast notifications are not supported because public.notifications targets individual patient_uid records.")

        first_created = None
        created_count = 0

        for rec in recipients_to_create:
            p_uid = rec.get("patient_uid")
            temp_id = f"notif-{uuid.uuid4().hex[:8]}"
            notif_data = {
                "id": temp_id,
                "title": title,
                "message": message,
                "icon": icon,
                "patient_uid": p_uid,
                "is_read": request.is_read,
                "is_sent": True,
                "target_type": target_type,
                "target_patient_uids": [p_uid] if p_uid else [],
                "sent_by_admin_id": current_admin.get("id"),
                "recipient_count": len(recipients_to_create),
                "created_at": now
            }
            notification_repo.create(notif_data)
            if first_created is None:
                first_created = notif_data
            created_count += 1

            # Async Supabase insert to public.notifications
            async def _persist_notif(nid=temp_id, uid=p_uid, ic=icon, msg=message):
                try:
                    payload = {
                        "patient_uid": uid,
                        "icon": ic,
                        "message": msg,
                        "is_read": False,
                        "created_at": now.isoformat()
                    }
                    inserted = await supabase.insert("notifications", payload)
                    if inserted and inserted.get("id"):
                        real_id = str(inserted["id"])
                        with db._lock:
                            if nid in db.notifications:
                                item = db.notifications.pop(nid)
                                item["id"] = real_id
                                db.notifications[real_id] = item
                except Exception as e:
                    logger.warning(f"Failed to persist notification to Supabase: {e}")

            _fire_and_forget(_persist_notif())

        # Audit Log
        target_summary = f"{target_type} ({created_count} recipients)"
        audit_service.log(
            admin=current_admin,
            action="notification:send",
            entity_type="notification",
            entity_id=str(first_created.get("id")) if first_created else "broadcast",
            description=f"Notification dispatched to {target_summary}: '{title}'",
            details={
                "title": title,
                "message": message,
                "target_type": target_type,
                "recipient_count": created_count,
                "icon": icon
            },
            ip_address=ip_address
        )

        return self._enrich_notification(first_created or {
            "id": f"notif-{uuid.uuid4().hex[:8]}",
            "title": title,
            "message": message,
            "icon": icon,
            "is_read": False,
            "created_at": now
        })

    def update(self, notif_id: str, request: NotificationUpdateRequest, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        self.get_by_id(notif_id)
        updates = request.model_dump(exclude_unset=True)
        if not updates:
            return self.get_by_id(notif_id)

        updated = notification_repo.update(notif_id, updates)

        # Sync update to Supabase
        async def _persist_update():
            try:
                supa_payload = {}
                if "message" in updates:
                    supa_payload["message"] = updates["message"]
                if "icon" in updates:
                    supa_payload["icon"] = updates["icon"]
                if "patient_uid" in updates:
                    supa_payload["patient_uid"] = updates["patient_uid"]
                if "is_read" in updates:
                    supa_payload["is_read"] = updates["is_read"]
                if supa_payload:
                    await supabase.update("notifications", "id", notif_id, supa_payload)
            except Exception as e:
                logger.warning(f"Failed to sync notification update to Supabase: {e}")

        _fire_and_forget(_persist_update())

        audit_service.log(
            admin=current_admin,
            action="notification:update",
            entity_type="notification",
            entity_id=notif_id,
            description=f"Notification #{notif_id} modified by {current_admin.get('email')}",
            details=updates,
            ip_address=ip_address
        )
        return self._enrich_notification(updated)

    def delete(self, notif_id: str, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        notif = self.get_by_id(notif_id)
        notification_repo.delete(notif_id)

        # Sync delete to Supabase
        async def _persist_delete():
            try:
                await supabase.delete("notifications", "id", notif_id)
            except Exception as e:
                logger.warning(f"Failed to delete notification from Supabase: {e}")

        _fire_and_forget(_persist_delete())

        audit_service.log(
            admin=current_admin,
            action="notification:delete",
            entity_type="notification",
            entity_id=notif_id,
            description=f"Notification #{notif_id} deleted by {current_admin.get('email')}",
            details={"message": notif.get("message"), "patient_uid": notif.get("patient_uid")},
            ip_address=ip_address
        )
        return {"message": f"Notification #{notif_id} deleted successfully."}

notification_service = NotificationService()

