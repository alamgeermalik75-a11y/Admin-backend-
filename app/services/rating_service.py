import asyncio
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List, Tuple
from app.repositories.rating_repository import rating_repo
from app.core.exceptions import NotFoundException
from app.services.audit_service import audit_service
from app.schemas.rating import RatingModerationRequest, RatingUpdateRequest
from app.db.supabase_client import supabase
from app.db.database import db

logger = logging.getLogger("speecheasy.ratings")

def _fire_and_forget(coro):
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except RuntimeError:
        try:
            asyncio.run(coro)
        except Exception as e:
            logger.warning(f"Error executing rating task: {e}")

class RatingService:
    def list_ratings(
        self,
        therapist_id: Optional[str] = None,
        patient_uid: Optional[str] = None,
        rating_value: Optional[int] = None,
        moderation_status: Optional[str] = None,
        page: int = 1,
        limit: int = 20
    ) -> Tuple[List[Dict[str, Any]], int, float]:
        return rating_repo.list_ratings(
            therapist_id=therapist_id,
            patient_uid=patient_uid,
            rating_value=rating_value,
            moderation_status=moderation_status,
            page=page,
            limit=limit
        )

    def get_by_id(self, rating_id: str) -> Dict[str, Any]:
        rating = rating_repo.get_by_id(rating_id)
        if not rating:
            raise NotFoundException("Rating", rating_id)
        return rating

    def moderate_rating(
        self,
        rating_id: str,
        request: RatingModerationRequest,
        current_admin: Dict[str, Any],
        ip_address: Optional[str] = None
    ) -> Dict[str, Any]:
        from app.core.exceptions import BadRequestException
        raise BadRequestException("Rating moderation is not supported because public.ratings has no moderation_status or moderation_notes columns.")

    def update_rating(
        self,
        rating_id: str,
        request: RatingUpdateRequest,
        current_admin: Dict[str, Any],
        ip_address: Optional[str] = None
    ) -> Dict[str, Any]:
        from app.core.exceptions import BadRequestException
        raise BadRequestException("Rating score overrides and moderation are not supported in the current database schema (ratings is read-only for admins).")

    def delete_rating(self, rating_id: str, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        rating = self.get_by_id(rating_id)
        rating_repo.delete(rating_id)

        # Sync delete to Supabase ratings table
        async def _sync_delete():
            try:
                await supabase.delete("ratings", "id", rating_id)
            except Exception as e:
                logger.warning(f"Failed to delete rating from Supabase: {e}")

        _fire_and_forget(_sync_delete())

        audit_service.log(
            admin=current_admin,
            action="rating:delete",
            entity_type="rating",
            entity_id=rating_id,
            description=f"Rating #{rating_id} permanently deleted by {current_admin.get('email')}",
            details={"therapist_id": rating.get("therapist_id"), "doctor_id": rating.get("doctor_id"), "patient_uid": rating.get("patient_uid"), "rating": rating.get("rating_value")},
            ip_address=ip_address
        )

        return {"message": "Rating deleted successfully."}

rating_service = RatingService()
