from fastapi import APIRouter, Depends, Query, Request, status
from typing import Dict, Any, Optional
import math
from app.schemas.patient import (
    PatientResponse, PatientListResponse, PatientCreateRequest, PatientDetailResponse,
    PatientUpdateRequest, PatientProfileUpdateRequest, FocusSoundUpdateRequest
)
from app.schemas.therapist import TherapistActionRequest
from app.services.patient_service import patient_service
from app.core.dependencies import get_current_admin

router = APIRouter(prefix="/patients", tags=["Admin Patients"])

@router.get("", response_model=PatientListResponse, summary="List & Search Patients")
def list_patients(
    search: Optional[str] = Query(None, description="Search by child name, parent name, phone, or UID"),
    doctor_code: Optional[str] = Query(None, description="Filter by assigned Doctor Code (e.g. SPK-1001)"),
    focus_sound: Optional[str] = Query(None, description="Filter by focus alphabet"),
    is_active: Optional[bool] = Query(None, description="Filter active status"),
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    items, total = patient_service.list_patients(
        search=search,
        doctor_code=doctor_code,
        focus_sound=focus_sound,
        is_active=is_active,
        page=page,
        limit=limit
    )
    total_pages = math.ceil(total / limit) if total > 0 else 1
    return PatientListResponse(
        items=[PatientResponse(**p) for p in items],
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages
    )

@router.get("/{patient_uid}", response_model=PatientResponse, summary="Get Patient Record")
def get_patient(patient_uid: str, current_admin: Dict[str, Any] = Depends(get_current_admin)):
    return PatientResponse(**patient_service.get_patient_by_uid(patient_uid))

@router.get("/{patient_uid}/overview", response_model=PatientDetailResponse, summary="Get Complete User Profile")
def get_patient_overview(patient_uid: str, current_admin: Dict[str, Any] = Depends(get_current_admin)):
    """
    Complete profile traced across users, profiles, focus_sound, attempts, progress_events,
    patients (therapist links), ratings, patient_requests, appointments and notifications,
    including daily (14 days) and weekly (8 weeks) practice history.
    """
    return PatientDetailResponse(**patient_service.get_patient_detail(patient_uid))

@router.post("", response_model=PatientResponse, status_code=status.HTTP_201_CREATED, summary="Create Patient Record")
def create_patient(
    request_data: PatientCreateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    created = patient_service.create_patient(request_data, current_admin, ip_address=ip_address)
    return PatientResponse(**created)

@router.patch("/{patient_uid}", response_model=PatientResponse, summary="Update Patient Record")
def update_patient(
    patient_uid: str,
    request_data: PatientUpdateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    updated = patient_service.update_patient(patient_uid, request_data, current_admin, ip_address=ip_address)
    return PatientResponse(**updated)

@router.get("/{patient_uid}/profile", response_model=PatientResponse, summary="Get Editable Patient Profile")
def get_patient_profile(patient_uid: str, current_admin: Dict[str, Any] = Depends(get_current_admin)):
    return PatientResponse(**patient_service.get_patient_by_uid(patient_uid))

@router.patch("/{patient_uid}/profile", response_model=PatientResponse, summary="Update Patient Profile Information")
def update_patient_profile(
    patient_uid: str,
    request_data: PatientProfileUpdateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    updated = patient_service.update_profile(patient_uid, request_data, current_admin, ip_address=ip_address)
    return PatientResponse(**updated)

@router.get("/{patient_uid}/focus-sound", summary="Get Patient's Focus Sound")
def get_focus_sound(patient_uid: str, current_admin: Dict[str, Any] = Depends(get_current_admin)):
    patient = patient_service.get_patient_by_uid(patient_uid)
    return {"patient_uid": patient_uid, "focus_sound": patient.get("focus_sound", "alif")}

@router.patch("/{patient_uid}/focus-sound", response_model=PatientResponse, summary="Update Patient's Focus Sound")
def update_focus_sound(
    patient_uid: str,
    request_data: FocusSoundUpdateRequest,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    updated = patient_service.update_focus_sound(patient_uid, request_data, current_admin, ip_address=ip_address)
    return PatientResponse(**updated)

@router.post("/{patient_uid}/deactivate", response_model=PatientResponse, summary="Deactivate Patient")
def deactivate_patient(
    patient_uid: str,
    request: Request,
    action_data: Optional[TherapistActionRequest] = None,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    reason = action_data.reason if action_data else None
    return PatientResponse(**patient_service.deactivate_patient(patient_uid, current_admin, reason=reason, ip_address=ip_address))

@router.post("/{patient_uid}/restore", response_model=PatientResponse, summary="Restore Patient")
def restore_patient(
    patient_uid: str,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    return PatientResponse(**patient_service.restore_patient(patient_uid, current_admin, ip_address=ip_address))

@router.delete("/{patient_uid}", summary="Delete User Profile (profile + practice data; account disabled)")
def delete_patient(
    patient_uid: str,
    request: Request,
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    ip_address = request.client.host if request.client else None
    return patient_service.delete_patient(patient_uid, current_admin, ip_address=ip_address)
