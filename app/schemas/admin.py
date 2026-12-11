from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List
from datetime import datetime

class AdminUserResponse(BaseModel):
    id: str
    email: EmailStr
    full_name: str = "Administrator"
    role: str = "admin"  # "admin" or "super_admin"
    is_active: bool = True
    created_at: Optional[datetime] = None
    last_login: Optional[datetime] = None

class AdminUserUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = Field(None, pattern="^(admin|super_admin)$")
    is_active: Optional[bool] = None

class AdminInvitationCreateRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=100)
    role: str = Field("admin", pattern="^(admin|super_admin)$")

class AdminInvitationResponse(BaseModel):
    id: str
    email: EmailStr
    full_name: str
    role: str
    token: str
    status: str  # "pending", "accepted", "revoked", "expired"
    invited_by_admin_id: str
    expires_at: datetime
    created_at: datetime

class AdminAcceptInvitationRequest(BaseModel):
    token: str
    password: str = Field(..., min_length=8, description="Must be at least 8 characters")
    full_name: Optional[str] = None

class AdminListResponse(BaseModel):
    items: List[AdminUserResponse]
    total: int

class AdminInvitationListResponse(BaseModel):
    items: List[AdminInvitationResponse]
    total: int
