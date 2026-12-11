from pydantic import BaseModel, Field, field_validator
from typing import Optional, List, Dict, Any
from datetime import datetime
import re

def validate_pakistan_phone(phone: Optional[str]) -> Optional[str]:
    if not phone:
        return None
    cleaned = re.sub(r"[\s\-\(\)]", "", phone)
    # Pakistan phone formats: +923XXXXXXXXX, 03XXXXXXXXX, 923XXXXXXXXX, 3XXXXXXXXX
    pattern = r"^(?:\+92|92|0)?(3[0-9]{9})$"
    match = re.match(pattern, cleaned)
    if not match:
        raise ValueError("Phone number must be a valid Pakistan mobile number (e.g. 03001234567 or +923001234567).")
    # Normalize to standard format +923XXXXXXXXX
    return f"+92{match.group(1)}"

class PatientBase(BaseModel):
    parent_name: str = Field(..., min_length=2, max_length=100)
    child_name: str = Field(..., min_length=2, max_length=100)
    age: int = Field(..., ge=1, le=100)
    phone: str = Field(...)

    @field_validator("phone")
    def check_phone(cls, v: str) -> str:
        res = validate_pakistan_phone(v)
        if not res:
            raise ValueError("Phone cannot be empty")
        return res

class PatientCreateRequest(PatientBase):
    doctor_code: Optional[str] = None
    focus_sound: Optional[str] = "alif"

class PatientUpdateRequest(BaseModel):
    parent_name: Optional[str] = None
    child_name: Optional[str] = None
    age: Optional[int] = Field(None, ge=1, le=100)
    phone: Optional[str] = None
    doctor_code: Optional[str] = None
    focus_sound: Optional[str] = None
    is_active: Optional[bool] = None

    @field_validator("phone")
    def check_phone(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            return validate_pakistan_phone(v)
        return v

class PatientProfileUpdateRequest(BaseModel):
    parent_name: str = Field(..., min_length=2, max_length=100)
    child_name: str = Field(..., min_length=2, max_length=100)
    age: int = Field(..., ge=1, le=100)
    phone: str = Field(...)

    @field_validator("phone")
    def check_phone(cls, v: str) -> str:
        res = validate_pakistan_phone(v)
        if not res:
            raise ValueError("Phone cannot be empty")
        return res

class FocusSoundUpdateRequest(BaseModel):
    focus_sound: str = Field(..., min_length=1, max_length=50, description="Urdu alphabet name (e.g. alif, bay, pay)")

class PatientResponse(BaseModel):
    patient_uid: str
    parent_name: str
    child_name: str
    age: int
    phone: str
    doctor_code: Optional[str] = None
    focus_sound: str = "alif"
    is_active: bool = True
    total_attempts: int = 0
    average_score: float = 0.0
    mastery_percentage: float = 0.0
    created_at: datetime
    updated_at: Optional[datetime] = None
    # Account / profile tracing (users, profiles, patients, focus_sound)
    user_id: Optional[str] = None
    email: Optional[str] = None
    auth_provider: Optional[str] = None
    is_verified: bool = False
    has_account: bool = True
    has_profile: bool = True
    account_status: str = "active"   # active | inactive | pending | deleted
    status_reason: Optional[str] = None
    status_changed_at: Optional[datetime] = None
    age_value: Optional[int] = None  # real age (None when not recorded); "age" stays 0 for compatibility
    doctor_id: Optional[str] = None
    therapist_name: Optional[str] = None
    focus_alphabet: Optional[str] = None
    overall_progress: float = 0.0    # focus_sound.progress as a percentage
    streak_days: int = 0
    last_practice_at: Optional[datetime] = None

class PatientDetailResponse(PatientResponse):
    focus_sounds: List[Dict[str, Any]] = []
    alphabet_progress: List[Dict[str, Any]] = []
    daily_history: List[Dict[str, Any]] = []
    weekly_history: List[Dict[str, Any]] = []
    recent_attempts: List[Dict[str, Any]] = []
    progress_events: List[Dict[str, Any]] = []
    therapist_links: List[Dict[str, Any]] = []
    ratings_given: List[Dict[str, Any]] = []
    patient_requests: List[Dict[str, Any]] = []
    appointments: List[Dict[str, Any]] = []
    notifications_count: int = 0
    removal_snapshot: Optional[Dict[str, Any]] = None

class PatientListResponse(BaseModel):
    items: List[PatientResponse]
    total: int
    page: int
    limit: int
    total_pages: int
