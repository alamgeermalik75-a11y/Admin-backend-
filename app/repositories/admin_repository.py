from typing import Optional, List, Dict, Any
from app.db.database import db

class AdminRepository:
    def get_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            for admin in db.admins.values():
                if admin["email"].lower() == email.lower():
                    return admin
            return None

    def get_by_id(self, admin_id: str) -> Optional[Dict[str, Any]]:
        with db._lock:
            return db.admins.get(admin_id)

    def list_admins(self) -> List[Dict[str, Any]]:
        with db._lock:
            return list(db.admins.values())

    def create_admin(self, admin_data: Dict[str, Any]) -> Dict[str, Any]:
        with db._lock:
            db.admins[admin_data["id"]] = admin_data
            return admin_data

    def update_admin(self, admin_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        with db._lock:
            if admin_id not in db.admins:
                return None
            db.admins[admin_id].update(updates)
            return db.admins[admin_id]

    def delete_admin(self, admin_id: str) -> bool:
        with db._lock:
            if admin_id in db.admins:
                del db.admins[admin_id]
                return True
            return False

admin_repo = AdminRepository()
