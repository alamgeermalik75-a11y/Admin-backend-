from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime
from app.db.database import db

class NotificationRepository:
    def list_notifications(
        self,
        page: int = 1,
        limit: int = 20
    ) -> Tuple[List[Dict[str, Any]], int]:
        with db._lock:
            items = list(db.notifications.values())
            items.sort(key=lambda x: x.get("created_at", datetime.min), reverse=True)
            total = len(items)
            start = (page - 1) * limit
            end = start + limit
            return items[start:end], total

    def get_by_id(self, notif_id: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            return db.notifications.get(notif_id)

    def create(self, data: Dict[str, Any]) -> Dict[str, Any]:
        with db._lock:
            db.notifications[data["id"]] = data
            return data

    def update(self, notif_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        with db._lock:
            if notif_id not in db.notifications:
                return None
            db.notifications[notif_id].update(updates)
            return db.notifications[notif_id]

    def delete(self, notif_id: str) -> bool:
        with db._lock:
            if notif_id in db.notifications:
                del db.notifications[notif_id]
                return True
            return False

notification_repo = NotificationRepository()
