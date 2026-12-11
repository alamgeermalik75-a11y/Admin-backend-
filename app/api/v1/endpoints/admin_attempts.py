from fastapi import APIRouter, Depends, Query
from typing import Dict, Any, Optional
from datetime import datetime
import math
from app.schemas.attempt import (
    AttemptResponse, AttemptListResponse,
    ProgressEventResponse, ProgressEventListResponse
)
from app.repositories.attempt_repository import attempt_repo
from app.core.exceptions import NotFoundException
from app.core.dependencies import get_current_admin

router = APIRouter(tags=["Admin Practice Attempts & Events"])

@router.get("/attempts", response_model=AttemptListResponse, summary="List & Filter Practice Attempts (Read Only)")
def list_attempts(
    patient_uid: Optional[str] = Query(None, description="Filter by patient UID"),
    alphabet_name: Optional[str] = Query(None, description="Filter by alphabet (e.g. alif, bay)"),
    category: Optional[str] = Query(None, description="Filter by category (Words, Sentences, etc.)"),
    passed: Optional[bool] = Query(None, description="Filter passed attempts (score >= 70)"),
    min_score: Optional[float] = Query(None, ge=0, le=100),
    max_score: Optional[float] = Query(None, ge=0, le=100),
    start_date: Optional[datetime] = Query(None),
    end_date: Optional[datetime] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    items, total = attempt_repo.list_attempts(
        patient_uid=patient_uid,
        alphabet_name=alphabet_name,
        category=category,
        passed=passed,
        min_score=min_score,
        max_score=max_score,
        start_date=start_date,
        end_date=end_date,
        page=page,
        limit=limit
    )
    total_pages = math.ceil(total / limit) if total > 0 else 1
    return AttemptListResponse(
        items=[AttemptResponse(**a) for a in items],
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages
    )

@router.get("/attempts/{id}", response_model=AttemptResponse, summary="Get Attempt Details (Read Only)")
def get_attempt(id: str, current_admin: Dict[str, Any] = Depends(get_current_admin)):
    att = attempt_repo.get_by_id(id)
    if not att:
        raise NotFoundException("Attempt", id)
    return AttemptResponse(**att)

@router.get("/patients/{patient_uid}/attempts", response_model=AttemptListResponse, summary="Get Patient Attempts (Read Only)")
def get_patient_attempts(
    patient_uid: str,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    items, total = attempt_repo.list_attempts(patient_uid=patient_uid, page=page, limit=limit)
    total_pages = math.ceil(total / limit) if total > 0 else 1
    return AttemptListResponse(
        items=[AttemptResponse(**a) for a in items],
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages
    )

@router.get("/progress-events", response_model=ProgressEventListResponse, summary="List Progress Events (Read Only)")
def list_progress_events(
    patient_uid: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_admin: Dict[str, Any] = Depends(get_current_admin)
):
    items, total = attempt_repo.list_progress_events(patient_uid=patient_uid, page=page, limit=limit)
    total_pages = math.ceil(total / limit) if total > 0 else 1
    return ProgressEventListResponse(
        items=[ProgressEventResponse(**e) for e in items],
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages
    )

@router.get("/progress-events/{id}", response_model=ProgressEventResponse, summary="Get Progress Event Details (Read Only)")
def get_progress_event(id: str, current_admin: Dict[str, Any] = Depends(get_current_admin)):
    ev = attempt_repo.get_progress_event_by_id(id)
    if not ev:
        raise NotFoundException("Progress Event", id)
    return ProgressEventResponse(**ev)
