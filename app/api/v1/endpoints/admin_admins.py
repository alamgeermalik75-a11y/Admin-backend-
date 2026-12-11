from fastapi import APIRouter, Depends, Request
from typing import Dict, Any
from app.schemas.admin import AdminUserResponse, AdminListResponse, AdminUserUpdateRequest
from app.services.admin_service import admin_service
from app.core.dependencies import get_current_admin, require_super_admin

router = APIRouter(prefix="/admins", tags=["Admin User Management"])

@router.get("", response_model=AdminListResponse, summary="List Administrators")
def list_admins(current_admin: Dict[str, Any] = Depends(get_current_admin)):
    items = admin_service.list_admins()
    return AdminListResponse(items=[AdminUserResponse(**a) for a in items], total=len(items))

@router.get("/{id}", response_model=AdminUserResponse, summary="Get Administrator Details")
def get_admin(id: str, current_admin: Dict[str, Any] = Depends(get_current_admin)):
    return AdminUserResponse(**admin_service.get_admin_by_id(id))

@router.patch("/{id}", response_model=AdminUserResponse, summary="Update Administrator Account (Super Admin Only)")
def update_admin(
    id: str,
    request_data: AdminUserUpdateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(require_super_admin)
):
    ip_address = request.client.host if request.client else None
    updated = admin_service.update_admin(id, request_data, current_admin, ip_address=ip_address)
    return AdminUserResponse(**updated)

@router.post("/{id}/deactivate", response_model=AdminUserResponse, summary="Deactivate Administrator (Super Admin Only)")
def deactivate_admin(
    id: str,
    request: Request,
    current_admin: Dict[str, Any] = Depends(require_super_admin)
):
    ip_address = request.client.host if request.client else None
    updated = admin_service.update_admin(id, AdminUserUpdateRequest(is_active=False), current_admin, ip_address=ip_address)
    return AdminUserResponse(**updated)

@router.post("/{id}/reactivate", response_model=AdminUserResponse, summary="Reactivate Administrator (Super Admin Only)")
def reactivate_admin(
    id: str,
    request: Request,
    current_admin: Dict[str, Any] = Depends(require_super_admin)
):
    ip_address = request.client.host if request.client else None
    updated = admin_service.update_admin(id, AdminUserUpdateRequest(is_active=True), current_admin, ip_address=ip_address)
    return AdminUserResponse(**updated)
