from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional
import uuid
import secrets
import hashlib
import hmac
import logging
from app.repositories.admin_repository import admin_repo
from app.repositories.invitation_repository import invitation_repo
from app.repositories.otp_repository import otp_repo
from app.core.security import verify_password, get_password_hash, create_access_token, generate_secure_token
from app.core.exceptions import UnauthorizedException, BadRequestException, NotFoundException, ConflictException, ForbiddenException, UpstreamDatabaseException, EmailDeliveryException
from app.core.config import settings
from app.db.supabase_client import supabase_strict, SupabaseError
from app.services.audit_service import audit_service
from app.services.email_service import email_service
from app.schemas.admin_auth import AdminLoginRequest, AdminAuthResponse, AdminProfileResponse
from app.db.database import db

logger = logging.getLogger("speecheasy.auth")

# How long the reset link stays valid after the emailed code was verified
RESET_TOKEN_MINUTES = 15


def _is_uuid(value: Any) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except Exception:
        return False


def _with_dev_otp(payload: Dict[str, Any], otp_code: str) -> Dict[str, Any]:
    """The code is only ever returned to the caller during local development; in production it goes by email only."""
    if not settings.is_production:
        payload["debug_otp"] = otp_code
    return payload


class AdminAuthService:
    def login(self, request: AdminLoginRequest, ip_address: Optional[str] = None) -> AdminAuthResponse:
        email_clean = request.identifier.lower().strip()
        admin = admin_repo.get_by_email(email_clean)
        if not admin:
            # Generic error to prevent user enumeration
            raise UnauthorizedException("Invalid email or password.")

        if not admin.get("is_active", True):
            raise ForbiddenException("Administrator account is inactive or has been deactivated. Please contact your Super Administrator.")

        if not verify_password(request.password, admin.get("hashed_password", "")):
            raise UnauthorizedException("Invalid email or password.")

        now = datetime.now(timezone.utc)
        # Update last login
        admin_repo.update_admin(admin["id"], {"last_login": now})

        expires_delta = timedelta(days=7) if request.remember_me else timedelta(hours=12)
        token_data = {
            "sub": admin["id"],
            "email": admin["email"],
            "role": admin["role"],
            "full_name": admin["full_name"]
        }
        access_token = create_access_token(token_data, expires_delta=expires_delta)

        # Audit log for login
        audit_service.log(
            admin=admin,
            action="admin:login",
            entity_type="admin",
            entity_id=admin["id"],
            details={"remember_me": request.remember_me},
            ip_address=ip_address
        )

        return AdminAuthResponse(
            access_token=access_token,
            token_type="bearer",
            admin=AdminProfileResponse(
                id=admin["id"],
                email=admin["email"],
                full_name=admin["full_name"],
                role=admin["role"],
                is_active=admin["is_active"],
                created_at=admin.get("created_at")
            )
        )

    def google_login(self, id_token: str, ip_address: Optional[str] = None) -> AdminAuthResponse:
        """
        Google Login ONLY (no signup). Verifies the Google ID token on the backend and
        authenticates ONLY if the email belongs to an existing, active Admin or Super Admin.
        """
        import httpx
        from app.core.config import settings

        if not id_token or not id_token.strip():
            raise BadRequestException("Google ID token is required.")

        try:
            resp = httpx.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"id_token": id_token.strip()},
                timeout=10.0,
            )
        except Exception as e:
            raise UnauthorizedException(f"Unable to verify Google identity: {e}")

        if resp.status_code != 200:
            raise UnauthorizedException("Invalid or expired Google ID token.")

        payload = resp.json()
        iss = payload.get("iss", "")
        if iss not in ("accounts.google.com", "https://accounts.google.com"):
            raise UnauthorizedException("Invalid Google token issuer.")

        if settings.GOOGLE_CLIENT_ID and payload.get("aud") != settings.GOOGLE_CLIENT_ID:
            raise UnauthorizedException("Google token audience mismatch.")

        if str(payload.get("email_verified", "")).lower() != "true":
            raise UnauthorizedException("Google email address is not verified.")

        email_clean = (payload.get("email") or "").lower().strip()
        if not email_clean:
            raise UnauthorizedException("Google token does not contain an email address.")

        admin = admin_repo.get_by_email(email_clean)
        if not admin:
            audit_service.log(
                admin={"email": email_clean, "role": "unregistered"},
                action="admin:google_login_rejected",
                entity_type="admin",
                entity_id=email_clean,
                details={"reason": "Unregistered Google account"},
                ip_address=ip_address,
            )
            raise ForbiddenException(
                "Your Google account is not registered as an authorized administrator. Please contact the Super Admin for an invitation."
            )

        if not admin.get("is_active", True):
            raise ForbiddenException(
                "Administrator account is inactive or has been deactivated. Please contact your Super Administrator."
            )

        now = datetime.now(timezone.utc)
        admin_repo.update_admin(admin["id"], {"last_login": now})

        expires_delta = timedelta(hours=12)
        token_data = {
            "sub": admin["id"],
            "email": admin["email"],
            "role": admin["role"],
            "full_name": admin["full_name"],
        }
        access_token = create_access_token(token_data, expires_delta=expires_delta)

        audit_service.log(
            admin=admin,
            action="admin:google_login",
            entity_type="admin",
            entity_id=admin["id"],
            details={"provider": "google"},
            ip_address=ip_address,
        )

        return AdminAuthResponse(
            access_token=access_token,
            token_type="bearer",
            admin=AdminProfileResponse(
                id=admin["id"],
                email=admin["email"],
                full_name=admin["full_name"],
                role=admin["role"],
                is_active=admin["is_active"],
                created_at=admin.get("created_at"),
            ),
        )

    def validate_invitation(self, token: str) -> Dict[str, Any]:
        invite = invitation_repo.get_by_raw_token(token)
        if not invite:
            raise BadRequestException("Invalid invitation token. Please ensure the link is correct or request a new invitation.")

        now = datetime.now(timezone.utc)
        if invite.get("status") == "revoked" or invite.get("revoked_at") is not None:
            raise BadRequestException("This invitation has been revoked by a Super Administrator.")

        if invite.get("status") == "accepted" or invite.get("used_at") is not None:
            raise BadRequestException("This invitation has already been used to create an account.")

        if invite.get("expires_at") and invite.get("expires_at") < now:
            try:
                invitation_repo.update_invitation(invite["id"], {"status": "expired"})
            except Exception as e:
                logger.warning(f"Could not mark invitation expired: {e}")
            raise BadRequestException("This invitation has expired (24-hour limit). Please request a new invitation.")

        return {
            "valid": True,
            "email": invite["email"],
            "full_name": invite.get("full_name") or "",
            "role": invite["role"],
            "expires_at": invite["expires_at"]
        }

    def signup_request_otp(
        self,
        token: str,
        email: str,
        full_name: str,
        password: str,
        ip_address: Optional[str] = None
    ) -> Dict[str, Any]:
        # 1. Validate invitation
        inv_check = self.validate_invitation(token)
        invite = invitation_repo.get_by_raw_token(token)

        # 2. Email lock: strictly verify input email matches invited email
        clean_email = email.lower().strip()
        if clean_email != invite["email"].lower():
            raise BadRequestException("The email address provided does not match the invitation. Invitations are non-transferable.")

        # 3. Check if account already exists
        if admin_repo.get_by_email(clean_email):
            raise ConflictException(f"An administrator account with email '{clean_email}' already exists.")

        # 4. Check OTP rate limiting / cooldown (60 seconds)
        existing_otp = otp_repo.get_by_email(clean_email)
        now = datetime.now(timezone.utc)
        if existing_otp:
            last_sent = existing_otp.get("last_sent_at", datetime.min)
            if (now - last_sent).total_seconds() < 60:
                cooldown_remaining = int(60 - (now - last_sent).total_seconds())
                raise BadRequestException(f"Please wait {cooldown_remaining} seconds before requesting a new verification code.")

        # 5. Generate secure 6-digit OTP code
        otp_code = f"{secrets.randbelow(900000) + 100000:06d}"
        pwd_hash = get_password_hash(password)

        # 6. Store hashed OTP and pending signup record
        otp_repo.create_or_update_otp(
            email=clean_email,
            invitation_id=invite["id"],
            otp_code=otp_code,
            pending_full_name=full_name.strip(),
            pending_password_hash=pwd_hash,
            role=invite["role"],
            expiry_minutes=10
        )

        # 7. Dispatch OTP via Email Service. Only report success when the email server accepted the message.
        sent = email_service.send_signup_otp_email(
            to_email=clean_email,
            full_name=full_name,
            otp_code=otp_code
        )
        if not sent:
            reason = email_service.last_error or "the email server did not accept the message."
            otp_repo.invalidate_for_email(clean_email)  # nothing was sent, so the next request is not held by the cooldown
            raise EmailDeliveryException(
                f"The verification code could not be sent to {clean_email}: {reason} Please try again in a moment.")

        audit_service.log(
            admin={"email": clean_email, "role": invite["role"]},
            action="admin:signup_otp_dispatched",
            entity_type="invitation",
            entity_id=invite["id"],
            details={"email": clean_email, "role": invite["role"]},
            ip_address=ip_address
        )

        return _with_dev_otp({
            "success": True,
            "message": f"A 6-digit security verification code has been dispatched to {clean_email}.",
            "email": clean_email,
            "role": invite["role"],
        }, otp_code)

    def signup_verify_otp(
        self,
        token: str,
        email: str,
        otp: str,
        ip_address: Optional[str] = None
    ) -> Dict[str, Any]:
        # 1. Validate invitation
        inv_check = self.validate_invitation(token)
        invite = invitation_repo.get_by_raw_token(token)

        clean_email = email.lower().strip()
        if clean_email != invite["email"].lower():
            raise BadRequestException("The email address provided does not match the invitation.")

        # 2. Verify OTP cryptographically
        is_valid, err_msg, otp_record = otp_repo.verify_otp(clean_email, otp)
        if not is_valid:
            audit_service.log(
                admin={"email": clean_email, "role": invite["role"]},
                action="admin:signup_otp_failed",
                entity_type="invitation",
                entity_id=invite["id"],
                details={"reason": err_msg},
                ip_address=ip_address
            )
            raise BadRequestException(err_msg)

        # 3. Create Admin Account in Repository (Standard UUID, always 'admin' role)
        now = datetime.now(timezone.utc)
        new_admin_id = str(uuid.uuid4())
        assigned_role = "admin"
        admin_data = {
            "id": new_admin_id,
            "email": clean_email,
            "hashed_password": otp_record["pending_password_hash"],
            "full_name": otp_record["pending_full_name"],
            "role": assigned_role,
            "is_active": True,
            "created_at": now,
            "updated_at": now,
            "last_login": None
        }
        # Saved to Supabase first (users row + admins row), so the account survives restarts.
        try:
            supabase_strict.insert("users", {
                "id": new_admin_id,
                "email": clean_email,
                "password_hash": otp_record["pending_password_hash"],
                "role": "admin",
                "auth_provider": "password",
                "is_verified": True,
                "is_active": True,
                "created_at": now.isoformat(),
                "updated_at": now.isoformat()
            })
        except SupabaseError as e:
            logger.error(f"Admin signup could not be saved (users): {e}")
            raise UpstreamDatabaseException("Your account could not be created right now. Please try again in a moment.")
        try:
            supabase_strict.insert("admins", {"id": new_admin_id, "created_at": now.isoformat()})
        except SupabaseError as e:
            logger.error(f"Admin signup could not be saved (admins): {e}")
            try:
                supabase_strict.delete("users", {"id": f"eq.{new_admin_id}"})
            except SupabaseError:
                logger.error(f"Cleanup of users row {new_admin_id} failed; remove it manually.")
            raise UpstreamDatabaseException("Your account could not be created right now. Please try again in a moment.")

        admin_repo.create_admin(admin_data)

        # 4. Invalidate invitation (mark as used / accepted). The account already exists, so a failure here is logged only.
        try:
            invitation_repo.update_invitation(invite["id"], {
                "status": "accepted",
                "used_at": now,
                "accepted_at": now,
            })
        except Exception as e:
            logger.warning(f"Invitation {invite['id']} could not be marked accepted: {e}")

        # 5. Invalidate OTP
        otp_repo.invalidate_for_email(clean_email)

        # 6. Audit logging
        audit_service.log(
            admin=admin_data,
            action="admin:signup_completed",
            entity_type="admin",
            entity_id=new_admin_id,
            details={"email": clean_email, "role": invite["role"], "invited_by": invite.get("invited_by_admin_id")},
            ip_address=ip_address
        )

        return {
            "success": True,
            "message": "Account created and activated successfully! Please log in with your new credentials.",
            "email": clean_email,
            "role": invite["role"]
        }

    def signup_resend_otp(
        self,
        token: str,
        email: str,
        ip_address: Optional[str] = None
    ) -> Dict[str, Any]:
        # 1. Validate invitation
        inv_check = self.validate_invitation(token)
        invite = invitation_repo.get_by_raw_token(token)

        clean_email = email.lower().strip()
        if clean_email != invite["email"].lower():
            raise BadRequestException("The email address provided does not match the invitation.")

        # 2. Check existing pending record
        existing_otp = otp_repo.get_by_email(clean_email)
        if not existing_otp:
            raise BadRequestException("No active signup in progress. Please enter your account details first.")

        # 3. Cooldown check
        now = datetime.now(timezone.utc)
        last_sent = existing_otp.get("last_sent_at", datetime.min)
        if (now - last_sent).total_seconds() < 60:
            cooldown_remaining = int(60 - (now - last_sent).total_seconds())
            raise BadRequestException(f"Please wait {cooldown_remaining} seconds before requesting a new code.")

        # 4. Generate new OTP
        otp_code = f"{secrets.randbelow(900000) + 100000:06d}"
        otp_repo.create_or_update_otp(
            email=clean_email,
            invitation_id=invite["id"],
            otp_code=otp_code,
            pending_full_name=existing_otp["pending_full_name"],
            pending_password_hash=existing_otp["pending_password_hash"],
            role=invite["role"],
            expiry_minutes=10
        )

        sent = email_service.send_signup_otp_email(
            to_email=clean_email,
            full_name=existing_otp["pending_full_name"],
            otp_code=otp_code
        )
        if not sent:
            reason = email_service.last_error or "the email server did not accept the message."
            otp_repo.restore(existing_otp)  # the previous code (if it arrived) keeps working
            raise EmailDeliveryException(
                f"A new verification code could not be sent to {clean_email}: {reason} Please try again in a moment.")

        audit_service.log(
            admin={"email": clean_email, "role": invite["role"]},
            action="admin:signup_otp_resent",
            entity_type="invitation",
            entity_id=invite["id"],
            details={"email": clean_email},
            ip_address=ip_address
        )

        return {
            "success": True,
            "message": f"A new verification code has been dispatched to {clean_email}.",
            "email": clean_email
        }

    def forgot_password(self, email: str, ip_address: Optional[str] = None) -> Dict[str, Any]:
        clean_email = email.lower().strip()
        admin = admin_repo.get_by_email(clean_email)
        
        # Check if therapist also matches
        therapist_record = None
        for t in db.therapists.values():
            if (t.get("email") or "").lower().strip() == clean_email:
                therapist_record = t
                break

        full_name = "Administrator"
        role = "admin"
        if admin:
            full_name = admin.get("full_name") or "Administrator"
            role = admin.get("role") or "admin"
        elif therapist_record:
            full_name = therapist_record.get("full_name") or "Doctor"
            role = "therapist"

        # Generate 6-digit OTP
        otp_code = f"{secrets.randbelow(900000) + 100000:06d}"
        
        otp_repo.create_or_update_otp(
            email=clean_email,
            invitation_id="forgot_password",
            otp_code=otp_code,
            pending_full_name=full_name,
            pending_password_hash="",
            role=role,
            expiry_minutes=10
        )

        # Sync to Supabase email_tokens if therapist
        if therapist_record:
            async def _persist_email_token():
                try:
                    from app.db.supabase_client import supabase
                    payload = {
                        "token": otp_code,
                        "doctor_id": str(therapist_record.get("id")),
                        "purpose": "reset_password",
                        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=60)).isoformat(),
                        "used": False
                    }
                    await supabase.insert("email_tokens", payload)
                except Exception as e:
                    import logging
                    logging.getLogger("speecheasy.auth").warning(f"Failed to persist email token to Supabase: {e}")
            
            try:
                import asyncio
                loop = asyncio.get_running_loop()
                loop.create_task(_persist_email_token())
            except RuntimeError:
                import asyncio
                asyncio.run(_persist_email_token())

        # Dispatch OTP via email service
        email_service.send_password_reset_otp_email(
            to_email=clean_email,
            full_name=full_name,
            otp_code=otp_code
        )

        audit_service.log(
            admin={"email": clean_email, "role": role},
            action="admin:forgot_password_requested",
            entity_type="admin",
            entity_id=admin.get("id") if admin else "unknown",
            details={"email": clean_email, "otp_sent": True},
            ip_address=ip_address
        )

        return _with_dev_otp({
            "success": True,
            "message": f"A 6-digit verification code has been dispatched to {clean_email}.",
            "email": clean_email
        }, otp_code)

    def verify_forgot_otp(self, email: str, otp: str, ip_address: Optional[str] = None) -> Dict[str, Any]:
        clean_email = email.lower().strip()
        is_valid, err_msg, otp_record = otp_repo.verify_otp(clean_email, otp)
        if not is_valid:
            audit_service.log(
                admin={"email": clean_email, "role": "admin"},
                action="admin:forgot_otp_failed",
                entity_type="admin",
                entity_id="unknown",
                details={"reason": err_msg},
                ip_address=ip_address
            )
            raise BadRequestException(err_msg)

        reset_token = f"rst_{secrets.token_urlsafe(24)}"
        if otp_record:
            otp_record["reset_token_hash"] = hashlib.sha256(reset_token.encode("utf-8")).hexdigest()
            otp_record["reset_expires_at"] = datetime.now(timezone.utc) + timedelta(minutes=RESET_TOKEN_MINUTES)

        audit_service.log(
            admin={"email": clean_email, "role": "admin"},
            action="admin:forgot_otp_verified",
            entity_type="admin",
            entity_id="unknown",
            details={"email": clean_email},
            ip_address=ip_address
        )

        return {
            "success": True,
            "message": "Verification code verified successfully.",
            "email": clean_email,
            "token": reset_token
        }

    def resend_forgot_otp(self, email: str, ip_address: Optional[str] = None) -> Dict[str, Any]:
        return self.forgot_password(email, ip_address=ip_address)

    def reset_password(
        self,
        token: Optional[str],
        new_password: str,
        email: Optional[str] = None,
        ip_address: Optional[str] = None
    ) -> Dict[str, Any]:
        clean_email = (email or "").lower().strip()
        invalid = BadRequestException("This password reset link is invalid or has expired. Please request a new verification code.")

        # Only the token issued after the emailed code was verified (for this same email) allows a reset.
        record = otp_repo.get_by_email(clean_email) if clean_email else None
        stored_hash = (record or {}).get("reset_token_hash")
        if not token or not stored_hash or record.get("invitation_id") != "forgot_password":
            raise invalid
        if not hmac.compare_digest(hashlib.sha256(token.strip().encode("utf-8")).hexdigest(), stored_hash):
            raise invalid
        now = datetime.now(timezone.utc)
        if not record.get("reset_expires_at") or record["reset_expires_at"] < now:
            otp_repo.invalidate_for_email(clean_email)
            raise invalid

        admin = admin_repo.get_by_email(clean_email)
        if not admin:
            otp_repo.invalidate_for_email(clean_email)
            raise invalid

        pwd_hash = get_password_hash(new_password)

        # users.password_hash is where admin passwords are stored (admins has no password column);
        # the built-in super admin is not in Supabase and keeps its environment password after a restart.
        if _is_uuid(admin["id"]):
            try:
                supabase_strict.update("users", {"id": f"eq.{admin['id']}"}, {
                    "password_hash": pwd_hash,
                    "updated_at": now.isoformat()
                })
            except SupabaseError as e:
                logger.error(f"Password reset could not be saved: {e}")
                raise UpstreamDatabaseException("Your password could not be updated right now. Please try again in a moment.")

        admin_repo.update_admin(admin["id"], {"hashed_password": pwd_hash})
        otp_repo.invalidate_for_email(clean_email)

        audit_service.log(
            admin=admin,
            action="admin:password_reset_completed",
            entity_type="admin",
            entity_id=admin["id"],
            details={"email": admin["email"]},
            ip_address=ip_address
        )

        return {
            "success": True,
            "message": "Password updated successfully! Please sign in with your new credentials."
        }

admin_auth_service = AdminAuthService()

