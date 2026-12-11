from fastapi import APIRouter, Depends
from typing import Dict, Any
from app.schemas.dashboard import (
    AnalyticsOverviewResponse, AnalyticsPatientsResponse,
    AnalyticsTherapistsResponse, AnalyticsProgressResponse,
    AnalyticsAttemptsResponse
)
from app.services.dashboard_service import dashboard_service
from app.core.dependencies import get_current_admin

router = APIRouter(prefix="/analytics", tags=["Admin Analytics"])

@router.get("/overview", response_model=AnalyticsOverviewResponse, summary="Get Overview Analytics")
def get_analytics_overview(current_admin: Dict[str, Any] = Depends(get_current_admin)):
    return dashboard_service.get_overview_analytics()

@router.get("/patients", response_model=AnalyticsPatientsResponse, summary="Get Patient Analytics")
def get_analytics_patients(current_admin: Dict[str, Any] = Depends(get_current_admin)):
    return dashboard_service.get_patients_analytics()

@router.get("/therapists", response_model=AnalyticsTherapistsResponse, summary="Get Therapist Analytics")
def get_analytics_therapists(current_admin: Dict[str, Any] = Depends(get_current_admin)):
    return dashboard_service.get_therapists_analytics()

@router.get("/progress", response_model=AnalyticsProgressResponse, summary="Get Curriculum & Progress Analytics")
def get_analytics_progress(current_admin: Dict[str, Any] = Depends(get_current_admin)):
    return dashboard_service.get_progress_analytics()

@router.get("/attempts", response_model=AnalyticsAttemptsResponse, summary="Get Practice Attempt Analytics")
def get_analytics_attempts(current_admin: Dict[str, Any] = Depends(get_current_admin)):
    return dashboard_service.get_attempts_analytics()
