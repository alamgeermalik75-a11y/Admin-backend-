from fastapi import APIRouter, Depends, Query, Request, status
from typing import Dict, Any
import math
from app.schemas.notification import (
    NotificationResponse, NotificationListResponse,
    NotificationCreateRequest, NotificationUpdateRequest, NotificationSendRequest
)
from app.services.notification_service import notification_service
from app.core.dependencies import get_current_admin

router = APIRouter(prefix="/notifications", tags=["Admin Notifications"])

@router.get("", response_model=NotificationListResponse, summary="List Notifications")
def list_notifications(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    items, total = notification_service.list_notifications(page=page, limit=limit)
    return NotificationListResponse(
        items=[NotificationResponse(**n) for n in items],
        total=total,
        page=page,
        limit=limit
    )

@router.get("/{id}", response_model=NotificationResponse, summary="Get Notification Details")
def get_notification(id: str, current_admin: Dict[str, Any] = Depends(get_current_admin)):
    return NotificationResponse(**notification_service.get_by_id(id))

@router.post("", response_model=NotificationResponse, status_code=status.HTTP_201_CREATED, summary="Create Notification")
def create_notification(
    request_data: NotificationCreateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    created = notification_service.create(request_data, current_admin, ip_address=ip_address)
    return NotificationResponse(**created)

@router.post("/send", summary="Broadcast or Dispatch Notification to Patients")
def send_notification(
    request_data: NotificationSendRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    return notification_service.send(request_data, current_admin, ip_address=ip_address)

@router.patch("/{id}", response_model=NotificationResponse, summary="Update Notification")
def update_notification(
    id: str,
    request_data: NotificationUpdateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    updated = notification_service.update(id, request_data, current_admin, ip_address=ip_address)
    return NotificationResponse(**updated)

@router.delete("/{id}", summary="Delete Notification")
def delete_notification(
    id: str,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    return notification_service.delete(id, current_admin, ip_address=ip_address)
