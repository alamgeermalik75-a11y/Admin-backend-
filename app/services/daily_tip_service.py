import asyncio
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List
import uuid
from app.repositories.daily_tip_repository import daily_tip_repo
from app.core.exceptions import NotFoundException, UpstreamDatabaseException
from app.services.audit_service import audit_service
from app.schemas.daily_tip import DailyTipCreateRequest, DailyTipUpdateRequest
from app.db.supabase_client import supabase_strict, SupabaseError
from app.db.database import db

logger = logging.getLogger("speecheasy.daily_tips")

def _fire_and_forget(coro):
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except RuntimeError:
        try:
            asyncio.run(coro)
        except Exception as e:
            logger.warning(f"Error executing daily tip task: {e}")

class DailyTipService:
    @staticmethod
    def _write(action, tip_id: str) -> None:
        """Writes to Supabase before the in-memory copy changes. Tips with a non-numeric id never reached the database."""
        if not str(tip_id).isdigit():
            return
        try:
            action()
        except SupabaseError as e:
            logger.error(f"Daily tip {tip_id} could not be saved: {e}")
            raise UpstreamDatabaseException("The daily tip change could not be saved to the database. Nothing was changed; please try again.")

    def list_tips(self, is_active: Optional[bool] = None) -> List[Dict[str, Any]]:
        return daily_tip_repo.list_tips(is_active=is_active)

    def get_by_id(self, tip_id: str) -> Dict[str, Any]:
        tip = daily_tip_repo.get_by_id(tip_id)
        if not tip:
            raise NotFoundException("Daily Tip", tip_id)
        return tip

    def create(self, request: DailyTipCreateRequest, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        tip_text = request.tip_text or request.content or request.title or "Clinical Daily Guidance"
        title = request.title or (tip_text[:40] + "..." if len(tip_text) > 40 else tip_text)
        sort_ord = request.sort_order if request.sort_order is not None else (request.order_index or 0)
        now = datetime.now(timezone.utc)
        # Saved to Supabase first; the tip gets the database id.
        try:
            rows = supabase_strict.insert("daily_tips", {
                "tip_text": tip_text,
                "is_active": request.is_active,
                "sort_order": sort_ord,
                "created_at": now.isoformat()
            })
        except SupabaseError as e:
            logger.error(f"Daily tip could not be saved: {e}")
            raise UpstreamDatabaseException("The daily tip could not be saved to the database. Please try again.")
        temp_id = str(rows[0]["id"]) if rows and rows[0].get("id") is not None else f"tip-{uuid.uuid4().hex[:8]}"

        tip_data = {
            "id": temp_id,
            "tip_text": tip_text,
            "title": title,
            "content": tip_text,
            "category": request.category or "General",
            "sort_order": sort_ord,
            "order_index": sort_ord,
            "is_active": request.is_active,
            "created_at": now,
            "updated_at": None
        }
        result = daily_tip_repo.create(tip_data)

        audit_service.log(
            admin=current_admin,
            action="daily_tip:create",
            entity_type="daily_tip",
            entity_id=temp_id,
            description=f"Daily tip created: '{title}' by {current_admin.get('email')}",
            details={"title": title, "tip_text": tip_text, "is_active": request.is_active},
            ip_address=ip_address
        )
        return result

    def update(self, tip_id: str, request: DailyTipUpdateRequest, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        self.get_by_id(tip_id)
        now = datetime.now(timezone.utc)

        updates = request.model_dump(exclude_unset=True)
        if not updates:
            return self.get_by_id(tip_id)

        if "tip_text" in updates or "content" in updates:
            txt = updates.get("tip_text") or updates.get("content")
            updates["tip_text"] = txt
            updates["content"] = txt
        if "sort_order" in updates or "order_index" in updates:
            s_ord = updates.get("sort_order") if "sort_order" in updates else updates.get("order_index")
            updates["sort_order"] = s_ord
            updates["order_index"] = s_ord

        supa_payload = {k: updates[k] for k in ("tip_text", "is_active", "sort_order") if k in updates}
        if supa_payload:
            self._write(lambda: supabase_strict.update("daily_tips", {"id": f"eq.{tip_id}"}, supa_payload), tip_id)
        updated = daily_tip_repo.update(tip_id, updates)

        audit_service.log(
            admin=current_admin,
            action="daily_tip:update",
            entity_type="daily_tip",
            entity_id=tip_id,
            description=f"Daily tip #{tip_id} modified by {current_admin.get('email')}",
            details=updates,
            ip_address=ip_address
        )
        return updated

    def toggle_status(self, tip_id: str, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        tip = self.get_by_id(tip_id)
        new_active = not tip.get("is_active", True)
        return self.update(tip_id, DailyTipUpdateRequest(is_active=new_active), current_admin, ip_address=ip_address)

    def delete(self, tip_id: str, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        tip = self.get_by_id(tip_id)
        self._write(lambda: supabase_strict.delete("daily_tips", {"id": f"eq.{tip_id}"}), tip_id)
        daily_tip_repo.delete(tip_id)

        audit_service.log(
            admin=current_admin,
            action="daily_tip:delete",
            entity_type="daily_tip",
            entity_id=tip_id,
            description=f"Daily tip #{tip_id} deleted by {current_admin.get('email')}",
            details={"title": tip.get("title"), "tip_text": tip.get("tip_text")},
            ip_address=ip_address
        )
        return {"message": f"Daily Tip '{tip.get('title')}' deleted successfully."}

daily_tip_service = DailyTipService()
