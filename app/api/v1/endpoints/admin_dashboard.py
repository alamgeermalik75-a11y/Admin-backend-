from fastapi import APIRouter, Depends
from typing import Dict, Any
from app.schemas.dashboard import DashboardResponse
from app.services.dashboard_service import dashboard_service
from app.core.dependencies import get_current_admin

router = APIRouter(prefix="/dashboard", tags=["Admin Dashboard"])

@router.get("", response_model=DashboardResponse, summary="Get Consolidated Admin Dashboard Data")
def get_dashboard(current_admin: Dict[str, Any] = Depends(get_current_admin)):
    """
    Returns aggregated metrics, active counts, recent activities, and chart data for the Blazor Admin Portal.
    """
    return dashboard_service.get_dashboard_data()
