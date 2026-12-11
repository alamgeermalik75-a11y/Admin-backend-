"""
Live synchronization of user and therapist data from Supabase into the in-memory store.

Data model traced from the live database (see speecheasy_exact_schema.sql):
  * users            - app accounts (role 'patient' for parents, 'admin' for admins). users.id == profiles.patient_uid.
                       users.is_active is the only account status field for app users.
  * profiles         - parent/child profile created in the User App (patient_uid UNIQUE).
  * focus_sound      - the child's current focus sound and its progress (0..1), keyed by patient_uid.
  * attempts / progress_events / notifications - child activity, keyed by patient_uid (no FK).
  * patients         - therapist <-> child links (doctor_id -> therapists.id). patient_uid is often NULL,
                       in which case parent_email identifies the parent account.
  * therapists       - Therapist App accounts (own password_hash; therapists are NOT rows in users).
                       status is limited to pending/approved/rejected; there is no active flag.
  * ratings          - doctor_id -> therapists.id, patient_uid -> profiles.patient_uid.
  * admin_activity_logs - audit trail. Also used to keep snapshots of records removed from the apps,
                       because the schema has no soft-delete columns.

The mobile apps write to Supabase directly, so the admin backend cannot be notified of their changes.
This module polls the relevant tables, rebuilds the admin view when anything changed, records app-side
removals (therapist account removed, user account deleted, profile removed) in admin_activity_logs with a
snapshot of the removed record, and bumps db.data_version so the admin panel refreshes itself.
"""
import asyncio
import hashlib
import json
import logging
import uuid
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.core.config import settings
from app.db.database import db
from app.db.supabase_client import supabase_strict, SupabaseError

logger = logging.getLogger("speecheasy.live_sync")

LIVE_TABLES: Dict[str, str] = {
    "users": "*",
    "profiles": "*",
    "patients": "*",
    "focus_sound": "*",
    "attempts": "*",
    "progress_events": "*",
    "therapists": "*",
    "ratings": "*",
    "notifications": "id,patient_uid,created_at",
    "admin_activity_logs": "*",
}

ACTION_THERAPIST_REMOVED = "therapist:account_removed"
ACTION_USER_ACCOUNT_DELETED = "user:account_deleted"
ACTION_USER_PROFILE_REMOVED = "user:profile_removed"
ACTION_ADMIN_PATIENT_DELETE = "patient:delete"
ACTION_ADMIN_THERAPIST_DELETE = "therapist:delete"
USER_SNAPSHOT_ACTIONS = (ACTION_USER_PROFILE_REMOVED, ACTION_USER_ACCOUNT_DELETED, ACTION_ADMIN_PATIENT_DELETE)

SYSTEM_EMAIL = "system@speakeasy.internal"
SENSITIVE_FIELDS = {"password_hash", "hashed_password", "google_subject"}


# --------------------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------------------
def parse_dt(val: Any, default_now: bool = True) -> Optional[datetime]:
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    if isinstance(val, str) and val.strip():
        try:
            dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc) if default_now else None


