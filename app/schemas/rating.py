from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime

class RatingResponse(BaseModel):
    id: str
    doctor_id: Optional[str] = None
    therapist_id: str
    therapist_name: str = "Assigned Therapist"
    doctor_code: Optional[str] = None
    patient_uid: str
    patient_name: str = "Learner"
    rating: int = Field(5, ge=1, le=5)
    rating_value: int = Field(5, ge=1, le=5)
    review_text: Optional[str] = None
    is_moderated: bool = False
    moderation_status: str = "approved"  # "approved", "hidden", "flagged"
    moderation_notes: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

class RatingUpdateRequest(BaseModel):
    rating: Optional[int] = Field(None, ge=1, le=5)
    moderation_status: Optional[str] = Field(None, pattern="^(approved|hidden|flagged)$")
    reason: Optional[str] = None

class RatingModerationRequest(BaseModel):
    moderation_status: str = Field(..., pattern="^(approved|hidden|flagged)$")
    reason: str = Field(..., min_length=2, max_length=500, description="Audit reason for moderation change")

class RatingListResponse(BaseModel):
    items: List[RatingResponse]
    total: int
    page: int
    limit: int
    average_rating: float
