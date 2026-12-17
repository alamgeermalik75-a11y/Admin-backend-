import logging
import threading
import time
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from app.core.config import settings
from app.api.v1.router import api_router

tags_metadata = [
    {"name": "Admin Authentication", "description": "Admin login, profile, password reset, and invitation acceptance."},
    {"name": "Admin Dashboard", "description": "Consolidated metrics, KPIs, and operational overview for the admin portal."},
    {"name": "Admin Therapists", "description": "Therapist management, licensing approval, doctor code assignment, and moderation."},
    {"name": "Admin Patients", "description": "Patient records, clinical profile editing, Pakistani phone verification, and status control."},
    {"name": "Admin Patient Progress", "description": "Read-only patient progress metrics, time-series, and controlled corrections."},
    {"name": "Admin Practice Attempts & Events", "description": "Historical attempt logs, score filtering, and milestone progress events."},
    {"name": "Admin Curriculum", "description": "Urdu phonetics curriculum content CRUD, audio/image assets, and ordering."},
    {"name": "Admin Daily Tips", "description": "Clinical and parental daily guidance tips management."},
    {"name": "Admin Notifications", "description": "Targeted patient alerts, broadcast notices, and dispatch logs."},
    {"name": "Admin Ratings & Moderation", "description": "Therapist review moderation, feedback visibility, and audit reasons."},
    {"name": "Admin User Management", "description": "Administrator directory, role configuration, and account lifecycle."},
    {"name": "Admin Invitations", "description": "One-time invitation token generation, resending, and revocation."},
    {"name": "Admin Analytics", "description": "Aggregated analytics on learners, therapists, progress, and phonetics accuracy."},
    {"name": "Admin Audit Logs", "description": "Read-only immutable security and administrative change history."}
]

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="SpeechEasy Admin Portal Central Management API. All operations strictly authenticated and audited.",
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url=f"{settings.API_V1_STR}/docs",
    redoc_url=f"{settings.API_V1_STR}/redoc",
    openapi_tags=tags_metadata
)

# CORS Configuration for Blazor Admin Portal
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS if isinstance(settings.CORS_ORIGINS, list) else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_request_log = logging.getLogger("speecheasy.requests")
SLOW_REQUEST_MS = 1000


@app.middleware("http")
async def log_slow_or_failed_requests(request: Request, call_next):
    """Diagnostics only: logs requests that fail or take longer than SLOW_REQUEST_MS (path only, no query or headers)."""
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        _request_log.exception(f"{request.method} {request.url.path} failed after {1000 * (time.perf_counter() - started):.0f} ms")
        raise
    elapsed = 1000 * (time.perf_counter() - started)
    if response.status_code >= 500:
        _request_log.error(f"{request.method} {request.url.path} -> {response.status_code} in {elapsed:.0f} ms")
    elif elapsed >= SLOW_REQUEST_MS:
        _request_log.warning(f"Slow request: {request.method} {request.url.path} -> {response.status_code} in {elapsed:.0f} ms")
    return response


# Mount API V1
app.include_router(api_router, prefix=settings.API_V1_STR)

@app.on_event("startup")
async def on_startup():
    import asyncio
    from app.db.sync import sync_all_from_supabase
    from app.db.live_sync import live_sync_loop
    from app.db.supabase_client import register_current_loop
    register_current_loop()  # Supabase calls on the server loop (startup load, live sync) reuse their connections
    await sync_all_from_supabase()
    # Keep user/therapist data current with changes made from the User and Therapist apps
    app.state.live_sync_task = asyncio.create_task(live_sync_loop())
    # Start the Firestore content listener in the background so the first exercise-content request is fast
    threading.Thread(target=_warm_alphabet_content, name="firestore-warmup", daemon=True).start()


def _warm_alphabet_content():
    from app.services.firebase_alphabet_service import firebase_alphabet_service
    try:
        firebase_alphabet_service.list_all()
    except Exception as ex:
        logging.getLogger("speecheasy.firebase_alphabets").warning(f"Exercise content warm-up skipped: {ex}")

@app.on_event("shutdown")
async def on_shutdown():
    task = getattr(app.state, "live_sync_task", None)
    if task:
        task.cancel()

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = []
    for err in exc.errors():
        field = " -> ".join([str(loc) for loc in err["loc"] if loc != "body"])
        errors.append(f"{field}: {err['msg']}")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": "Validation error", "errors": errors}
    )

@app.get("/", tags=["Health"])
def root():
    return {
        "service": "SpeechEasy Admin API",
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "status": "operational",
        "docs_url": f"{settings.API_V1_STR}/docs"
    }

@app.get("/health", tags=["Health"])
def health_check():
    return {
        "status": "healthy",
        "database": "connected"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
