from fastapi import APIRouter, Depends, Query
from typing import Dict, Any, Optional
from datetime import datetime
import math
from app.schemas.audit_log import AuditLogResponse, AuditLogListResponse
from app.repositories.audit_log_repository import audit_log_repo
from app.core.exceptions import NotFoundException
from app.core.dependencies import get_current_admin

router = APIRouter(prefix="/audit-logs", tags=["Admin Audit Logs"])

@router.get("", response_model=AuditLogListResponse, summary="List & Filter Immutable Audit Logs (Read Only)")
def list_audit_logs(
    admin_id: Optional[str] = Query(None, description="Filter by executing administrator ID"),
    action: Optional[str] = Query(None, description="Filter by action keyword (e.g. approve, delete)"),
    entity_type: Optional[str] = Query(None, description="Filter by entity type (therapist, patient, etc.)"),
    entity_id: Optional[str] = Query(None, description="Filter by entity ID"),
    start_date: Optional[datetime] = Query(None),
    end_date: Optional[datetime] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    items, total = audit_log_repo.list_logs(
        admin_id=admin_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        start_date=start_date,
        end_date=end_date,
        page=page,
        limit=limit
    )
    total_pages = math.ceil(total / limit) if total > 0 else 1
    return AuditLogListResponse(
        items=[AuditLogResponse(**l) for l in items],
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages
    )

@router.get("/{id}", response_model=AuditLogResponse, summary="Get Audit Log Entry (Read Only)")
def get_audit_log(id: str, current_admin: Dict[str, Any] = Depends(get_current_admin)):
    log_entry = audit_log_repo.get_by_id(id)
    if not log_entry:
        raise NotFoundException("Audit Log", id)
    return AuditLogResponse(**log_entry)
