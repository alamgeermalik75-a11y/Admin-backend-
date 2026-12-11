from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime

class AttemptResponse(BaseModel):
    id: str
    patient_uid: str
    alphabet_name: str
    level_key: str
    category: str
    item_id: str
    item_text: Optional[str] = None
    score: float
    passed: bool  # Score >= 70
    audio_recording_url: Optional[str] = None
    created_at: datetime

class AttemptListResponse(BaseModel):
    items: List[AttemptResponse]
    total: int
    page: int
    limit: int
    total_pages: int

class ProgressEventResponse(BaseModel):
    id: str
    patient_uid: str
    event_type: str  # e.g., "milestone_achieved", "level_completed", "sound_mastered"
    alphabet_name: Optional[str] = None
    details: Optional[str] = None
    created_at: datetime

class ProgressEventListResponse(BaseModel):
    items: List[ProgressEventResponse]
    total: int
    page: int
    limit: int
    total_pages: int
