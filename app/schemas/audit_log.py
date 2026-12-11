from pydantic import BaseModel
from typing import Optional, Dict, Any, List
from datetime import datetime

class AuditLogResponse(BaseModel):
    id: str
    admin_id: Optional[str] = None
    admin_email: Optional[str] = "system@speakeasy.internal"
    admin_name: Optional[str] = "Administrator"
    action: str
    entity_type: str
    entity_id: Optional[str] = None
    description: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    details: Optional[Dict[str, Any]] = None
    reason: Optional[str] = None
    ip_address: Optional[str] = "127.0.0.1"
    created_at: datetime

class AuditLogListResponse(BaseModel):
    items: List[AuditLogResponse]
    total: int
    page: int
    limit: int
    total_pages: int
