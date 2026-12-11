from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from enum import Enum

class CurriculumCategory(str, Enum):
    WORDS = "Words"
    SENTENCES = "Sentences"
    FILL_BLANKS = "Fill Blanks"
    POEMS = "Poems"
    STORY = "Story"

class CurriculumBase(BaseModel):
    alphabet_name: str = Field(..., min_length=1, max_length=50)
    level_key: str = Field(..., min_length=1, max_length=50)  # e.g., "level_1", "easy", etc.
    category: str = Field(...)
    title: str = Field(..., min_length=1, max_length=200)
    urdu_text: str = Field(..., min_length=1)
    roman_text: Optional[str] = None
    english_translation: Optional[str] = None
    audio_url: Optional[str] = None
    image_url: Optional[str] = None
    order_index: int = 0
    is_active: bool = True

class CurriculumCreateRequest(CurriculumBase):
    item_id: Optional[str] = None

class CurriculumUpdateRequest(BaseModel):
    alphabet_name: Optional[str] = None
    level_key: Optional[str] = None
    category: Optional[str] = None
    title: Optional[str] = None
    urdu_text: Optional[str] = None
    roman_text: Optional[str] = None
    english_translation: Optional[str] = None
    audio_url: Optional[str] = None
    image_url: Optional[str] = None
    order_index: Optional[int] = None
    is_active: Optional[bool] = None

class CurriculumItemResponse(CurriculumBase):
    item_id: str
    created_at: datetime
    updated_at: Optional[datetime] = None

class CurriculumListResponse(BaseModel):
    items: List[CurriculumItemResponse]
    total: int
    page: int
    limit: int
    total_pages: int
