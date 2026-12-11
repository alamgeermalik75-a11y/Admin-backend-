import logging
from typing import Dict, Any, Optional
from datetime import datetime, timezone
from app.db.database import db
from app.db.supabase_client import supabase

logger = logging.getLogger("speecheasy.sync")


def _parse_dt(val: Any, default_now: bool = True) -> Optional[datetime]:
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    if isinstance(val, str) and val.strip():
        try:
            dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            pass
    return datetime.now(timezone.utc) if default_now else None


async def sync_all_from_supabase():
    """
    Fetches live data from the 18-table Supabase PostgreSQL schema and synchronizes it
    into the in-memory repository without modifying any schema or columns.
    """
    logger.info("Starting Supabase synchronization with actual 18-table PostgreSQL schema...")
    try:
        # Clear mock/seed collections so only real Supabase data is served
        with db._lock:
            db.therapists.clear()
            db.patients.clear()
            db.attempts.clear()
            db.progress_events.clear()
            db.daily_tips.clear()
            db.ratings.clear()
            db.notifications.clear()
            db.curriculum.clear()
            db.audit_logs.clear()
            db.invitations.clear()

        # 5. Sync Daily Tips (id, created_at, tip_text, is_active, sort_order)
        supa_tips = await supabase.get_all("daily_tips")
        if supa_tips:
            with db._lock:
                for tip in supa_tips:
                    tip_id = str(tip.get("id") or "")
                    if not tip_id:
                        continue
                    tip_text = tip.get("tip_text") or ""
                    s_ord = int(tip.get("sort_order") or 0)
                    db.daily_tips[tip_id] = {
                        "id": tip_id,
                        "tip_text": tip_text,
                        "title": tip_text[:40] + "..." if len(tip_text) > 40 else tip_text,
                        "content": tip_text,
                        "sort_order": s_ord,
                        "order_index": s_ord,
                        "is_active": bool(tip.get("is_active", True)),
                        "created_at": _parse_dt(tip.get("created_at")),
                        "updated_at": None,
                    }

        # 7. Sync Notifications (id, created_at, patient_uid, icon, message, is_read)
        supa_notifs = await supabase.get_all("notifications")
        if supa_notifs:
            with db._lock:
                for n in supa_notifs:
                    n_id = str(n.get("id") or "")
                    if not n_id:
                        continue
                    p_uid = str(n.get("patient_uid")) if n.get("patient_uid") else None
                    msg = n.get("message") or ""
                    db.notifications[n_id] = {
                        "id": n_id,
                        "patient_uid": p_uid,
                        "icon": n.get("icon") or "🔔",
                        "message": msg,
                        "title": msg[:40] + "..." if len(msg) > 40 else msg,
                        "is_read": bool(n.get("is_read", False)),
                        "target_type": "patient" if p_uid else "all",
                        "target_patient_uids": [p_uid] if p_uid else [],
                        "is_sent": True,
                        "sent_by_admin_id": "",
                        "recipient_count": 1,
                        "created_at": _parse_dt(n.get("created_at")),
                    }

        # 8. Sync Users & Admins (join admins.id -> users.id; also support existing live admins columns)
        supa_users = await supabase.get_all("users")
        users_by_id: Dict[str, Dict[str, Any]] = {}
        for u in (supa_users or []):
            u_id = str(u.get("id") or "")
            if u_id:
                users_by_id[u_id] = u
                with db._lock:
                    db.users[u_id] = u

        supa_admins = await supabase.get_all("admins")
        if supa_admins:
            with db._lock:
                for a in supa_admins:
                    a_id = str(a.get("id") or "")
                    if not a_id:
                        continue
                    u = users_by_id.get(a_id, {})
                    email = a.get("email") or u.get("email")
                    if not email:
                        continue
                    db.admins[a_id] = {
                        "id": a_id,
                        "email": email,
                        "hashed_password": a.get("hashed_password") or u.get("password_hash") or db.admins.get(a_id, {}).get("hashed_password") or "",
                        "full_name": a.get("full_name") or email.split("@")[0],
                        "role": a.get("role") or u.get("role") or "admin",
                        "is_active": bool(a.get("is_active", u.get("is_active", True))),
                        "is_verified": bool(u.get("is_verified", True)),
                        "last_login": a.get("last_login"),
                        "created_at": _parse_dt(a.get("created_at") or u.get("created_at")),
                        "updated_at": _parse_dt(a.get("updated_at") or u.get("updated_at"), default_now=False),
                    }
            logger.info(f"Synchronized {len(supa_admins)} administrators from Supabase.")

        # 9. Sync Admin Invitations (public.admin_invitations)
        supa_invites = await supabase.get_all("admin_invitations")
        if supa_invites:
            with db._lock:
                for inv in supa_invites:
                    inv_id = str(inv.get("id") or "")
                    if not inv_id:
                        continue
                    db.invitations[inv_id] = {
                        "id": inv_id,
                        "email": inv.get("email") or "",
                        "invited_by_admin_id": inv.get("invited_by_admin_id"),
                        "token_hash": inv.get("token_hash") or "",
                        "role": inv.get("role") or "admin",
                        "status": inv.get("status") or "pending",
                        "expires_at": _parse_dt(inv.get("expires_at")),
                        "created_at": _parse_dt(inv.get("created_at")),
                        "accepted_at": _parse_dt(inv.get("accepted_at"), default_now=False),
                        "revoked_at": _parse_dt(inv.get("revoked_at"), default_now=False),
                    }

        # 10. Therapists, users/profiles/patients, focus sounds, attempts, progress events, ratings and
        #     admin activity logs are loaded by the live-sync module, which also keeps them current.
        from app.db.live_sync import refresh_live_data
        await refresh_live_data(initial=True)

    except Exception as e:
        logger.warning(f"Supabase sync warning (continuing with existing records): {e}")
