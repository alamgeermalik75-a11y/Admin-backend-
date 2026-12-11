from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime

class CategoryProgress(BaseModel):
    category: str
    total_items: int
    attempted_items: int
    passed_items: int
    best_score_avg: float
    mastery_percentage: float

class AlphabetProgress(BaseModel):
    alphabet_name: str
    total_items: int
    passed_items: int
    average_score: float
    is_mastered: bool

class ProgressSummaryResponse(BaseModel):
    patient_uid: str
    focus_sound: str
    overall_mastery_percentage: float
    total_attempts: int
    passed_attempts: int
    average_score: float
    categories: List[CategoryProgress]
    alphabets: List[AlphabetProgress]
    last_practice_date: Optional[datetime] = None

class ProgressPeriodItem(BaseModel):
    date_label: str  # e.g. "2026-10-01" or "Week 40"
    attempts_count: int
    passed_count: int
    average_score: float

class ProgressPeriodResponse(BaseModel):
    patient_uid: str
    period_type: str  # "daily", "weekly", "monthly"
    data: List[ProgressPeriodItem]

class ProgressCorrectionRequest(BaseModel):
    alphabet_name: str = Field(..., min_length=1)
    level_key: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1)
    item_id: str = Field(..., min_length=1)
    corrected_score: float = Field(..., ge=0, le=100)
    reason: str = Field(..., min_length=5, max_length=500, description="Mandatory reason for administrative correction")
