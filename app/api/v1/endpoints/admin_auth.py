from fastapi import APIRouter, Depends, Request, Query
from typing import Dict, Any
from app.schemas.admin_auth import (
    AdminLoginRequest, AdminAuthResponse, AdminProfileResponse,
    AdminForgotPasswordRequest, AdminVerifyForgotOtpRequest,
    AdminResendForgotOtpRequest, AdminResetPasswordRequest,
    AdminValidateInvitationResponse, AdminSignupRequestOtpRequest,
    AdminSignupRequestOtpResponse,
    AdminSignupVerifyOtpRequest, AdminSignupResendOtpRequest,
    AdminSignupResponse
)
from app.services.admin_auth_service import admin_auth_service
from app.core.dependencies import get_current_admin

router = APIRouter(prefix="/auth", tags=["Admin Authentication"])

@router.post("/login", response_model=AdminAuthResponse, summary="Administrator Sign In")
def login(request_data: AdminLoginRequest, request: Request):
    """
    Authenticates an administrator and returns a JWT access token with role claims.
    """
    ip_address = request.client.host if request.client else None
    return admin_auth_service.login(request_data, ip_address=ip_address)

from pydantic import BaseModel

class AdminGoogleLoginRequest(BaseModel):
    id_token: str

@router.post("/google", response_model=AdminAuthResponse, summary="Administrator Google Sign In (Login Only)")
def google_login(request_data: AdminGoogleLoginRequest, request: Request):
    """
    Google Login ONLY (no signup). Authenticates an existing, active Admin or Super Admin.
    """
    ip_address = request.client.host if request.client else None
    return admin_auth_service.google_login(request_data.id_token, ip_address=ip_address)

@router.get("/me", response_model=AdminProfileResponse, summary="Get Current Admin Profile")
def get_me(current_admin: Dict[str, Any] = Depends(get_current_admin)):
    """
    Returns the authenticated administrator's profile information.
    """
    return AdminProfileResponse(
        id=current_admin["id"],
        email=current_admin["email"],
        full_name=current_admin.get("full_name", "Admin"),
        role=current_admin["role"],
        is_active=True
    )

@router.get("/validate-invitation", response_model=AdminValidateInvitationResponse, summary="Validate Admin Invitation Token")
def validate_invitation(token: str = Query(..., description="Raw invitation token")):
    """
    Validates that an invitation exists, has not expired (24h), has not been revoked, and has not been used.
    Returns prefilled, locked registration fields.
    """
    return admin_auth_service.validate_invitation(token)

@router.post("/signup/request-otp", response_model=AdminSignupRequestOtpResponse, summary="Request Email OTP for Admin Signup")
def signup_request_otp(request_data: AdminSignupRequestOtpRequest, request: Request):
    """
    Step 1 of Admin Onboarding: Validates invitation and sends a secure 6-digit OTP to the invited email.
    """
    ip_address = request.client.host if request.client else None
    res = admin_auth_service.signup_request_otp(
        token=request_data.token,
        email=request_data.email,
        full_name=request_data.full_name,
        password=request_data.password,
        ip_address=ip_address
    )
    return AdminSignupRequestOtpResponse(**res)

@router.post("/signup/verify-otp", response_model=AdminSignupResponse, summary="Verify OTP and Complete Admin Signup")
def signup_verify_otp(request_data: AdminSignupVerifyOtpRequest, request: Request):
    """
    Step 2 of Admin Onboarding: Verifies the 6-digit OTP code, activates the account, and marks the invitation as used.
    """
    ip_address = request.client.host if request.client else None
    res = admin_auth_service.signup_verify_otp(
        token=request_data.token,
        email=request_data.email,
        otp=request_data.otp,
        ip_address=ip_address
    )
    return AdminSignupResponse(**res)

@router.post("/signup/resend-otp", response_model=AdminSignupResponse, summary="Resend Signup OTP")
def signup_resend_otp(request_data: AdminSignupResendOtpRequest, request: Request):
    """
    Resends a new 6-digit OTP code if within expiry and after cooldown.
    """
    ip_address = request.client.host if request.client else None
    res = admin_auth_service.signup_resend_otp(
        token=request_data.token,
        email=request_data.email,
        ip_address=ip_address
    )
    return AdminSignupResponse(**res, message=res.get("message", "OTP resent"), email=request_data.email)

@router.post("/forgot-password", summary="Request Password Reset")
def forgot_password(request_data: AdminForgotPasswordRequest, request: Request):
    ip_address = request.client.host if request.client else None
    return admin_auth_service.forgot_password(request_data.email, ip_address=ip_address)

@router.post("/verify-forgot-otp", summary="Verify Password Reset OTP")
def verify_forgot_otp(request_data: AdminVerifyForgotOtpRequest, request: Request):
    ip_address = request.client.host if request.client else None
    return admin_auth_service.verify_forgot_otp(request_data.email, request_data.otp, ip_address=ip_address)

@router.post("/resend-forgot-otp", summary="Resend Password Reset OTP")
def resend_forgot_otp(request_data: AdminResendForgotOtpRequest, request: Request):
    ip_address = request.client.host if request.client else None
    return admin_auth_service.resend_forgot_otp(request_data.email, ip_address=ip_address)

@router.post("/reset-password", summary="Reset Administrator Password")
def reset_password(request_data: AdminResetPasswordRequest, request: Request):
    ip_address = request.client.host if request.client else None
    pwd = request_data.new_password or request_data.password or ""
    return admin_auth_service.reset_password(
        token=request_data.token,
        new_password=pwd,
        email=request_data.email,
        ip_address=ip_address
    )

