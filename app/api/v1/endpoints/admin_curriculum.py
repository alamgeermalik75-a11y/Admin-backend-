from fastapi import APIRouter, Depends, Query, Request, status
from typing import Dict, Any, Optional
import math
from app.schemas.curriculum import (
    CurriculumItemResponse, CurriculumListResponse,
    CurriculumCreateRequest, CurriculumUpdateRequest
)
from app.services.curriculum_service import curriculum_service
from app.core.dependencies import get_current_admin

router = APIRouter(prefix="/curriculum", tags=["Admin Curriculum"])

@router.get("", response_model=CurriculumListResponse, summary="List & Filter Curriculum Content")
def list_curriculum(
    alphabet_name: Optional[str] = Query(None, description="Filter by alphabet name (e.g. alif, bay)"),
    level_key: Optional[str] = Query(None, description="Filter by difficulty level"),
    category: Optional[str] = Query(None, description="Filter by category (Words, Sentences, etc.)"),
    is_active: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    items, total = curriculum_service.list_curriculum(
        alphabet_name=alphabet_name,
        level_key=level_key,
        category=category,
        is_active=is_active,
        page=page,
        limit=limit
    )
    total_pages = math.ceil(total / limit) if total > 0 else 1
    return CurriculumListResponse(
        items=[CurriculumItemResponse(**c) for c in items],
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages
    )

@router.get("/{alphabet_name}", response_model=CurriculumListResponse, summary="Get Curriculum for Specific Alphabet")
def get_curriculum_by_alphabet(
    alphabet_name: str,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    items, total = curriculum_service.list_curriculum(alphabet_name=alphabet_name, page=page, limit=limit)
    total_pages = math.ceil(total / limit) if total > 0 else 1
    return CurriculumListResponse(
        items=[CurriculumItemResponse(**c) for c in items],
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages
    )

@router.get("/{alphabet_name}/{level_key}", response_model=CurriculumListResponse, summary="Get Curriculum by Alphabet and Level")
def get_curriculum_by_alphabet_and_level(
    alphabet_name: str,
    level_key: str,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    items, total = curriculum_service.list_curriculum(
        alphabet_name=alphabet_name,
        level_key=level_key,
        page=page,
        limit=limit
    )
    total_pages = math.ceil(total / limit) if total > 0 else 1
    return CurriculumListResponse(
        items=[CurriculumItemResponse(**c) for c in items],
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages
    )

@router.post("", response_model=CurriculumItemResponse, status_code=status.HTTP_201_CREATED, summary="Create Curriculum Content")
def create_curriculum(
    request_data: CurriculumCreateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    created = curriculum_service.create(request_data, current_admin, ip_address=ip_address)
    return CurriculumItemResponse(**created)

@router.patch("/{item_id}", response_model=CurriculumItemResponse, summary="Update Curriculum Content")
def update_curriculum(
    item_id: str,
    request_data: CurriculumUpdateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    updated = curriculum_service.update(item_id, request_data, current_admin, ip_address=ip_address)
    return CurriculumItemResponse(**updated)

@router.delete("/{item_id}", summary="Delete Curriculum Item")
def delete_curriculum(
    item_id: str,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    return curriculum_service.delete(item_id, current_admin, ip_address=ip_address)
