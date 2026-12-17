import uuid
import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional, Dict, Any
from app.repositories.audit_log_repository import audit_log_repo
from app.db.supabase_client import supabase, background_writes

logger = logging.getLogger("speecheasy.audit")

def _is_valid_uuid(val: Any) -> bool:
    if not val:
        return False
    try:
        uuid.UUID(str(val))
        return True
    except (ValueError, TypeError):
        return False

def _fire_and_forget(coro):
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except RuntimeError:
        # Called from an admin request (thread pool, no running loop): persist in the background, in order,
        # instead of making the request wait for Supabase. The entry is already in memory and has its final id.
        try:
            background_writes.submit(coro)
        except Exception as e:
            coro.close()
            logger.warning(f"Error running background task: {e}")

class AuditService:
    @staticmethod
    def log(
        admin: Dict[str, Any],
        action: str,
        entity_type: str,
        entity_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        description: Optional[str] = None,
        reason: Optional[str] = None,
        ip_address: Optional[str] = None
    ):
        """
        Records an immutable administrative action in the operational repository
        and asynchronously persists the record to the Supabase public.audit_logs table.
        """
        raw_admin_id = admin.get("id")
        admin_uuid = raw_admin_id if _is_valid_uuid(raw_admin_id) else None
        admin_email = admin.get("email") or "system@speakeasy.internal"
        admin_name = admin.get("full_name") or admin_email.split("@")[0]
        log_id = str(uuid.uuid4())

        entry = audit_log_repo.create_log(
            admin_id=admin_uuid,
            admin_email=admin_email,
            admin_name=admin_name,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            details=details,
            description=description,
            reason=reason,
            ip_address=ip_address,
            log_id=log_id
        )

        # Sync to Supabase admin_activity_logs table. The insert function is taken now, not when the
        # background write runs, so the write always goes where it would have gone when the action happened.
        insert = supabase.insert

        async def _persist_to_supabase():
            try:
                supa_payload = {
                    "id": log_id,
                    "admin_id": admin_uuid,
                    "admin_email": admin_email,
                    "action": action,
                    "description": entry.get("description") or f"{action} on {entity_type}",
                    "entity_type": entity_type,
                    "entity_id": str(entity_id) if entity_id is not None else None,
                    "before_data": (details or {}).get("before") if isinstance(details, dict) else None,
                    "after_data": (details or {}).get("after") if isinstance(details, dict) else (details if isinstance(details, dict) else None),
                    "created_at": entry["created_at"].isoformat()
                }
                res = await insert("admin_activity_logs", supa_payload)
                if res is None and admin_uuid is not None:
                    # Fallback if admin_uuid is a local seed ID not in public.admins (FK constraint)
                    supa_payload["admin_id"] = None
                    await insert("admin_activity_logs", supa_payload)
            except Exception as e:
                logger.warning(f"Failed to persist admin activity log to Supabase: {e}")

        _fire_and_forget(_persist_to_supabase())
        return entry

audit_service = AuditService()
