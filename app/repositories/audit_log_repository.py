from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime, timezone
import uuid
from app.db.database import db

class AuditLogRepository:
    def create_log(
        self,
        admin_id: Optional[str],
        admin_email: str,
        action: str,
        entity_type: str,
        entity_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        description: Optional[str] = None,
        reason: Optional[str] = None,
        ip_address: Optional[str] = None,
        admin_name: Optional[str] = None,
        log_id: Optional[str] = None
    ) -> Dict[str, Any]:
        with db._lock:
            uid = log_id or str(uuid.uuid4())
            meta = {
                "admin_email": admin_email,
                "admin_name": admin_name or admin_email.split("@")[0],
                "ip_address": ip_address or "127.0.0.1",
                **(details or {})
            }
            if reason:
                meta["reason"] = reason

            desc = description
            if not desc:
                target = f" {entity_type} {entity_id}" if entity_id else f" {entity_type}"
                desc = f"Action '{action}' executed on{target} by {admin_email}"

            log_entry = {
                "id": uid,
                "admin_id": admin_id if admin_id and admin_id != "system" else None,
                "admin_email": admin_email,
                "admin_name": meta.get("admin_name", "Admin"),
                "action": action,
                "entity_type": entity_type,
                "entity_id": str(entity_id) if entity_id is not None else None,
                "description": desc,
                "metadata": meta,
                "details": details or {},
                "reason": reason,
                "ip_address": ip_address or "127.0.0.1",
                "created_at": datetime.now(timezone.utc)
            }
            db.audit_logs.append(log_entry)
            return log_entry

    def list_logs(
        self,
        admin_id: Optional[str] = None,
        action: Optional[str] = None,
        entity_type: Optional[str] = None,
        entity_id: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        page: int = 1,
        limit: int = 20
    ) -> Tuple[List[Dict[str, Any]], int]:
        with db._lock:
            items = list(db.audit_logs)

            if admin_id:
                items = [l for l in items if l.get("admin_id") == admin_id]

            if action:
                items = [l for l in items if action.lower() in l.get("action", "").lower()]

            if entity_type:
                items = [l for l in items if l.get("entity_type", "").lower() == entity_type.lower()]

            if entity_id:
                items = [l for l in items if l.get("entity_id") == entity_id]

            def _to_dt(val: Any) -> datetime:
                if isinstance(val, datetime):
                    return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
                if isinstance(val, str):
                    try:
                        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
                        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
                    except Exception:
                        return datetime.min.replace(tzinfo=timezone.utc)
                return datetime.min.replace(tzinfo=timezone.utc)

            if start_date:
                sd = _to_dt(start_date)
                items = [l for l in items if _to_dt(l.get("created_at")) >= sd]

            if end_date:
                ed = _to_dt(end_date)
                items = [l for l in items if _to_dt(l.get("created_at")) <= ed]

            items.sort(key=lambda x: _to_dt(x.get("created_at")).timestamp(), reverse=True)
            total = len(items)
            start = (page - 1) * limit
            end = start + limit
            return items[start:end], total

    def get_by_id(self, log_id: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            for l in db.audit_logs:
                if l.get("id") == log_id:
                    return l
            return None

audit_log_repo = AuditLogRepository()
