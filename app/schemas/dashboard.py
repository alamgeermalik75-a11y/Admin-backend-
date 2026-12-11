from pydantic import BaseModel
from typing import List, Dict, Any, Optional
from datetime import datetime

class DashboardStatistics(BaseModel):
    total_patients: int
    active_patients: int
    total_therapists: int
    approved_therapists: int
    pending_therapists: int
    total_attempts: int
    passed_attempts: int
    average_mastery: float
    active_admins: int

class RecentActivityItem(BaseModel):
    id: str
    action: str
    admin_name: str
    entity_type: str
    entity_id: str
    description: str
    timestamp: datetime

class DashboardResponse(BaseModel):
    statistics: DashboardStatistics
    recent_activities: List[RecentActivityItem]
    therapist_statistics: Dict[str, Any]
    patient_statistics: Dict[str, Any]
    progress_statistics: Dict[str, Any]
    charts: Dict[str, Any]

class AnalyticsOverviewResponse(BaseModel):
    total_practice_sessions: int
    total_audio_attempts: int
    overall_accuracy_rate: float
    active_learners_30d: int
    growth_rate_percentage: float
    retention_rate_percentage: float

class AnalyticsPatientsResponse(BaseModel):
    age_distribution: Dict[str, int]
    sound_mastery_breakdown: Dict[str, float]
    activity_by_day_of_week: Dict[str, int]
    average_session_duration_minutes: float

class AnalyticsTherapistsResponse(BaseModel):
    total_registered: int
    approval_rate_percentage: float
    average_assigned_patients: float
    top_specializations: Dict[str, int]

class AnalyticsProgressResponse(BaseModel):
    category_averages: Dict[str, float]
    difficulty_levels_pass_rate: Dict[str, float]
    most_practiced_alphabets: List[Dict[str, Any]]
    most_challenging_alphabets: List[Dict[str, Any]]

class AnalyticsAttemptsResponse(BaseModel):
    total_attempts_by_day: List[Dict[str, Any]]
    pass_vs_fail_ratio: Dict[str, int]
    average_score_trend: List[Dict[str, Any]]
