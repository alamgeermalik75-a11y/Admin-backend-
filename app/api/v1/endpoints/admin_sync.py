from datetime import datetime
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from app.core.config import settings
from app.core.dependencies import get_current_admin
from app.db.database import db

router = APIRouter(prefix="/sync", tags=["Admin Live Sync"])


class SyncStatusResponse(BaseModel):
    version: int
    last_synced_at: Optional[datetime] = None
    interval_seconds: int


@router.get("/status", response_model=SyncStatusResponse, summary="Live Data Version (poll to detect changes)")
def get_sync_status(current_admin: Dict[str, Any] = Depends(get_current_admin)):
    """
    Returns a version number that changes whenever user/therapist data changes, either through
    an admin action or through the User/Therapist apps (detected by the live-sync loop).
    The admin panel polls this cheap endpoint and reloads its data only when the version changes.
    """
    return SyncStatusResponse(
        version=db.data_version,
        last_synced_at=db.last_live_sync_at,
        interval_seconds=settings.LIVE_SYNC_INTERVAL_SECONDS,
    )