def sanitize(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not row:
        return None
    return {k: v for k, v in row.items() if k not in SENSITIVE_FIELDS}


def is_uuid(val: Any) -> bool:
    try:
        uuid.UUID(str(val))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def _s(val: Any) -> str:
    return "" if val is None else str(val)


def _fingerprint(raw: Dict[str, List[Dict[str, Any]]]) -> str:
    h = hashlib.sha256()
    for table in sorted(raw):
        rows = sorted(raw[table], key=lambda r: _s(r.get("id")))
        h.update(table.encode())
        h.update(json.dumps(rows, sort_keys=True, default=str).encode())
    return h.hexdigest()


def log_snapshot(log: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    meta = log.get("metadata") or {}
    before = meta.get("before") if isinstance(meta, dict) else None
    if not isinstance(before, dict):
        details = log.get("details") or {}
        before = details.get("before") if isinstance(details, dict) else None
    return before if isinstance(before, dict) else None


def _log_after(log: Dict[str, Any]) -> Dict[str, Any]:
    meta = log.get("metadata") or {}
    after = meta.get("after") if isinstance(meta, dict) else None
    if not isinstance(after, dict):
        details = log.get("details") or {}
        after = details.get("after") if isinstance(details, dict) else None
        if not isinstance(after, dict) and isinstance(details, dict):
            after = details
    return after if isinstance(after, dict) else {}


def latest_logs_by_entity(logs: Iterable[Dict[str, Any]], actions: Tuple[str, ...]) -> Dict[str, Dict[str, Any]]:
    latest: Dict[str, Dict[str, Any]] = {}
    for lg in logs:
        if lg.get("action") not in actions or not lg.get("entity_id"):
            continue
        eid = str(lg["entity_id"])
        cur = latest.get(eid)
        if cur is None or parse_dt(lg.get("created_at")) > parse_dt(cur.get("created_at")):
            latest[eid] = lg
    return latest


def rejection_reasons(logs: Iterable[Dict[str, Any]]) -> Dict[str, str]:
    """Latest rejection reason per therapist. The therapists table has no reason column, so the
    reason is kept in the therapist:reject entry of admin_activity_logs."""
    out: Dict[str, str] = {}
    for eid, lg in latest_logs_by_entity(logs, ("therapist:reject",)).items():
        reason = _log_after(lg).get("reason") or lg.get("reason")
        if reason:
            out[eid] = str(reason)
    return out


# --------------------------------------------------------------------------------------
# Builders (raw Supabase rows -> in-memory records consumed by repositories/services)
# --------------------------------------------------------------------------------------
def build_therapist(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": _s(row.get("id")),
        "full_name": row.get("full_name") or "",
        "email": row.get("email") or "",
        "phone": row.get("phone") or "",
        "qualification": row.get("qualification") or "",
        "license_number": row.get("license_number") or "",
        "years_of_experience": int(row.get("years_of_experience") or 0),
        "languages_spoken": row.get("languages_spoken") or "",
        "consultation_fee": float(row.get("consultation_fee") or 0.0),
        "status": row.get("status") or "pending",
        "doctor_code": row.get("doctor_code"),
        "rating": float(row.get("rating") or 0.0),
        "db_rating": float(row.get("rating") or 0.0),
        "email_verified": bool(row.get("email_verified", False)),
        "has_password": bool(row.get("password_hash")),
        "is_active": True,
        "account_state": "active",
        "removed_at": None,
        "rejection_reason": None,
        "created_at": parse_dt(row.get("created_at")),
        "updated_at": parse_dt(row.get("updated_at"), default_now=False),
    }


def build_attempt(row: Dict[str, Any]) -> Dict[str, Any]:
    score = int(row.get("score") or 0)
    dt = parse_dt(row.get("attempted_at") or row.get("created_at"))
    level = row.get("level_key") or "words"
    return {
        "id": _s(row.get("id")),
        "patient_uid": _s(row.get("patient_uid")),
        "alphabet_name": row.get("alphabet_name") or "",
        "level_key": level,
        "category": level.capitalize(),
        "item_id": row.get("item_id") or "",
        "item_text": None,
        "score": float(score),
        "passed": score >= 70,
        "audio_recording_url": None,
        "attempted_at": dt,
        "created_at": dt,
    }


def build_progress_event(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": _s(row.get("id")),
        "patient_uid": _s(row.get("patient_uid")),
        "item_id": row.get("item_id") or "",
        "alphabet_name": row.get("alphabet_name") or "",
        "level_key": row.get("level_key") or "words",
        "previous_score": int(row.get("previous_score") or 0),
        "new_score": int(row.get("new_score") or 0),
        "progress_earned": float(row.get("progress_earned") or 0.0),
        "event_type": "score_update",
        "details": f"Earned {row.get('progress_earned', 0)}% progress in {row.get('alphabet_name', '')}",
        "created_at": parse_dt(row.get("earned_at") or row.get("created_at")),
    }


def build_log(row: Dict[str, Any]) -> Dict[str, Any]:
    after = row.get("after_data")
    return {
        "id": _s(row.get("id")),
        "admin_id": row.get("admin_id"),
        "admin_email": row.get("admin_email") or "",
        "admin_name": (row.get("admin_email") or "admin").split("@")[0],
        "action": row.get("action") or "",
        "description": row.get("description") or "",
        "entity_type": row.get("entity_type") or "",
        "entity_id": row.get("entity_id"),
        "metadata": {"before": row.get("before_data"), "after": after},
        "reason": after.get("reason") if isinstance(after, dict) else None,
        "created_at": parse_dt(row.get("created_at")),
    }


def build_link(row: Dict[str, Any], resolved_uid: Optional[str]) -> Dict[str, Any]:
    return {
        "id": _s(row.get("id")),
        "doctor_id": _s(row.get("doctor_id")),
        "name": row.get("name") or "",
        "age": row.get("age"),
        "phone": row.get("phone") or "",
        "parent_email": row.get("parent_email"),
        "patient_uid": row.get("patient_uid"),
        "resolved_patient_uid": resolved_uid,
        "created_at": parse_dt(row.get("created_at")),
    }


def _streak_and_last(dates: List[datetime]) -> Tuple[int, Optional[datetime]]:
    if not dates:
        return 0, None
    last = max(dates)
    days = {d.astimezone(timezone.utc).date() for d in dates}
    today = datetime.now(timezone.utc).date()
    cursor = max(days)
    if cursor < today - timedelta(days=1):
        return 0, last
    streak = 0
    while cursor in days:
        streak += 1
        cursor -= timedelta(days=1)
    return streak, last


def build_people(
    users_rows: List[Dict[str, Any]],
    profile_rows: List[Dict[str, Any]],
    link_rows: List[Dict[str, Any]],
    focus_rows: List[Dict[str, Any]],
    attempts: Dict[str, Dict[str, Any]],
    progress_events: Dict[str, Dict[str, Any]],
    notification_rows: List[Dict[str, Any]],
    therapists: Dict[str, Dict[str, Any]],
    logs: List[Dict[str, Any]],
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Returns (people keyed by patient_uid, therapist links keyed by patients.id)."""
    patient_users = {_s(u.get("id")): u for u in users_rows if (u.get("role") or "patient") == "patient" and u.get("id")}
    email_to_uid = {(u.get("email") or "").lower(): uid for uid, u in patient_users.items() if u.get("email")}
    profiles = {_s(p.get("patient_uid")): p for p in profile_rows if p.get("patient_uid")}

    focus: Dict[str, Dict[str, Any]] = {}
    for f in focus_rows:
        uid = _s(f.get("patient_uid"))
        if not uid:
            continue
        cur = focus.get(uid)
        if cur is None or parse_dt(f.get("updated_at") or f.get("created_at")) >= parse_dt(cur.get("updated_at") or cur.get("created_at")):
            focus[uid] = f

    attempts_by_uid: Dict[str, List[datetime]] = defaultdict(list)
    for a in attempts.values():
        if a.get("patient_uid"):
            attempts_by_uid[a["patient_uid"]].append(parse_dt(a.get("created_at")))
    activity_uids = set(attempts_by_uid) | set(focus)
    activity_uids |= {e.get("patient_uid") for e in progress_events.values() if e.get("patient_uid")}
    activity_uids |= {_s(n.get("patient_uid")) for n in notification_rows if n.get("patient_uid")}

    snapshots = latest_logs_by_entity(logs, USER_SNAPSHOT_ACTIONS)

    # Therapist links (public.patients): resolve the parent account by patient_uid, then by parent_email.
    links: Dict[str, Dict[str, Any]] = {}
    links_by_uid: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in link_rows:
        raw_uid = _s(row.get("patient_uid"))
        resolved = None
        if raw_uid and (raw_uid in patient_users or raw_uid in profiles):
            resolved = raw_uid
        elif row.get("parent_email"):
            resolved = email_to_uid.get(str(row["parent_email"]).lower())
        link = build_link(row, resolved)
        links[link["id"]] = link
        if resolved:
            links_by_uid[resolved].append(link)

    candidate_uids = set(patient_users) | set(profiles)
    for uid in snapshots:
        if uid in activity_uids or uid in links_by_uid:
            candidate_uids.add(uid)

    people: Dict[str, Dict[str, Any]] = {}
    for uid in candidate_uids:
        user = patient_users.get(uid)
        profile = profiles.get(uid)
        snap_log = snapshots.get(uid)
        snap = log_snapshot(snap_log) if snap_log else None
        snap_profile = (snap or {}).get("profile") if isinstance((snap or {}).get("profile"), dict) else None
        snap_user = (snap or {}).get("user") if isinstance((snap or {}).get("user"), dict) else None
        src = profile or snap_profile or {}
        user_links = sorted(links_by_uid.get(uid, []), key=lambda l: l["created_at"], reverse=True)
        primary = user_links[0] if user_links else None

        therapist = therapists.get(primary["doctor_id"]) if primary else None
        if therapist is None and src.get("doctor_uid"):
            du = _s(src.get("doctor_uid"))
            therapist = therapists.get(du) or next((t for t in therapists.values() if t.get("doctor_code") and t["doctor_code"] == du.upper()), None)

        if user is not None:
            if not user.get("is_active", True):
                deleted_by_admin = snap_log is not None and snap_log.get("action") == ACTION_ADMIN_PATIENT_DELETE and profile is None
                status, reason = "inactive", ("deleted_by_admin" if deleted_by_admin else "deactivated")
            elif profile is not None:
                status, reason = "active", None
            elif uid in activity_uids or snap is not None:
                status, reason = "inactive", "profile_removed"
            else:
                status, reason = "pending", "profile_not_created"
        elif profile is not None and not is_uuid(uid):
            status, reason = "inactive", "no_app_account"
        else:
            status, reason = "deleted", "account_deleted"

        f = focus.get(uid) or ((snap or {}).get("focus_sound") if isinstance((snap or {}).get("focus_sound"), dict) else None) or {}
        raw_prog = float(f.get("progress") or 0.0)
        progress_pct = round(raw_prog * 100.0 if raw_prog <= 1.0 else raw_prog, 1)
        streak, last_practice = _streak_and_last(attempts_by_uid.get(uid, []))
        age_val = src.get("age") if src.get("age") is not None else (primary or {}).get("age")
        email = (user or {}).get("email") or (snap_user or {}).get("email") or (primary or {}).get("parent_email") or ""
        created = (user or {}).get("created_at") or src.get("created_at") or (snap_user or {}).get("created_at")
        updated_candidates = [parse_dt(x, default_now=False) for x in ((user or {}).get("updated_at"), (profile or {}).get("updated_at"))]
        updated_candidates = [d for d in updated_candidates if d]

        people[uid] = {
            "id": _s((profile or {}).get("id")) or uid,
            "patient_uid": uid,
            "user_id": uid if user is not None else None,
            "email": email,
            "parent_email": email or None,
            "auth_provider": (user or snap_user or {}).get("auth_provider"),
            "is_verified": bool((user or {}).get("is_verified", False)),
            "user_is_active": bool(user.get("is_active", True)) if user is not None else False,
            "has_account": user is not None,
            "has_profile": profile is not None,
            "account_status": status,
            "status_reason": reason,
            "is_active": status == "active",
            "status_changed_at": parse_dt(snap_log.get("created_at")) if snap_log and status != "active" else None,
            "parent_name": src.get("parent_name") or "",
            "child_name": src.get("child_name") or (primary or {}).get("name") or "",
            "name": src.get("child_name") or (primary or {}).get("name") or "",
            "age": int(age_val) if age_val is not None else 0,
            "age_value": int(age_val) if age_val is not None else None,
            "phone": src.get("phone") or (primary or {}).get("phone") or "",
            "doctor_id": therapist["id"] if therapist else None,
            "doctor_uid": src.get("doctor_uid"),
            "doctor_code": therapist.get("doctor_code") if therapist else None,
            "therapist_name": therapist.get("full_name") if therapist else None,
            "link_ids": [l["id"] for l in user_links],
            "focus_sound": f.get("sound") or "",
            "focus_alphabet": f.get("alphabet_name") or "",
            "overall_progress": progress_pct,
            "mastery_percentage": progress_pct,
            "streak_days": streak,
            "last_practice_at": last_practice,
            "created_at": parse_dt(created),
            "updated_at": max(updated_candidates) if updated_candidates else None,
        }
    return people, links


def build_therapists(rows: List[Dict[str, Any]], logs: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    therapists = {}
    for row in rows:
        if row.get("id"):
            t = build_therapist(row)
            therapists[t["id"]] = t
    # Therapists that removed their account in the Therapist App: rebuilt from the logged snapshot.
    for eid, lg in latest_logs_by_entity(logs, (ACTION_THERAPIST_REMOVED,)).items():
        if eid in therapists or eid in db.admin_removed_ids:
            continue
        snap = log_snapshot(lg)
        if not snap:
            continue
        t = build_therapist({**snap, "id": eid})
        t.update({"is_active": False, "account_state": "removed", "status": "removed",
                  "removed_at": parse_dt(lg.get("created_at"))})
        therapists[eid] = t
    for tid, reason in rejection_reasons(logs).items():
        if tid in therapists and therapists[tid]["status"] == "rejected":
            therapists[tid]["rejection_reason"] = reason
    return therapists


def build_ratings(rows: List[Dict[str, Any]], therapists: Dict[str, Dict[str, Any]],
                  people: Dict[str, Dict[str, Any]], previous: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    out = {}
    for r in rows:
        r_id = _s(r.get("id"))
        if not r_id:
            continue
        doc_id = _s(r.get("doctor_id"))
        p_uid = _s(r.get("patient_uid"))
        prev = previous.get(r_id, {})
        out[r_id] = {
            "id": r_id,
            "doctor_id": doc_id,
            "therapist_id": doc_id,
            "therapist_name": therapists.get(doc_id, {}).get("full_name", "Therapist"),
            "doctor_code": therapists.get(doc_id, {}).get("doctor_code"),
            "patient_uid": p_uid,
            "patient_name": people.get(p_uid, {}).get("child_name") or p_uid,
            "rating_value": int(r.get("rating") or 5),
            "rating": int(r.get("rating") or 5),
            "review_text": None,
            # The ratings table has no moderation columns; keep in-memory moderation state across refreshes.
            "is_moderated": prev.get("is_moderated", False),
            "moderation_status": prev.get("moderation_status", "approved"),
            "moderation_notes": prev.get("moderation_notes"),
            "created_at": parse_dt(r.get("created_at")),
            "updated_at": parse_dt(r.get("updated_at"), default_now=False),
        }
    return out


# --------------------------------------------------------------------------------------
# Removal detection
# --------------------------------------------------------------------------------------
def _removal_log(action: str, entity_type: str, entity_id: str, description: str, before: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "admin_id": None,
        "admin_email": SYSTEM_EMAIL,
        "action": action,
        "description": description,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "before_data": before,
        "after_data": {"source": "mobile_app", "detected_by": "admin_live_sync"},
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def detect_removals(prev: Dict[str, Dict[str, Dict[str, Any]]], new: Dict[str, Dict[str, Dict[str, Any]]]) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    removed_by_admin = db.admin_removed_ids

    for tid, row in prev.get("therapists", {}).items():
        if tid not in new["therapists"] and tid not in removed_by_admin:
            name = row.get("full_name") or row.get("email") or tid
            events.append(_removal_log(ACTION_THERAPIST_REMOVED, "therapist", tid,
                                       f"Therapist '{name}' removed their account from the Therapist App.", sanitize(row)))

    for uid, user in prev.get("users", {}).items():
        if uid in new["users"] or uid in removed_by_admin:
            continue
        before = {"user": sanitize(user), "profile": prev.get("profiles", {}).get(uid), "focus_sound": prev.get("focus", {}).get(uid)}
        events.append(_removal_log(ACTION_USER_ACCOUNT_DELETED, "patient", uid,
                                   f"User account '{user.get('email') or uid}' was deleted from the User App.", before))

    for uid, profile in prev.get("profiles", {}).items():
        if uid in new["profiles"] or uid in removed_by_admin or uid not in new["users"]:
            continue
        before = {"user": sanitize(new["users"].get(uid)), "profile": profile, "focus_sound": prev.get("focus", {}).get(uid)}
        name = profile.get("child_name") or profile.get("parent_name") or uid
        events.append(_removal_log(ACTION_USER_PROFILE_REMOVED, "patient", uid,
                                   f"Profile '{name}' was removed from the User App; the account remains.", before))
    return events


# --------------------------------------------------------------------------------------
# Refresh
# --------------------------------------------------------------------------------------
async def _fetch_raw() -> Dict[str, List[Dict[str, Any]]]:
    tables = list(LIVE_TABLES.items())
    results = await asyncio.gather(*(supabase_strict.fetch_all(t, sel) for t, sel in tables))
    return {t: rows for (t, _), rows in zip(tables, results)}


def _merge_logs(fetched: List[Dict[str, Any]], existing: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_id = {lg["id"]: lg for lg in fetched if lg.get("id")}
    for lg in existing:  # keep entries not (yet) persisted to Supabase
        if lg.get("id") and lg["id"] not in by_id:
            by_id[lg["id"]] = lg
    return list(by_id.values())


async def refresh_live_data(initial: bool = False) -> bool:
    """Fetches the live tables and rebuilds the admin view if anything changed.
    Returns True when new data was applied. Raises SupabaseError when Supabase cannot be read,
    in which case the current in-memory data is left untouched."""
    with db._lock:
        start_gen = db.mutation_gen
        prev_state = db.live_state
    raw = await _fetch_raw()
    fp = _fingerprint(raw)
    if not initial and prev_state.get("_fingerprint") == fp:
        db.last_live_sync_at = datetime.now(timezone.utc)
        return False

    patient_users = {_s(u["id"]): u for u in raw["users"] if u.get("id") and (u.get("role") or "patient") == "patient"}
    new_state = {
        "users": patient_users,
        "profiles": {_s(p["patient_uid"]): p for p in raw["profiles"] if p.get("patient_uid")},
        "therapists": {_s(t["id"]): t for t in raw["therapists"] if t.get("id")},
        "focus": {_s(f["patient_uid"]): f for f in raw["focus_sound"] if f.get("patient_uid")},
        "_fingerprint": fp,
    }

    # Record app-side removals (therapist account removed, user account deleted, profile removed)
    log_rows = list(raw["admin_activity_logs"])
    if not initial and prev_state.get("therapists") is not None:
        for event in detect_removals(prev_state, new_state):
            try:
                await supabase_strict.insert_async("admin_activity_logs", event)
            except SupabaseError as e:
                logger.warning(f"Could not persist removal snapshot {event['action']} {event['entity_id']}: {e}")
            log_rows.append(event)
            logger.info(event["description"])

    logs = _merge_logs([build_log(r) for r in log_rows], db.audit_logs)
    therapists = build_therapists(raw["therapists"], logs)
    attempts = {a["id"]: a for a in (build_attempt(r) for r in raw["attempts"]) if a["id"]}
    progress_events = {e["id"]: e for e in (build_progress_event(r) for r in raw["progress_events"]) if e["id"]}
    people, links = build_people(raw["users"], raw["profiles"], raw["patients"], raw["focus_sound"], attempts,
                                 progress_events, raw["notifications"], therapists, logs)

    with db._lock:
        if db.mutation_gen != start_gen:
            # An admin write happened while we were fetching; this snapshot may be stale. Retry next cycle.
            return False
        ratings = build_ratings(raw["ratings"], therapists, people, db.ratings)
        corrections = {k: v for k, v in db.attempts.items() if v.get("is_correction")}
        db.therapists.clear(); db.therapists.update(therapists)
        db.patients.clear(); db.patients.update(people)
        db.patient_links.clear(); db.patient_links.update(links)
        db.attempts.clear(); db.attempts.update(attempts); db.attempts.update(corrections)
        db.progress_events.clear(); db.progress_events.update(progress_events)
        db.ratings.clear(); db.ratings.update(ratings)
        db.audit_logs[:] = logs
        db.live_state = new_state
        db.data_version += 1
        db.last_live_sync_at = datetime.now(timezone.utc)
    return True


async def live_sync_loop() -> None:
    interval = max(2, int(settings.LIVE_SYNC_INTERVAL_SECONDS))
    logger.info(f"Live sync started (every {interval}s).")
    while True:
        await asyncio.sleep(interval)
        try:
            await refresh_live_data()
        except asyncio.CancelledError:
            raise
        except Exception as e:  # keep the loop alive; current data stays in place
            logger.warning(f"Live sync cycle skipped: {e}")
