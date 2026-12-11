from typing import Optional, List, Dict, Any, Tuple
from datetime import datetime, timezone
from app.db.database import db

class CurriculumRepository:
    def list_curriculum(
        self,
        alphabet_name: Optional[str] = None,
        level_key: Optional[str] = None,
        category: Optional[str] = None,
        is_active: Optional[bool] = None,
        page: int = 1,
        limit: int = 20
    ) -> Tuple[List[Dict[str, Any]], int]:
        with db._lock:
            items = list(db.curriculum.values())

            if alphabet_name:
                items = [c for c in items if c.get("alphabet_name", "").lower() == alphabet_name.lower()]

            if level_key:
                items = [c for c in items if c.get("level_key", "").lower() == level_key.lower()]

            if category:
                items = [c for c in items if c.get("category", "").lower() == category.lower()]

            if is_active is not None:
                items = [c for c in items if c.get("is_active") == is_active]

            items.sort(key=lambda x: (x.get("alphabet_name", ""), x.get("order_index", 0)))

            total = len(items)
            start = (page - 1) * limit
            end = start + limit
            return items[start:end], total

    def get_by_id(self, item_id: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            return db.curriculum.get(item_id)

    def create(self, data: Dict[str, Any]) -> Dict[str, Any]:
        with db._lock:
            db.curriculum[data["item_id"]] = data
            return data

    def update(self, item_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        with db._lock:
            if item_id not in db.curriculum:
                return None
            updates["updated_at"] = datetime.now(timezone.utc)
            db.curriculum[item_id].update(updates)
            return db.curriculum[item_id]

    def delete(self, item_id: str) -> bool:
        with db._lock:
            if item_id in db.curriculum:
                del db.curriculum[item_id]
                return True
            return False

curriculum_repo = CurriculumRepository()
