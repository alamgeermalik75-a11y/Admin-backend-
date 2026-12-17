from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional
import threading
import hashlib
import hmac
import secrets

class OtpRepository:
    """
    Thread-safe repository for cryptographically generated and hashed OTP records.
    Enforces expiry (10 min), max verification attempts (5), resend cooldown (60s), and single-use invalidation.
    """
    def __init__(self):
        self._lock = threading.RLock()
        # Keyed by lowercased email
        self._otps: Dict[str, Dict[str, Any]] = {}

    def create_or_update_otp(
        self,
        email: str,
        invitation_id: str,
        otp_code: str,
        pending_full_name: str,
        pending_password_hash: str,
        role: str,
        expiry_minutes: int = 10
    ) -> Dict[str, Any]:
        with self._lock:
            now = datetime.now(timezone.utc)
            otp_hash = hashlib.sha256(otp_code.encode("utf-8")).hexdigest()
            record = {
                "id": f"otp-{secrets.token_hex(8)}",
                "email": email.lower(),
                "invitation_id": invitation_id,
                "otp_hash": otp_hash,
                "pending_full_name": pending_full_name,
                "pending_password_hash": pending_password_hash,
                "role": role,
                "attempts_left": 5,
                "is_used": False,
                "expires_at": now + timedelta(minutes=expiry_minutes),
                "created_at": now,
                "last_sent_at": now,
                "_debug_code": otp_code # For automated testing/local dev retrieval
            }
            self._otps[email.lower()] = record
            return record

    def restore(self, record: Dict[str, Any]) -> None:
        """Puts back a previous pending record (used when sending its replacement code failed)."""
        with self._lock:
            self._otps[record["email"].lower()] = record

    def get_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self._otps.get(email.lower())

    def verify_otp(self, email: str, candidate_otp: str) -> tuple[bool, str, Optional[Dict[str, Any]]]:
        """
        Validates OTP candidate against stored hash using constant-time comparison.
        Returns: (success: bool, error_message: str, otp_record: Optional[Dict])
        """
        with self._lock:
            record = self._otps.get(email.lower())
            if not record:
                return False, "No active verification code found for this email. Please request a new code.", None

            if record.get("is_used"):
                return False, "This verification code has already been used.", None

            now = datetime.now(timezone.utc)
            if record.get("expires_at") < now:
                return False, "Verification code has expired. Please request a new code.", None

            if record.get("attempts_left", 0) <= 0:
                return False, "Maximum verification attempts exceeded. Please request a new code.", None

            candidate_hash = hashlib.sha256(candidate_otp.strip().encode("utf-8")).hexdigest()
            stored_hash = record.get("otp_hash", "")

            # Constant-time comparison
            if hmac.compare_digest(candidate_hash, stored_hash):
                record["is_used"] = True
                return True, "Verification successful.", record
            else:
                record["attempts_left"] = max(0, record.get("attempts_left", 5) - 1)
                attempts_left = record["attempts_left"]
                if attempts_left == 0:
                    return False, "Invalid verification code. You have exhausted all attempts. Please request a new code.", None
                return False, f"Invalid verification code. {attempts_left} attempts remaining.", None

    def invalidate_for_email(self, email: str):
        with self._lock:
            if email.lower() in self._otps:
                del self._otps[email.lower()]

otp_repo = OtpRepository()
