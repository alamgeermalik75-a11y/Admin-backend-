from typing import Optional, Dict, Any
from fastapi import Depends, Header
from fastapi.security import OAuth2PasswordBearer
from app.core.security import decode_access_token
from app.core.exceptions import UnauthorizedException, ForbiddenException
from app.core.permissions import UserRole, AdminPermission, has_permission
from app.repositories.admin_repository import admin_repo

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/admin/auth/login", auto_error=False)

def get_current_user_token_payload(
    authorization: Optional[str] = Header(None),
    token: Optional[str] = Depends(oauth2_scheme)
) -> Dict[str, Any]:
    """
    Extracts and validates JWT from Authorization header or OAuth2 bearer scheme.
    """
    raw_token = token
    if not raw_token and authorization:
        parts = authorization.split()
        if len(parts) == 2 and parts[0].lower() == "bearer":
            raw_token = parts[1]

    if not raw_token:
        raise UnauthorizedException("Authentication token is missing.")

    payload = decode_access_token(raw_token)
    if not payload:
        raise UnauthorizedException("Invalid or expired access token.")

    return payload

def get_current_admin(
    payload: Dict[str, Any] = Depends(get_current_user_token_payload)
) -> Dict[str, Any]:
    """
    Validates that the authenticated caller is an authorized administrator (admin or super_admin).
    Checks that the admin account exists in the repository and is actively enabled (is_active == True).
    Explicitly rejects Patient and Therapist tokens with 403 Forbidden.
    """
    role = payload.get("role")
    if not role:
        raise UnauthorizedException("Token missing role claim.")

    role_str = str(role).lower()

    # Reject patient or therapist tokens attempting admin API access
    if role_str in [UserRole.PATIENT.value, UserRole.THERAPIST.value]:
        raise ForbiddenException("Non-administrative accounts are not authorized to access the Admin Portal.")

    if role_str not in [UserRole.ADMIN.value, UserRole.SUPER_ADMIN.value]:
        raise ForbiddenException("Administrative privileges required.")

    admin_id = payload.get("sub")
    email = payload.get("email")

    # Real-time revocation & active check against database/repository
    active_admin = admin_repo.get_by_id(admin_id) if admin_id else None
    if not active_admin and email:
        active_admin = admin_repo.get_by_email(email)

    # 401 (not 403) so the Admin Panel's existing session handling signs a removed admin out right away.
    if not active_admin:
        raise UnauthorizedException("Admin account no longer exists or administrative access has been revoked.")

    if not active_admin.get("is_active", True):
        raise UnauthorizedException("Your administrative access has been removed. Please contact a Super Administrator.")

    return {
        "id": active_admin.get("id", admin_id),
        "email": active_admin.get("email", email),
        "role": active_admin.get("role", role_str),
        "full_name": active_admin.get("full_name", payload.get("full_name", "Admin User")),
        "is_active": True
    }

def require_super_admin(
    admin: Dict[str, Any] = Depends(get_current_admin)
) -> Dict[str, Any]:
    """
    Requires the caller to have the SUPER_ADMIN role.
    """
    if admin.get("role") != UserRole.SUPER_ADMIN.value:
        raise ForbiddenException("Super Administrator privilege is required for this operation.")
    return admin

def require_permission(permission: AdminPermission):
    """
    Dependency factory to check a specific granular admin permission.
    """
    def _checker(admin: Dict[str, Any] = Depends(get_current_admin)) -> Dict[str, Any]:
        role = admin.get("role", "")
        if not has_permission(role, permission):
            raise ForbiddenException(f"Missing required administrative permission: '{permission.value}'.")
        return admin
    return _checker
