import asyncio
import logging
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
import hashlib
from app.db.database import db
from app.db.supabase_client import supabase_strict, SupabaseError
from app.core.exceptions import UpstreamDatabaseException

logger = logging.getLogger("speecheasy.invitations")

def _fire_and_forget(coro):
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except RuntimeError:
        try:
            asyncio.run(coro)
        except Exception as e:
            logger.warning(f"Error running invitation Supabase task: {e}")

class InvitationRepository:
    """
    Repository for Admin Invitations.
    Stores SHA-256 hashes of invitation tokens and tracks lifecycle (pending, accepted, revoked, expired).
    """
    def _hash_token(self, raw_token: str) -> str:
        return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()

    def get_by_raw_token(self, raw_token: str) -> Optional[Dict[str, Any]]:
        token_hash = self._hash_token(raw_token)
        with db._lock:
            for inv in db.invitations.values():
                if inv.get("token_hash") == token_hash or inv.get("token") == raw_token:
                    return inv
            return None

    def get_by_token(self, token_or_hash: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            for inv in db.invitations.values():
                if inv.get("token_hash") == token_or_hash or inv.get("token") == token_or_hash:
                    return inv
            # Try hashing it as raw token
            hashed = self._hash_token(token_or_hash)
            for inv in db.invitations.values():
                if inv.get("token_hash") == hashed:
                    return inv
            return None

    def get_by_id(self, invite_id: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            return db.invitations.get(invite_id)

    def get_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            for inv in db.invitations.values():
                if inv.get("email", "").lower() == email.lower():
                    return inv
            return None

    def list_invitations(self) -> List[Dict[str, Any]]:
        with db._lock:
            now = datetime.now(timezone.utc)
            result = []
            for inv in db.invitations.values():
                # Auto-evaluate expired status
                if inv.get("status") == "pending" and inv.get("expires_at") and inv.get("expires_at") < now:
                    inv["status"] = "expired"
                result.append(inv)
            return sorted(result, key=lambda x: x.get("created_at", datetime.min), reverse=True)

    @staticmethod
    def _iso(val: Any) -> Any:
        return val.isoformat() if isinstance(val, datetime) else val

    @staticmethod
    def _persisted_admin_id(admin_id: Any) -> Optional[str]:
        """admin_invitations.invited_by_admin_id must point at a row in public.admins (the built-in super admin has none)."""
        if not admin_id:
            return None
        try:
            rows = supabase_strict.select("admins", {"id": f"eq.{admin_id}"}, select="id")
        except SupabaseError:
            return None
        return str(admin_id) if rows else None

    def create_invitation(self, inv_data: Dict[str, Any]) -> Dict[str, Any]:
        """Saves the invitation to Supabase first; it only becomes usable once stored (so links survive restarts)."""
        try:
            supabase_strict.insert("admin_invitations", {
                "id": inv_data["id"],
                "email": inv_data["email"],
                "invited_by_admin_id": self._persisted_admin_id(inv_data.get("invited_by_admin_id")),
                "token_hash": inv_data["token_hash"],
                "role": inv_data.get("role", "admin"),
                "status": inv_data.get("status", "pending"),
                "expires_at": self._iso(inv_data["expires_at"]),
                "created_at": self._iso(inv_data.get("created_at")) or datetime.now(timezone.utc).isoformat(),
            })
        except SupabaseError as e:
            logger.error(f"Invitation could not be saved: {e}")
            raise UpstreamDatabaseException("The invitation could not be saved to the database. Nothing was sent; please try again.")
        with db._lock:
            db.invitations[inv_data["id"]] = inv_data
        return inv_data

    def update_invitation(self, invite_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Saves the change to Supabase first, then applies it in memory."""
        with db._lock:
            if invite_id not in db.invitations:
                return None
        supa_updates: Dict[str, Any] = {}
        for k in ("status", "token_hash"):
            if k in updates:
                supa_updates[k] = updates[k]
        for dt_key in ("expires_at", "accepted_at", "revoked_at"):
            if dt_key in updates:
                supa_updates[dt_key] = self._iso(updates[dt_key])
        if updates.get("used_at") is not None and "accepted_at" not in supa_updates:
            supa_updates["accepted_at"] = self._iso(updates["used_at"])
        if supa_updates:
            try:
                supabase_strict.update("admin_invitations", {"id": f"eq.{invite_id}"}, supa_updates)
            except SupabaseError as e:
                logger.error(f"Invitation {invite_id} could not be updated: {e}")
                raise UpstreamDatabaseException("The invitation could not be updated in the database. Nothing was changed; please try again.")
        with db._lock:
            if invite_id not in db.invitations:
                return None
            db.invitations[invite_id].update(updates)
            return db.invitations[invite_id]

invitation_repo = InvitationRepository()
