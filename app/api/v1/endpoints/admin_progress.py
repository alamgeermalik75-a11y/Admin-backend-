from fastapi import APIRouter, Depends, Request
from typing import Dict, Any
from app.schemas.progress import ProgressSummaryResponse, ProgressPeriodResponse, ProgressCorrectionRequest
from app.services.progress_service import progress_service
from app.core.dependencies import get_current_admin, require_super_admin

router = APIRouter(prefix="/patients", tags=["Admin Patient Progress"])

@router.get("/{patient_uid}/progress", response_model=ProgressSummaryResponse, summary="Get Patient Progress Summary")
def get_progress_summary(
    patient_uid: str,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    return progress_service.get_progress_summary(patient_uid)

@router.get("/{patient_uid}/progress/daily", response_model=ProgressPeriodResponse, summary="Get Daily Progress Metrics")
def get_daily_progress(
    patient_uid: str,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    return progress_service.get_period_progress(patient_uid, "daily")

@router.get("/{patient_uid}/progress/weekly", response_model=ProgressPeriodResponse, summary="Get Weekly Progress Metrics")
def get_weekly_progress(
    patient_uid: str,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    return progress_service.get_period_progress(patient_uid, "weekly")

@router.get("/{patient_uid}/progress/monthly", response_model=ProgressPeriodResponse, summary="Get Monthly Progress Metrics")
def get_monthly_progress(
    patient_uid: str,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    return progress_service.get_period_progress(patient_uid, "monthly")

@router.post("/{patient_uid}/progress/correction", summary="Apply Controlled Progress Correction (Super Admin Only)")
def apply_progress_correction(
    patient_uid: str,
    request_data: ProgressCorrectionRequest,
    request: Request,
    current_super_admin: Dict[str, Any] = Depends(require_super_admin)
):
    """
    Elevated administrative correction action.
    Requires Super Admin role, mandatory explanation reason, and creates an immutable audit trail.
    """
    ip_address = request.client.host if request.client else None
    return progress_service.apply_progress_correction(
        patient_uid=patient_uid,
        request=request_data,
        current_admin=current_super_admin,
        ip_address=ip_address
    )
