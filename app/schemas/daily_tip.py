from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime

class DailyTipBase(BaseModel):
    tip_text: Optional[str] = None
    content: Optional[str] = None
    title: Optional[str] = "Clinical Guidance Tip"
    category: Optional[str] = "General"
    sort_order: int = 0
    order_index: int = 0
    is_active: bool = True

class DailyTipCreateRequest(BaseModel):
    tip_text: Optional[str] = None
    content: Optional[str] = None
    title: Optional[str] = None
    category: Optional[str] = "General"
    sort_order: Optional[int] = 0
    order_index: Optional[int] = 0
    is_active: bool = True

class DailyTipUpdateRequest(BaseModel):
    tip_text: Optional[str] = None
    content: Optional[str] = None
    title: Optional[str] = None
    category: Optional[str] = None
    sort_order: Optional[int] = None
    order_index: Optional[int] = None
    is_active: Optional[bool] = None

class DailyTipResponse(BaseModel):
    id: str
    tip_text: Optional[str] = None
    content: Optional[str] = None
    title: Optional[str] = "Clinical Guidance Tip"
    category: Optional[str] = "General"
    sort_order: int = 0
    order_index: int = 0
    is_active: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

class DailyTipListResponse(BaseModel):
    items: List[DailyTipResponse]
    total: int
