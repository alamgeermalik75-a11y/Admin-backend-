import smtplib
import socket
import logging
import threading
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formataddr
from typing import Optional
from app.core.config import settings

logger = logging.getLogger("speecheasy.email")

class EmailService:
    """
    SMTP Email Dispatcher utilizing Google Gmail SMTP and App Password.
    Dispatches:
    1. Admin Onboarding Invitations
    2. 6-Digit Email OTP Verification Codes
    3. Password Reset Notifications
    """

    def __init__(self):
        self._local = threading.local()

    @property
    def last_error(self) -> str:
        """Why the last send on this thread failed (no secrets), or "" if it succeeded."""
        return getattr(self._local, "error", "")

    @staticmethod
    def _describe_failure(ex: Exception) -> str:
        """Turns an SMTP/network exception into a short, secret-free explanation for the admin."""
        host = f"{settings.SMTP_HOST}:{settings.SMTP_PORT}"
        if isinstance(ex, smtplib.SMTPAuthenticationError):
            return f"the email server rejected the sign-in (SMTP {ex.smtp_code}). Check SMTP_USER and SMTP_PASSWORD (a Gmail App Password)."
        if isinstance(ex, smtplib.SMTPRecipientsRefused):
            codes = ", ".join(f"SMTP {code}" for code, _ in ex.recipients.values())
            return f"the email server refused the recipient address ({codes})."
        if isinstance(ex, smtplib.SMTPSenderRefused):
            return f"the email server refused the sender address (SMTP {ex.smtp_code}). Check SMTP_FROM_EMAIL."
        if isinstance(ex, smtplib.SMTPResponseException):
            return f"the email server returned an error (SMTP {ex.smtp_code})."
        if isinstance(ex, smtplib.SMTPException):  # SMTPException is an OSError subclass: check it first
            return f"the email server ended the session ({type(ex).__name__})."
        if isinstance(ex, (socket.timeout, TimeoutError, ConnectionError, OSError)):
            return (f"the email server {host} could not be reached ({type(ex).__name__}). "
                    "Hosts such as Render's free plan block outbound SMTP ports 25, 465 and 587.")
        return f"sending failed ({type(ex).__name__})."

    def _get_cleaned_password(self) -> str:
        return (settings.SMTP_PASSWORD or "").replace(" ", "").strip()

    def _send_smtp_email(self, to_email: str, subject: str, html_body: str, plain_text: str) -> bool:
        user = (settings.SMTP_USER or "").strip()
        pwd = self._get_cleaned_password()
        from_email = (settings.SMTP_FROM_EMAIL or user or "portal@speakeasy.internal").strip()
        from_name = settings.SMTP_FROM_NAME or "SpeechEasy Admin Portal"

        self._local.error = ""
        # If user is configured, attempt real SMTP transmission
        if user and pwd:
            try:
                msg = MIMEMultipart("alternative")
                msg["Subject"] = subject
                msg["From"] = formataddr((from_name, from_email))
                msg["To"] = to_email

                part1 = MIMEText(plain_text, "plain", "utf-8")
                part2 = MIMEText(html_body, "html", "utf-8")
                msg.attach(part1)
                msg.attach(part2)

                logger.info(f"Connecting to SMTP server {settings.SMTP_HOST}:{settings.SMTP_PORT} to send email to {to_email}...")
                with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=12) as server:
                    if settings.SMTP_USE_TLS:
                        server.starttls()
                    server.login(user, pwd)
                    refused = server.sendmail(from_email, [to_email], msg.as_string())
                if refused:
                    raise smtplib.SMTPRecipientsRefused(refused)

                # The SMTP server accepted the message for delivery; inbox delivery itself is not confirmed by SMTP.
                logger.info(f"[EMAIL ACCEPTED] SMTP server {settings.SMTP_HOST} accepted '{subject}' for '{to_email}'")
                return True
            except Exception as ex:
                self._local.error = self._describe_failure(ex)
                logger.error(f"[EMAIL SEND ERROR] '{subject}' to '{to_email}' via {settings.SMTP_HOST}:{settings.SMTP_PORT}: "
                             f"{type(ex).__name__}: {self._local.error}")
                return False
        if settings.is_production:
            # Production must never report an email as sent when nothing was sent.
            self._local.error = "email sending is not configured on the server (SMTP_USER / SMTP_PASSWORD are not set)."
            logger.error(f"[EMAIL SEND ERROR] '{subject}' to '{to_email}': {self._local.error}")
            return False
        # Development only: simulated dispatch while SMTP is not configured
        logger.info(f"[EMAIL SIMULATION] SMTP_USER not set. Simulated '{subject}' to '{to_email}'.")
        return True

    def send_invitation_email(self, to_email: str, full_name: str, invite_url: str, role: str) -> bool:
        role_label = "Super Administrator" if role == "super_admin" else "Clinical Administrator"
        subject = f"You're Invited to Join SpeechEasy as a {role_label}"

        # If invite_url doesn't have the full domain, prefix with FRONTEND_URL
        if invite_url.startswith("/"):
            invite_link = f"{settings.FRONTEND_URL.rstrip('/')}{invite_url}"
        elif "token=" in invite_url and not invite_url.startswith("http"):
            invite_link = f"{settings.FRONTEND_URL.rstrip('/')}/admin/signup?token={invite_url}"
        else:
            invite_link = invite_url

        plain_text = f"""
Hello {full_name},

You have been invited by a Super Administrator to join the SpeechEasy Admin Portal as a {role_label}.

To accept this invitation and activate your account, please visit the link below:
{invite_link}

IMPORTANT:
- This invitation is exclusively locked to {to_email}.
- This link is valid for 24 hours only.
- You will be asked to verify your identity with a 6-digit email OTP.

If you were not expecting this invitation, please contact your administrative team.

Best regards,
SpeechEasy Administration Team
"""

        html_body = f"""
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #0F1D17; color: #F6F0E4; margin: 0; padding: 30px 15px; }}
    .container {{ max-width: 560px; margin: 0 auto; background: #142820; border: 1px solid rgba(200, 169, 110, 0.25); border-radius: 14px; padding: 35px 30px; box-shadow: 0 10px 30px rgba(0,0,0,0.5); }}
    .brand {{ text-align: center; margin-bottom: 25px; }}
    .brand-name {{ font-size: 24px; font-weight: 800; color: #FFFFFF; letter-spacing: -0.5px; }}
    .brand-gold {{ color: #C8A96E; }}
    .badge {{ display: inline-block; background: rgba(200, 169, 110, 0.15); border: 1px solid #C8A96E; color: #C8A96E; font-size: 11px; font-weight: 700; text-transform: uppercase; padding: 4px 10px; border-radius: 6px; letter-spacing: 1px; }}
    h1 {{ font-size: 20px; color: #F6F0E4; margin: 15px 0 10px 0; text-align: center; }}
    p {{ font-size: 14px; line-height: 1.6; color: #C5D5C8; margin: 12px 0; }}
    .btn-container {{ text-align: center; margin: 30px 0; }}
    .btn {{ display: inline-block; background: linear-gradient(135deg, #C8A96E 0%, #A68748 100%); color: #0F1D17 !important; font-weight: 700; font-size: 15px; text-decoration: none; padding: 14px 30px; border-radius: 8px; box-shadow: 0 4px 12px rgba(200,169,110,0.3); }}
    .footer {{ border-top: 1px solid rgba(200, 169, 110, 0.15); margin-top: 30px; padding-top: 18px; text-align: center; font-size: 12px; color: #718975; }}
    .notice {{ background: rgba(0,0,0,0.25); border-left: 3px solid #C8A96E; padding: 10px 14px; border-radius: 4px; font-size: 12px; color: #9DB4A0; margin: 20px 0; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="brand">
      <span class="badge">CONFIDENTIAL INVITATION</span>
      <div class="brand-name" style="margin-top: 10px;">
        Speech<span class="brand-gold">Easy</span> Admin
      </div>
    </div>

    <h1>Welcome to SpeechEasy, {full_name}</h1>
    <p>You have been officially invited by a Super Administrator to join the clinical administrative team as a <strong>{role_label}</strong>.</p>
    
    <p>To finalize your onboarding and activate your administrative access, please click the secure link below to set up your account credentials:</p>

    <div class="btn-container">
      <a href="{invite_link}" class="btn" target="_blank">Accept Invitation & Activate Account →</a>
    </div>

    <div class="notice">
      <strong>Security Notice:</strong>
      <br>• This invitation link is valid for <strong>24 hours</strong>.
      <br>• The link is strictly locked to <code>{to_email}</code>.
      <br>• You will verify your email with a 6-digit OTP code during registration.
    </div>

    <p style="font-size: 12px; color: #718975;">If button does not work, copy and paste this URL into your browser:<br><code style="color: #C8A96E; word-break: break-all;">{invite_link}</code></p>

    <div class="footer">
      © SpeechEasy Clinical Infrastructure. All rights reserved.
    </div>
  </div>
</body>
</html>
"""
        return self._send_smtp_email(to_email, subject, html_body, plain_text)

    def send_signup_otp_email(self, to_email: str, full_name: str, otp_code: str) -> bool:
        subject = f"Your SpeechEasy Verification Code: {otp_code}"

        plain_text = f"""
Hello {full_name},

Your SpeechEasy security verification code is:

{otp_code}

This code will expire in 10 minutes.

Please enter this 6-digit code on the Admin Signup screen to complete your account activation.

If you did not request this verification code, please ignore this email.

Best regards,
SpeechEasy Security
"""

        html_body = f"""
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #0F1D17; color: #F6F0E4; margin: 0; padding: 30px 15px; }}
    .container {{ max-width: 520px; margin: 0 auto; background: #142820; border: 1px solid rgba(200, 169, 110, 0.25); border-radius: 14px; padding: 35px 30px; box-shadow: 0 10px 30px rgba(0,0,0,0.5); text-align: center; }}
    .brand-name {{ font-size: 22px; font-weight: 800; color: #FFFFFF; }}
    .brand-gold {{ color: #C8A96E; }}
    h1 {{ font-size: 18px; color: #F6F0E4; margin: 20px 0 8px 0; }}
    p {{ font-size: 14px; line-height: 1.5; color: #C5D5C8; margin: 10px 0; }}
    .otp-box {{ background: #0B1712; border: 2px solid #C8A96E; border-radius: 10px; padding: 18px 24px; margin: 25px auto; display: inline-block; letter-spacing: 0.35em; font-size: 32px; font-weight: 800; color: #C8A96E; text-shadow: 0 0 10px rgba(200,169,110,0.4); }}
    .expiry {{ font-size: 13px; color: #9DB4A0; font-weight: 600; margin-top: 5px; }}
    .footer {{ border-top: 1px solid rgba(200, 169, 110, 0.15); margin-top: 30px; padding-top: 16px; font-size: 11px; color: #718975; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="brand-name">
      Speech<span class="brand-gold">Easy</span>
    </div>

    <h1>Administrative Verification Code</h1>
    <p>Hello {full_name}, use the one-time code below to verify your email address and activate your administrative account:</p>

    <div>
      <div class="otp-box">{otp_code}</div>
    </div>

    <div class="expiry">⏱ Valid for <strong>10 minutes</strong> (Maximum 5 attempts)</div>

    <p style="font-size: 12px; color: #718975; margin-top: 20px;">
      Do not share this code with anyone. SpeechEasy staff will never ask for your verification code.
    </p>

    <div class="footer">
      © SpeechEasy Clinical Infrastructure · Automated Security Dispatch
    </div>
  </div>
</body>
</html>
"""
        return self._send_smtp_email(to_email, subject, html_body, plain_text)

    def send_password_reset_email(self, to_email: str, reset_url: str) -> bool:
        subject = "Reset Your SpeechEasy Admin Password"

        if reset_url.startswith("/"):
            reset_link = f"{settings.FRONTEND_URL.rstrip('/')}{reset_url}"
        elif "token=" in reset_url and not reset_url.startswith("http"):
            reset_link = f"{settings.FRONTEND_URL.rstrip('/')}/auth?reset_token={reset_url}"
        else:
            reset_link = reset_url

        plain_text = f"""
Hello,

A request was made to reset the password for your SpeechEasy administrative account.

Please visit the link below to set a new password:
{reset_link}

This link will expire in 60 minutes.

If you did not request a password reset, please disregard this email or notify your Super Administrator immediately.

Best regards,
SpeechEasy Security
"""

        html_body = f"""
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #0F1D17; color: #F6F0E4; margin: 0; padding: 30px 15px; }}
    .container {{ max-width: 520px; margin: 0 auto; background: #142820; border: 1px solid rgba(200, 169, 110, 0.25); border-radius: 14px; padding: 35px 30px; box-shadow: 0 10px 30px rgba(0,0,0,0.5); }}
    .brand-name {{ font-size: 22px; font-weight: 800; color: #FFFFFF; text-align: center; }}
    .brand-gold {{ color: #C8A96E; }}
    h1 {{ font-size: 18px; color: #F6F0E4; margin: 20px 0 10px 0; text-align: center; }}
    p {{ font-size: 14px; line-height: 1.6; color: #C5D5C8; margin: 12px 0; }}
    .btn-container {{ text-align: center; margin: 25px 0; }}
    .btn {{ display: inline-block; background: linear-gradient(135deg, #C8A96E 0%, #A68748 100%); color: #0F1D17 !important; font-weight: 700; font-size: 14px; text-decoration: none; padding: 12px 28px; border-radius: 8px; }}
    .footer {{ border-top: 1px solid rgba(200, 169, 110, 0.15); margin-top: 30px; padding-top: 16px; text-align: center; font-size: 11px; color: #718975; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="brand-name">
      Speech<span class="brand-gold">Easy</span> Admin
    </div>

    <h1>Password Reset Request</h1>
    <p>We received a request to reset the password for your SpeechEasy administrator account associated with <code>{to_email}</code>.</p>
    
    <div class="btn-container">
      <a href="{reset_link}" class="btn" target="_blank">Reset Password →</a>
    </div>

    <p style="font-size: 12px; color: #9DB4A0;">This link is valid for 60 minutes. If you did not make this request, your account is safe and you can disregard this email.</p>

    <div class="footer">
      © SpeechEasy Clinical Infrastructure
    </div>
  </div>
</body>
</html>
"""
        return self._send_smtp_email(to_email, subject, html_body, plain_text)

    def send_password_reset_otp_email(self, to_email: str, full_name: str, otp_code: str) -> bool:
        subject = f"Your SpeechEasy Password Reset Code: {otp_code}"

        plain_text = f"""
Hello {full_name},

We received a request to reset your SpeechEasy password.

Your 6-digit verification code is:
{otp_code}

This code will expire in 10 minutes.

Enter this verification code on the password recovery screen to proceed with setting a new password.

If you did not request this password reset, please ignore this email or notify your Super Administrator immediately.

Best regards,
SpeechEasy Security Team
"""

        html_body = f"""
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #0F1D17; color: #F6F0E4; margin: 0; padding: 30px 15px; }}
    .container {{ max-width: 520px; margin: 0 auto; background: #142820; border: 1px solid rgba(200, 169, 110, 0.25); border-radius: 14px; padding: 35px 30px; box-shadow: 0 10px 30px rgba(0,0,0,0.5); text-align: center; }}
    .brand-name {{ font-size: 22px; font-weight: 800; color: #FFFFFF; }}
    .brand-gold {{ color: #C8A96E; }}
    h1 {{ font-size: 18px; color: #F6F0E4; margin: 20px 0 8px 0; }}
    p {{ font-size: 14px; line-height: 1.5; color: #C5D5C8; margin: 10px 0; }}
    .otp-box {{ background: #0B1712; border: 2px solid #C8A96E; border-radius: 10px; padding: 18px 24px; margin: 25px auto; display: inline-block; letter-spacing: 0.35em; font-size: 32px; font-weight: 800; color: #C8A96E; text-shadow: 0 0 10px rgba(200,169,110,0.4); }}
    .expiry {{ font-size: 13px; color: #9DB4A0; font-weight: 600; margin-top: 5px; }}
    .footer {{ border-top: 1px solid rgba(200, 169, 110, 0.15); margin-top: 30px; padding-top: 16px; font-size: 11px; color: #718975; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="brand-name">
      Speech<span class="brand-gold">Easy</span>
    </div>

    <h1>Password Reset Verification</h1>
    <p>Hello {full_name}, use the one-time code below to verify your identity and reset your account password:</p>

    <div>
      <div class="otp-box">{otp_code}</div>
    </div>

    <div class="expiry">⏱ Valid for <strong>10 minutes</strong></div>

    <p style="font-size: 12px; color: #718975; margin-top: 20px;">
      If you did not make this request, please disregard this email or inform your Super Administrator.
    </p>

    <div class="footer">
      © SpeechEasy Clinical Infrastructure · Automated Security Dispatch
    </div>
  </div>
</body>
</html>
"""
        return self._send_smtp_email(to_email, subject, html_body, plain_text)

email_service = EmailService()
