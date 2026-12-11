import asyncio
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List, Tuple
import uuid
from app.repositories.curriculum_repository import curriculum_repo
from app.core.exceptions import NotFoundException, BadRequestException
from app.services.audit_service import audit_service
from app.schemas.curriculum import CurriculumCreateRequest, CurriculumUpdateRequest
from app.db.supabase_client import supabase

logger = logging.getLogger("speecheasy.curriculum")

def _fire_and_forget(coro):
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except RuntimeError:
        try:
            asyncio.run(coro)
        except Exception as e:
            logger.warning(f"Error executing curriculum Supabase task: {e}")

class CurriculumService:
    def list_curriculum(
        self,
        alphabet_name: Optional[str] = None,
        level_key: Optional[str] = None,
        category: Optional[str] = None,
        is_active: Optional[bool] = None,
        page: int = 1,
        limit: int = 20
    ) -> Tuple[List[Dict[str, Any]], int]:
        return curriculum_repo.list_curriculum(
            alphabet_name=alphabet_name,
            level_key=level_key,
            category=category,
            is_active=is_active,
            page=page,
            limit=limit
        )

    def get_by_id(self, item_id: str) -> Dict[str, Any]:
        item = curriculum_repo.get_by_id(item_id)
        if not item:
            raise NotFoundException("Curriculum item", item_id)
        return item

    def create(self, request: CurriculumCreateRequest, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        item_id = request.item_id or f"curr-{uuid.uuid4().hex[:8]}"
        if curriculum_repo.get_by_id(item_id):
            raise BadRequestException(f"Curriculum item with ID '{item_id}' already exists.")

        item_data = {
            "item_id": item_id,
            "alphabet_name": request.alphabet_name.lower().strip(),
            "level_key": request.level_key.lower().strip(),
            "category": request.category,
            "title": request.title,
            "urdu_text": request.urdu_text,
            "roman_text": request.roman_text,
            "english_translation": request.english_translation,
            "audio_url": request.audio_url,
            "image_url": request.image_url,
            "order_index": request.order_index,
            "is_active": request.is_active,
            "created_at": datetime.now(timezone.utc),
            "updated_at": None
        }

        result = curriculum_repo.create(item_data)
        _fire_and_forget(supabase.insert("curriculum", {
            "item_id": item_id,
            "alphabet_name": item_data["alphabet_name"],
            "level_key": item_data["level_key"],
            "category": item_data["category"],
            "title": item_data["title"],
            "urdu_text": item_data["urdu_text"],
            "roman_text": item_data["roman_text"],
            "english_translation": item_data["english_translation"],
            "audio_url": item_data["audio_url"],
            "image_url": item_data["image_url"],
            "order_index": item_data["order_index"],
            "is_active": item_data["is_active"],
            "created_at": item_data["created_at"].isoformat(),
        }))

        audit_service.log(
            admin=current_admin,
            action="curriculum:create",
            entity_type="curriculum",
            entity_id=item_id,
            details={"title": request.title, "alphabet": request.alphabet_name},
            ip_address=ip_address
        )

        return result

    def update(self, item_id: str, request: CurriculumUpdateRequest, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        self.get_by_id(item_id)

        updates = request.model_dump(exclude_unset=True)
        if not updates:
            return self.get_by_id(item_id)

        if "alphabet_name" in updates and updates["alphabet_name"]:
            updates["alphabet_name"] = updates["alphabet_name"].lower().strip()
        if "level_key" in updates and updates["level_key"]:
            updates["level_key"] = updates["level_key"].lower().strip()

        updated = curriculum_repo.update(item_id, updates)
        supa_updates = {k: v for k, v in updates.items() if k in {
            "alphabet_name", "level_key", "category", "title", "urdu_text",
            "roman_text", "english_translation", "audio_url", "image_url",
            "order_index", "is_active"
        }}
        if supa_updates:
            supa_updates["updated_at"] = datetime.now(timezone.utc).isoformat()
            _fire_and_forget(supabase.update("curriculum", "item_id", item_id, supa_updates))

        audit_service.log(
            admin=current_admin,
            action="curriculum:update",
            entity_type="curriculum",
            entity_id=item_id,
            details=updates,
            ip_address=ip_address
        )

        return updated

    def delete(self, item_id: str, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        item = self.get_by_id(item_id)
        curriculum_repo.delete(item_id)
        _fire_and_forget(supabase.delete("curriculum", "item_id", item_id))

        audit_service.log(
            admin=current_admin,
            action="curriculum:delete",
            entity_type="curriculum",
            entity_id=item_id,
            details={"title": item.get("title")},
            ip_address=ip_address
        )

        return {"message": f"Curriculum item '{item.get('title')}' deleted successfully."}

curriculum_service = CurriculumService()
