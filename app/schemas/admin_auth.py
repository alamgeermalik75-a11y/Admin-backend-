from pydantic import BaseModel, EmailStr, Field
from typing import Optional
from datetime import datetime

class AdminLoginRequest(BaseModel):
    identifier: str = Field(..., description="Admin email or username")
    password: str = Field(..., min_length=6, description="Admin password")
    remember_me: bool = False

class AdminProfileResponse(BaseModel):
    id: str
    email: EmailStr
    full_name: str
    role: str
    is_active: bool
    created_at: Optional[datetime] = None

class AdminAuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    admin: AdminProfileResponse

class AdminForgotPasswordRequest(BaseModel):
    email: EmailStr

class AdminVerifyForgotOtpRequest(BaseModel):
    email: EmailStr
    otp: str = Field(..., min_length=4, max_length=6, description="Verification code")

class AdminResendForgotOtpRequest(BaseModel):
    email: EmailStr

class AdminResetPasswordRequest(BaseModel):
    email: Optional[EmailStr] = None
    token: Optional[str] = ""
    new_password: str = Field(..., min_length=6)
    password: Optional[str] = None


class AdminValidateInvitationResponse(BaseModel):
    valid: bool
    email: EmailStr
    full_name: str
    role: str
    expires_at: datetime
    message: Optional[str] = None

class AdminSignupRequestOtpRequest(BaseModel):
    token: str = Field(..., description="Invitation raw token")
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=8, description="Password must be at least 8 characters")

class AdminSignupVerifyOtpRequest(BaseModel):
    token: str = Field(..., description="Invitation raw token")
    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6, description="6-digit verification code")

class AdminSignupResendOtpRequest(BaseModel):
    token: str = Field(..., description="Invitation raw token")
    email: EmailStr

class AdminSignupRequestOtpResponse(BaseModel):
    success: bool
    message: str
    email: EmailStr
    role: Optional[str] = None
    debug_otp: Optional[str] = None

class AdminSignupResponse(BaseModel):
    success: bool
    message: str
    email: EmailStr
    role: Optional[str] = None
