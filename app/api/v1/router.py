from fastapi import APIRouter
from app.api.v1.endpoints import (
    admin_auth,
    admin_dashboard,
    admin_therapists,
    admin_patients,
    admin_progress,
    admin_attempts,
    admin_curriculum,
    admin_daily_tips,
    admin_notifications,
    admin_ratings,
    admin_admins,
    admin_invitations,
    admin_analytics,
    admin_audit_logs,
    admin_alphabets,
    admin_sync
)

api_router = APIRouter()

# Register Admin Sub-routers under /admin
admin_router = APIRouter(prefix="/admin")

admin_router.include_router(admin_auth.router)
admin_router.include_router(admin_dashboard.router)
admin_router.include_router(admin_therapists.router)
admin_router.include_router(admin_patients.router)
admin_router.include_router(admin_progress.router)
admin_router.include_router(admin_attempts.router)
admin_router.include_router(admin_curriculum.router)
admin_router.include_router(admin_daily_tips.router)
admin_router.include_router(admin_notifications.router)
admin_router.include_router(admin_ratings.router)
admin_router.include_router(admin_admins.router)
admin_router.include_router(admin_invitations.router)
admin_router.include_router(admin_analytics.router)
admin_router.include_router(admin_audit_logs.router)
admin_router.include_router(admin_alphabets.router)
admin_router.include_router(admin_sync.router)

api_router.include_router(admin_router)
