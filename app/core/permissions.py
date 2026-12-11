from enum import Enum
from typing import List

class UserRole(str, Enum):
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    THERAPIST = "therapist"
    PATIENT = "patient"

class AdminPermission(str, Enum):
    # Therapist Management
    THERAPIST_READ = "therapist:read"
    THERAPIST_WRITE = "therapist:write"
    THERAPIST_APPROVE = "therapist:approve"
    THERAPIST_DELETE = "therapist:delete"

    # Patient Management
    PATIENT_READ = "patient:read"
    PATIENT_WRITE = "patient:write"
    PATIENT_DELETE = "patient:delete"

    # Progress & Attempts
    PROGRESS_READ = "progress:read"
    PROGRESS_CORRECTION = "progress:correction"  # Super Admin only
    ATTEMPTS_READ = "attempts:read"
    PROGRESS_EVENTS_READ = "progress_events:read"

    # Curriculum & Content
    CURRICULUM_READ = "curriculum:read"
    CURRICULUM_WRITE = "curriculum:write"
    DAILY_TIPS_READ = "daily_tips:read"
    DAILY_TIPS_WRITE = "daily_tips:write"

    # Notifications & Ratings
    NOTIFICATIONS_READ = "notifications:read"
    NOTIFICATIONS_WRITE = "notifications:write"
    NOTIFICATIONS_SEND = "notifications:send"
    RATINGS_READ = "ratings:read"
    RATINGS_MODERATE = "ratings:moderate"

    # Admins & Invitations
    ADMINS_READ = "admins:read"
    ADMINS_INVITE = "admins:invite"
    ADMINS_WRITE = "admins:write"         # Super Admin only
    ADMINS_DEACTIVATE = "admins:deactivate" # Super Admin only

    # Audit & Analytics
    AUDIT_LOGS_READ = "audit_logs:read"
    ANALYTICS_READ = "analytics:read"
    DASHBOARD_READ = "dashboard:read"

ROLE_PERMISSIONS = {
    UserRole.ADMIN: [
        AdminPermission.THERAPIST_READ,
        AdminPermission.THERAPIST_WRITE,
        AdminPermission.THERAPIST_APPROVE,
        AdminPermission.THERAPIST_DELETE,
        AdminPermission.PATIENT_READ,
        AdminPermission.PATIENT_WRITE,
        AdminPermission.PATIENT_DELETE,
        AdminPermission.PROGRESS_READ,
        AdminPermission.ATTEMPTS_READ,
        AdminPermission.PROGRESS_EVENTS_READ,
        AdminPermission.CURRICULUM_READ,
        AdminPermission.CURRICULUM_WRITE,
        AdminPermission.DAILY_TIPS_READ,
        AdminPermission.DAILY_TIPS_WRITE,
        AdminPermission.NOTIFICATIONS_READ,
        AdminPermission.NOTIFICATIONS_WRITE,
        AdminPermission.NOTIFICATIONS_SEND,
        AdminPermission.RATINGS_READ,
        AdminPermission.RATINGS_MODERATE,
        AdminPermission.ADMINS_READ,
        AdminPermission.AUDIT_LOGS_READ,
        AdminPermission.ANALYTICS_READ,
        AdminPermission.DASHBOARD_READ,
    ],
    UserRole.SUPER_ADMIN: list(AdminPermission), # All permissions including correction and admin write/deactivate
}

def has_permission(role: str, permission: AdminPermission) -> bool:
    try:
        user_role = UserRole(role.lower())
        permissions = ROLE_PERMISSIONS.get(user_role, [])
        return permission in permissions
    except ValueError:
        return False
