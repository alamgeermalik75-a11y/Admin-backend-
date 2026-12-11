from pydantic import BaseModel, Field
from typing import Optional, List, Any
from datetime import datetime

class NotificationCreateRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    title: Optional[str] = None
    icon: Optional[str] = "📢"
    target_type: str = "all"  # all, patients, therapists, patient, therapist, selected
    patient_uid: Optional[str] = None
    target_uids: Optional[List[str]] = Field(default_factory=list)
    target_patient_uids: Optional[List[str]] = Field(default_factory=list)
    is_read: bool = False

class NotificationUpdateRequest(BaseModel):
    message: Optional[str] = None
    title: Optional[str] = None
    icon: Optional[str] = None
    patient_uid: Optional[str] = None
    is_read: Optional[bool] = None

class NotificationSendRequest(NotificationCreateRequest):
    pass

class NotificationResponse(BaseModel):
    id: str
    patient_uid: Optional[str] = None
    recipient_name: Optional[str] = None
    recipient_type: Optional[str] = None
    icon: Optional[str] = "📢"
    message: str
    title: Optional[str] = None
    is_read: bool = False
    is_sent: bool = True
    sent_by_admin_id: Optional[str] = None
    sent_by_admin_name: Optional[str] = None
    target_type: Optional[str] = "all"
    target_patient_uids: List[str] = Field(default_factory=list)
    recipient_count: int = 1
    created_at: datetime

class NotificationListResponse(BaseModel):
    items: List[NotificationResponse]
    total: int
    page: int
    limit: int

