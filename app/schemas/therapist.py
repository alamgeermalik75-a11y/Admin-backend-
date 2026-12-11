from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List, Dict, Any
from datetime import datetime

class TherapistBase(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr
    phone: Optional[str] = None
    specialization: Optional[str] = None
    qualifications: Optional[str] = None
    clinic_address: Optional[str] = None

class TherapistCreateRequest(TherapistBase):
    pass

class TherapistUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(None, max_length=30)
    # Columns of public.therapists
    qualification: Optional[str] = Field(None, max_length=200)
    license_number: Optional[str] = Field(None, max_length=100)
    years_of_experience: Optional[int] = Field(None, ge=0, le=80)
    languages_spoken: Optional[str] = Field(None, max_length=200)
    consultation_fee: Optional[float] = Field(None, ge=0, le=1000000)
    # Legacy fields without a database column (accepted for compatibility, not stored)
    specialization: Optional[str] = None
    qualifications: Optional[str] = None
    clinic_address: Optional[str] = None
    is_active: Optional[bool] = None

class TherapistActionRequest(BaseModel):
    reason: Optional[str] = Field(None, description="Reason for the administrative action")

class TherapistAssignedPatient(BaseModel):
    link_id: str                          # public.patients.id
    patient_uid: Optional[str] = None     # resolved parent account (users.id / profiles.patient_uid)
    name: str = ""
    age: Optional[int] = None
    phone: Optional[str] = None
    parent_email: Optional[str] = None
    focus_sound: Optional[str] = None
    account_status: Optional[str] = None
    has_app_account: bool = False
    linked_at: Optional[datetime] = None

class TherapistResponse(BaseModel):
    id: str
    full_name: str
    email: str
    phone: Optional[str] = None
    status: str  # pending, approved, rejected; "removed" when the therapist deleted their account in the app
    doctor_code: Optional[str] = None
    specialization: Optional[str] = None
    qualifications: Optional[str] = None
    clinic_address: Optional[str] = None
    is_active: bool = True
    created_at: datetime
    updated_at: Optional[datetime] = None
    # Columns of public.therapists
    qualification: str = ""
    license_number: str = ""
    years_of_experience: int = 0
    languages_spoken: str = ""
    consultation_fee: float = 0.0
    rating: float = 0.0
    email_verified: bool = False
    # Derived / related data
    account_state: str = "active"          # active | removed
    removed_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None  # from admin_activity_logs (therapist:reject)
    total_reviews: int = 0
    assigned_patients_count: int = 0
    assigned_patients: List[TherapistAssignedPatient] = []
    # Only populated by GET /therapists/{id}
    availability: Optional[List[Dict[str, Any]]] = None
    appointment_counts: Optional[Dict[str, int]] = None
    patient_request_counts: Optional[Dict[str, int]] = None

class TherapistListResponse(BaseModel):
    items: List[TherapistResponse]
    total: int
    page: int
    limit: int
    total_pages: int

class TherapistApproveResponse(BaseModel):
    id: str
    status: str = "approved"
    doctor_code: str
    message: str
