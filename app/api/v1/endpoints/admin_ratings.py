from fastapi import APIRouter, Depends, Query, Request
from typing import Dict, Any, Optional
from app.schemas.rating import RatingResponse, RatingListResponse, RatingModerationRequest, RatingUpdateRequest
from app.services.rating_service import rating_service
from app.core.dependencies import get_current_admin

router = APIRouter(prefix="/ratings", tags=["Admin Ratings & Moderation"])

@router.get("", response_model=RatingListResponse, summary="List & Moderate Ratings")
def list_ratings(
    therapist_id: Optional[str] = Query(None),
    patient_uid: Optional[str] = Query(None),
    rating_value: Optional[int] = Query(None, ge=1, le=5),
    moderation_status: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    items, total, avg_rating = rating_service.list_ratings(
        therapist_id=therapist_id,
        patient_uid=patient_uid,
        rating_value=rating_value,
        moderation_status=moderation_status,
        page=page,
        limit=limit
    )
    return RatingListResponse(
        items=[RatingResponse(**r) for r in items],
        total=total,
        page=page,
        limit=limit,
        average_rating=avg_rating
    )

@router.get("/{id}", response_model=RatingResponse, summary="Get Rating Details")
def get_rating(id: str, current_admin: Dict[str, Any] = Depends(get_current_admin)):
    return RatingResponse(**rating_service.get_by_id(id))

@router.patch("/{id}/moderate", response_model=RatingResponse, summary="Moderate Review / Rating")
def moderate_rating(
    id: str,
    request_data: RatingModerationRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    updated = rating_service.moderate_rating(id, request_data, current_admin, ip_address=ip_address)
    return RatingResponse(**updated)

@router.patch("/{id}", response_model=RatingResponse, summary="Update Rating Value / Moderation")
def update_rating(
    id: str,
    request_data: RatingUpdateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    from app.schemas.rating import RatingUpdateRequest
    ip_address = request.client.host if request.client else None
    updated = rating_service.update_rating(id, request_data, current_admin, ip_address=ip_address)
    return RatingResponse(**updated)

@router.delete("/{id}", summary="Delete Inappropriate Rating")
def delete_rating(
    id: str,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    return rating_service.delete_rating(id, current_admin, ip_address=ip_address)
