from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
from app.db.database import db

class DailyTipRepository:
    def list_tips(self, is_active: Optional[bool] = None) -> List[Dict[str, Any]]:
        with db._lock:
            items = list(db.daily_tips.values())
            if is_active is not None:
                items = [t for t in items if t.get("is_active") == is_active]
            
            for t in items:
                text = t.get("tip_text") or t.get("content") or ""
                t["tip_text"] = text
                t["content"] = text
                if not t.get("title"):
                    t["title"] = (text[:40] + "..." if len(text) > 40 else text) or "Daily Speech Tip"
                ord_idx = t.get("sort_order") if t.get("sort_order") is not None else (t.get("order_index") or 0)
                t["sort_order"] = ord_idx
                t["order_index"] = ord_idx

            items.sort(key=lambda x: x.get("sort_order", 0))
            return items

    def get_by_id(self, tip_id: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            t = db.daily_tips.get(tip_id)
            if t:
                text = t.get("tip_text") or t.get("content") or ""
                t["tip_text"] = text
                t["content"] = text
                if not t.get("title"):
                    t["title"] = (text[:40] + "..." if len(text) > 40 else text) or "Daily Speech Tip"
                ord_idx = t.get("sort_order") if t.get("sort_order") is not None else (t.get("order_index") or 0)
                t["sort_order"] = ord_idx
                t["order_index"] = ord_idx
            return t

    def create(self, data: Dict[str, Any]) -> Dict[str, Any]:
        with db._lock:
            text = data.get("tip_text") or data.get("content") or ""
            data["tip_text"] = text
            data["content"] = text
            ord_idx = data.get("sort_order") if data.get("sort_order") is not None else (data.get("order_index") or 0)
            data["sort_order"] = ord_idx
            data["order_index"] = ord_idx
            db.daily_tips[data["id"]] = data
            return data

    def update(self, tip_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        with db._lock:
            if tip_id not in db.daily_tips:
                return None
            if "tip_text" in updates or "content" in updates:
                text = updates.get("tip_text") or updates.get("content")
                updates["tip_text"] = text
                updates["content"] = text
            if "sort_order" in updates or "order_index" in updates:
                ord_idx = updates.get("sort_order") if updates.get("sort_order") is not None else updates.get("order_index")
                updates["sort_order"] = ord_idx
                updates["order_index"] = ord_idx
            updates["updated_at"] = datetime.now(timezone.utc)
            db.daily_tips[tip_id].update(updates)
            return db.daily_tips[tip_id]

    def delete(self, tip_id: str) -> bool:
        with db._lock:
            if tip_id in db.daily_tips:
                del db.daily_tips[tip_id]
                return True
            return False

daily_tip_repo = DailyTipRepository()
