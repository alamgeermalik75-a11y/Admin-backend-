from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional, List
import uuid
import secrets
import hashlib
import asyncio
import logging
from app.repositories.admin_repository import admin_repo
from app.repositories.invitation_repository import invitation_repo
from app.core.exceptions import NotFoundException, ForbiddenException, BadRequestException, ConflictException, UpstreamDatabaseException, EmailDeliveryException
from app.services.audit_service import audit_service
from app.services.email_service import email_service
from app.schemas.admin import AdminUserUpdateRequest, AdminInvitationCreateRequest
from app.db.supabase_client import supabase, supabase_strict, SupabaseError
from app.core.config import settings

logger = logging.getLogger("speecheasy.admin_service")

def _is_valid_uuid(val: Any) -> bool:
    try:
        uuid.UUID(str(val))
        return True
    except Exception:
        return False

def _fire_and_forget(coro):
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except RuntimeError:
        asyncio.run(coro)

class AdminService:
    def list_admins(self) -> List[Dict[str, Any]]:
        return admin_repo.list_admins()

    def get_admin_by_id(self, admin_id: str) -> Dict[str, Any]:
        admin = admin_repo.get_by_id(admin_id)
        if not admin:
            raise NotFoundException("Administrator", admin_id)
        return admin

    def update_admin(
        self,
        admin_id: str,
        request: AdminUserUpdateRequest,
        current_admin: Dict[str, Any],
        ip_address: Optional[str] = None
    ) -> Dict[str, Any]:
        target_admin = self.get_admin_by_id(admin_id)

        updates = request.model_dump(exclude_unset=True)
        if not updates:
            return target_admin

        # Strict authorization rule: Only active SUPER_ADMIN can modify admin accounts
        if current_admin.get("role") != "super_admin":
            raise ForbiddenException("Only Super Administrators have permission to manage administrative accounts.")

        # Guard: Check last active Super Admin lockout prevention
        active_super_admins = [
            a for a in admin_repo.list_admins()
            if a.get("role") == "super_admin" and a.get("is_active", True)
        ]

        if target_admin.get("role") == "super_admin" and len(active_super_admins) <= 1:
            if updates.get("is_active") is False:
                raise BadRequestException("Cannot deactivate the last active Super Administrator account. Accidental lockout is prevented.")
            if updates.get("role") and updates.get("role") != "super_admin":
                raise BadRequestException("Cannot demote the last active Super Administrator. Accidental lockout is prevented.")

        # Prevent self-deactivation
        if updates.get("is_active") is False and admin_id == current_admin.get("id"):
            raise BadRequestException("You cannot deactivate your own administrative account.")

        # Access changes are saved to Supabase first (users.is_active is the column the startup sync reads),
        # so a removed admin cannot come back after a backend restart. On removal their refresh sessions are revoked.
        if "is_active" in updates and _is_valid_uuid(admin_id):
            try:
                supabase_strict.update("users", {"id": f"eq.{admin_id}"}, {
                    "is_active": bool(updates["is_active"]),
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                })
                if updates["is_active"] is False:
                    supabase_strict.update("refresh_sessions", {"user_id": f"eq.{admin_id}", "is_revoked": "eq.false"}, {"is_revoked": True})
            except SupabaseError as e:
                logger.error(f"Failed to save admin access change to Supabase: {e}")
                raise UpstreamDatabaseException("The access change could not be saved to the database. Nothing was changed; please try again.")

        updated = admin_repo.update_admin(admin_id, updates)

        action = "admin:deactivate" if updates.get("is_active") is False else "admin:reactivate" if updates.get("is_active") is True else "admin:update"
        audit_service.log(
            admin=current_admin,
            action=action,
            entity_type="admin",
            entity_id=admin_id,
            details=updates,
            ip_address=ip_address
        )

        return updated

    def create_invitation(
        self,
        request: AdminInvitationCreateRequest,
        current_admin: Dict[str, Any],
        ip_address: Optional[str] = None
    ) -> Dict[str, Any]:
        # Strict rule: Only authenticated SUPER_ADMIN can invite admins
        if current_admin.get("role") != "super_admin":
            raise ForbiddenException("Only Super Administrators can create and dispatch administrator invitations.")

        email_clean = request.email.lower().strip()

        # Check existing admin
        if admin_repo.get_by_email(email_clean):
            raise ConflictException(f"An administrator account with email '{email_clean}' already exists.")

        # Check existing pending & unexpired invitation
        existing_invite = invitation_repo.get_by_email(email_clean)
        now = datetime.now(timezone.utc)
        if existing_invite and existing_invite.get("status") == "pending" and existing_invite.get("expires_at", now) > now:
            raise ConflictException(f"An active invitation for '{email_clean}' already exists. You may resend it.")

        # Use standard PostgreSQL UUID
        invite_id = str(uuid.uuid4())
        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        expires_at = now + timedelta(hours=24) # 24-hour expiry

        # Inviting admin; stored in Supabase only if that admin has a public.admins row
        admin_uuid = current_admin.get("id") if _is_valid_uuid(current_admin.get("id")) else None

        # Enforce: Invitations can ONLY assign the 'admin' role (never 'super_admin')
        assigned_role = "admin"

        invite_data = {
            "id": invite_id,
            "email": email_clean,
            "full_name": request.full_name.strip(),
            "role": assigned_role,
            "token": raw_token, # Sent to invitee in response / email
            "token_hash": token_hash,
            "status": "pending",
            "invited_by": admin_uuid,
            "invited_by_admin_id": admin_uuid,
            "expires_at": expires_at,
            "used_at": None,
            "revoked_at": None,
            "created_at": now
        }
        result = invitation_repo.create_invitation(invite_data)

        # Dispatch invitation email
        invite_url = f"{settings.FRONTEND_URL.rstrip('/')}/admin/signup?token={raw_token}"
        sent = email_service.send_invitation_email(
            to_email=email_clean,
            full_name=request.full_name,
            invite_url=invite_url,
            role=assigned_role
        )
        if not sent:
            # Nobody received the link: cancel the invitation (the existing revoke) so it can simply be sent again.
            reason = email_service.last_error or "the email server did not accept the message."
            try:
                invitation_repo.update_invitation(invite_id, {"status": "revoked", "revoked_at": datetime.now(timezone.utc)})
                outcome = "The invitation was cancelled, so you can send it again once this is fixed."
            except Exception as ex:
                logger.error(f"Invitation {invite_id}: email failed and the invitation could not be cancelled: {ex}")
                outcome = "The invitation is still listed as pending: revoke it before sending it again."
            raise EmailDeliveryException(f"The invitation email to {email_clean} could not be sent: {reason} {outcome}")

        audit_service.log(
            admin=current_admin,
            action="admin:invitation_created",
            entity_type="invitation",
            entity_id=invite_id,
            details={"email": email_clean, "role": assigned_role, "expires_at": expires_at.isoformat()},
            ip_address=ip_address
        )

        return result

    def list_invitations(self) -> List[Dict[str, Any]]:
        return invitation_repo.list_invitations()

    def resend_invitation(self, invite_id: str, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        if current_admin.get("role") != "super_admin":
            raise ForbiddenException("Only Super Administrators can resend invitations.")

        invite = invitation_repo.get_by_id(invite_id)
        if not invite:
            raise NotFoundException("Invitation", invite_id)

        if invite.get("status") == "accepted":
            raise BadRequestException("Cannot resend an invitation that has already been accepted.")

        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=24)

        updates = {
            "token": raw_token,
            "token_hash": token_hash,
            "status": "pending",
            "expires_at": expires_at,
            "revoked_at": None
        }
        updated = invitation_repo.update_invitation(invite_id, updates)

        # (saved to Supabase by invitation_repo.update_invitation)

        invite_url = f"{settings.FRONTEND_URL.rstrip('/')}/admin/signup?token={raw_token}"
        sent = email_service.send_invitation_email(
            to_email=invite["email"],
            full_name=invite.get("full_name") or invite["email"].split("@")[0],
            invite_url=invite_url,
            role=invite["role"]
        )
        if not sent:
            reason = email_service.last_error or "the email server did not accept the message."
            raise EmailDeliveryException(
                f"The invitation email to {invite['email']} could not be sent: {reason} The invitation is still pending; try resending it once this is fixed.")

        audit_service.log(
            admin=current_admin,
            action="admin:invitation_resent",
            entity_type="invitation",
            entity_id=invite_id,
            details={"email": invite.get("email")},
            ip_address=ip_address
        )

        return updated

    def revoke_invitation(self, invite_id: str, current_admin: Dict[str, Any], ip_address: Optional[str] = None) -> Dict[str, Any]:
        if current_admin.get("role") != "super_admin":
            raise ForbiddenException("Only Super Administrators can revoke invitations.")

        invite = invitation_repo.get_by_id(invite_id)
        if not invite:
            raise NotFoundException("Invitation", invite_id)

        now = datetime.now(timezone.utc)
        updates = {
            "status": "revoked",
            "revoked_at": now
        }
        updated = invitation_repo.update_invitation(invite_id, updates)

        # (saved to Supabase by invitation_repo.update_invitation)

        audit_service.log(
            admin=current_admin,
            action="admin:invitation_revoked",
            entity_type="invitation",
            entity_id=invite_id,
            details={"email": invite.get("email"), "revoked_at": now.isoformat()},
            ip_address=ip_address
        )

        return updated

admin_service = AdminService()
