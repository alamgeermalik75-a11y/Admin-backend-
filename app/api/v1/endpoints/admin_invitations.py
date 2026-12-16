from fastapi import APIRouter, Depends, Request, status
from typing import Dict, Any
from app.schemas.admin import (
    AdminInvitationResponse, AdminInvitationListResponse,
    AdminInvitationCreateRequest
)
from app.services.admin_service import admin_service
from app.core.dependencies import get_current_admin, require_super_admin

router = APIRouter(prefix="/invitations", tags=["Admin Invitations"])


def _response(invite: Dict[str, Any]) -> AdminInvitationResponse:
    """Invitations read back from Supabase have no full_name/token columns and may have no inviting admin row:
    fill those with empty strings so the response keeps its existing shape instead of failing."""
    return AdminInvitationResponse(**{
        **invite,
        "full_name": invite.get("full_name") or "",
        "token": invite.get("token") or "",
        "invited_by_admin_id": invite.get("invited_by_admin_id") or "",
    })


@router.get("", response_model=AdminInvitationListResponse, summary="List Administrator Invitations (Super Admin Only)")
def list_invitations(current_admin: Dict[str, Any] = Depends(require_super_admin)):
    """
    Super Admin only: lists all invitation tokens with their status and expiry.
    """
    items = admin_service.list_invitations()
    return AdminInvitationListResponse(items=[_response(i) for i in items], total=len(items))

@router.post("", response_model=AdminInvitationResponse, status_code=status.HTTP_201_CREATED, summary="Invite New Administrator (Super Admin Only)")
def create_invitation(
    request_data: AdminInvitationCreateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(require_super_admin)
):
    """
    Super Admin only: generates a secure, single-use invitation token and dispatches an invitation link.
    """
    ip_address = request.client.host if request.client else None
    created = admin_service.create_invitation(request_data, current_admin, ip_address=ip_address)
    return _response(created)

@router.post("/{id}/resend", response_model=AdminInvitationResponse, summary="Resend Administrator Invitation (Super Admin Only)")
def resend_invitation(
    id: str,
    request: Request,
    current_admin: Dict[str, Any] = Depends(require_super_admin)
):
    """
    Super Admin only: regenerates and resends an invitation token.
    """
    ip_address = request.client.host if request.client else None
    updated = admin_service.resend_invitation(id, current_admin, ip_address=ip_address)
    return _response(updated)

@router.post("/{id}/revoke", response_model=AdminInvitationResponse, summary="Revoke Administrator Invitation (Super Admin Only)")
def revoke_invitation(
    id: str,
    request: Request,
    current_admin: Dict[str, Any] = Depends(require_super_admin)
):
    """
    Super Admin only: marks an invitation as revoked.
    """
    ip_address = request.client.host if request.client else None
    updated = admin_service.revoke_invitation(id, current_admin, ip_address=ip_address)
    return _response(updated)
