from fastapi import APIRouter, Depends, Query, Request, status
from typing import Dict, Any, Optional
from app.schemas.daily_tip import (
    DailyTipResponse, DailyTipListResponse,
    DailyTipCreateRequest, DailyTipUpdateRequest
)
from app.services.daily_tip_service import daily_tip_service
from app.core.dependencies import get_current_admin

router = APIRouter(prefix="/daily-tips", tags=["Admin Daily Tips"])

@router.get("", response_model=DailyTipListResponse, summary="List Daily Tips")
def list_daily_tips(
    is_active: Optional[bool] = Query(None),
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    items = daily_tip_service.list_tips(is_active=is_active)
    return DailyTipListResponse(items=[DailyTipResponse(**t) for t in items], total=len(items))

@router.get("/{id}", response_model=DailyTipResponse, summary="Get Daily Tip Details")
def get_daily_tip(id: str, current_admin: Dict[str, Any] = Depends(get_current_admin)):
    return DailyTipResponse(**daily_tip_service.get_by_id(id))

@router.post("", response_model=DailyTipResponse, status_code=status.HTTP_201_CREATED, summary="Create Daily Tip")
def create_daily_tip(
    request_data: DailyTipCreateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    created = daily_tip_service.create(request_data, current_admin, ip_address=ip_address)
    return DailyTipResponse(**created)

@router.patch("/{id}", response_model=DailyTipResponse, summary="Update Daily Tip")
def update_daily_tip(
    id: str,
    request_data: DailyTipUpdateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    updated = daily_tip_service.update(id, request_data, current_admin, ip_address=ip_address)
    return DailyTipResponse(**updated)

@router.post("/{id}/toggle", response_model=DailyTipResponse, summary="Toggle Daily Tip Active Status")
def toggle_daily_tip_status(
    id: str,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    updated = daily_tip_service.toggle_status(id, current_admin, ip_address=ip_address)
    return DailyTipResponse(**updated)

@router.delete("/{id}", summary="Delete Daily Tip")
def delete_daily_tip(
    id: str,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    return daily_tip_service.delete(id, current_admin, ip_address=ip_address)

