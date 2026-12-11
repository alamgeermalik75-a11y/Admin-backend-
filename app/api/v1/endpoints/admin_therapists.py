from fastapi import APIRouter, Depends, Query, Request, status
from typing import Dict, Any, Optional
import math
from app.schemas.therapist import (
    TherapistResponse, TherapistListResponse, TherapistCreateRequest,
    TherapistUpdateRequest, TherapistActionRequest, TherapistApproveResponse
)
from app.services.therapist_service import therapist_service
from app.core.dependencies import get_current_admin

router = APIRouter(prefix="/therapists", tags=["Admin Therapists"])

@router.get("", response_model=TherapistListResponse, summary="List & Search Therapists")
def list_therapists(
    search: Optional[str] = Query(None, description="Search by name, email, doctor code, or specialization"),
    status: Optional[str] = Query(None, description="Filter by status (pending, approved, rejected, deactivated)"),
    is_active: Optional[bool] = Query(None, description="Filter active status"),
    sort_by: str = Query("created_at", description="Sort column"),
    sort_desc: bool = Query(True, description="Sort descending"),
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(10, ge=1, le=100, description="Items per page"),
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    items, total = therapist_service.list_therapists(
        search=search,
        status=status,
        is_active=is_active,
        sort_by=sort_by,
        sort_desc=sort_desc,
        page=page,
        limit=limit
    )
    total_pages = math.ceil(total / limit) if total > 0 else 1
    return TherapistListResponse(
        items=[TherapistResponse(**t) for t in items],
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages
    )

@router.get("/{id}", response_model=TherapistResponse, summary="Get Therapist Details")
def get_therapist(id: str, current_admin: Dict[str, Any] = Depends(get_current_admin)):
    return TherapistResponse(**therapist_service.get_therapist_detail(id))

@router.post("", response_model=TherapistResponse, status_code=status.HTTP_201_CREATED, summary="Create Therapist")
def create_therapist(
    request_data: TherapistCreateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    created = therapist_service.create_therapist(request_data, current_admin, ip_address=ip_address)
    return TherapistResponse(**created)

@router.patch("/{id}", response_model=TherapistResponse, summary="Update Therapist Information")
def update_therapist(
    id: str,
    request_data: TherapistUpdateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    updated = therapist_service.update_therapist(id, request_data, current_admin, ip_address=ip_address)
    return TherapistResponse(**updated)

@router.post("/{id}/approve", response_model=TherapistApproveResponse, summary="Approve Therapist & Generate Doctor Code")
def approve_therapist(
    id: str,
    request: Request,
    action_data: Optional[TherapistActionRequest] = None,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    reason = action_data.reason if action_data else None
    return therapist_service.approve_therapist(id, current_admin, reason=reason, ip_address=ip_address)

@router.post("/{id}/reject", response_model=TherapistResponse, summary="Reject Therapist Application")
def reject_therapist(
    id: str,
    request: Request,
    action_data: Optional[TherapistActionRequest] = None,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    reason = action_data.reason if action_data else None
    return TherapistResponse(**therapist_service.reject_therapist(id, current_admin, reason=reason, ip_address=ip_address))

@router.post("/{id}/deactivate", response_model=TherapistResponse, summary="Deactivate Therapist")
def deactivate_therapist(
    id: str,
    request: Request,
    action_data: Optional[TherapistActionRequest] = None,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    reason = action_data.reason if action_data else None
    return TherapistResponse(**therapist_service.deactivate_therapist(id, current_admin, reason=reason, ip_address=ip_address))

@router.delete("/{id}", summary="Remove Therapist (deletes profile and sessions, unlinks patients)")
def delete_therapist(
    id: str,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    return therapist_service.delete_therapist(id, current_admin, ip_address=ip_address)
