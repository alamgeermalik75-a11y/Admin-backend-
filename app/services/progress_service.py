from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
import uuid
from app.repositories.attempt_repository import attempt_repo
from app.repositories.patient_repository import patient_repo
from app.db.database import db
from app.core.exceptions import NotFoundException, BadRequestException
from app.services.audit_service import audit_service
from app.schemas.progress import (
    ProgressSummaryResponse, CategoryProgress, AlphabetProgress,
    ProgressPeriodResponse, ProgressPeriodItem, ProgressCorrectionRequest
)

CATEGORIES = ["Words", "Sentences", "Fill Blanks", "Poems", "Story"]

class ProgressService:
    def get_progress_summary(self, patient_uid: str) -> ProgressSummaryResponse:
        patient = patient_repo.get_by_uid(patient_uid)
        if not patient:
            raise NotFoundException("Patient", patient_uid)

        patient_attempts = [a for a in db.attempts.values() if a.get("patient_uid") == patient_uid]
        total_att = len(patient_attempts)
        passed_att = len([a for a in patient_attempts if a.get("passed")])
        avg_score = sum(a.get("score", 0) for a in patient_attempts) / total_att if total_att > 0 else 0.0

        # Category Progress
        cat_progress_list = []
        for cat in CATEGORIES:
            cat_attempts = [a for a in patient_attempts if a.get("category", "").lower() == cat.lower()]
            cat_total = len(cat_attempts)
            cat_passed = len([a for a in cat_attempts if a.get("passed")])
            cat_avg = sum(a.get("score", 0) for a in cat_attempts) / cat_total if cat_total > 0 else 0.0
            cat_mastery = (cat_passed / cat_total * 100.0) if cat_total > 0 else 0.0

            cat_progress_list.append(CategoryProgress(
                category=cat,
                total_items=max(cat_total, 5),
                attempted_items=cat_total,
                passed_items=cat_passed,
                best_score_avg=round(cat_avg, 1),
                mastery_percentage=round(cat_mastery, 1)
            ))

        # Alphabet Progress
        alphabets_map: Dict[str, List[Dict[str, Any]]] = {}
        for att in patient_attempts:
            alpha = att.get("alphabet_name", "unknown")
            alphabets_map.setdefault(alpha, []).append(att)

        alpha_progress_list = []
        for alpha, atts in alphabets_map.items():
            tot = len(atts)
            pas = len([a for a in atts if a.get("passed")])
            sc = sum(a.get("score", 0) for a in atts) / tot if tot > 0 else 0.0
            alpha_progress_list.append(AlphabetProgress(
                alphabet_name=alpha,
                total_items=tot,
                passed_items=pas,
                average_score=round(sc, 1),
                is_mastered=(pas == tot and sc >= 80.0) if tot > 0 else False
            ))

        overall_mastery = (passed_att / total_att * 100.0) if total_att > 0 else 0.0
        last_date = max([a["created_at"] for a in patient_attempts]) if patient_attempts else None

        return ProgressSummaryResponse(
            patient_uid=patient_uid,
            focus_sound=patient.get("focus_sound", "alif"),
            overall_mastery_percentage=round(overall_mastery, 1),
            total_attempts=total_att,
            passed_attempts=passed_att,
            average_score=round(avg_score, 1),
            categories=cat_progress_list,
            alphabets=alpha_progress_list,
            last_practice_date=last_date
        )

    def get_period_progress(self, patient_uid: str, period_type: str) -> ProgressPeriodResponse:
        patient = patient_repo.get_by_uid(patient_uid)
        if not patient:
            raise NotFoundException("Patient", patient_uid)

        patient_attempts = [a for a in db.attempts.values() if a.get("patient_uid") == patient_uid]

        items = []
        now = datetime.now(timezone.utc)

        if period_type == "daily":
            # Last 7 days
            for i in range(6, -1, -1):
                day = (now - timedelta(days=i)).strftime("%Y-%m-%d")
                day_attempts = [a for a in patient_attempts if a["created_at"].strftime("%Y-%m-%d") == day]
                tot = len(day_attempts)
                pas = len([a for a in day_attempts if a.get("passed")])
                sc = sum(a.get("score", 0) for a in day_attempts) / tot if tot > 0 else 0.0
                items.append(ProgressPeriodItem(date_label=day, attempts_count=tot, passed_count=pas, average_score=round(sc, 1)))

        elif period_type == "weekly":
            # Last 4 weeks
            for i in range(3, -1, -1):
                week_start = now - timedelta(days=7 * (i + 1))
                week_end = now - timedelta(days=7 * i)
                week_label = f"Week -{i}" if i > 0 else "Current Week"
                w_attempts = [a for a in patient_attempts if week_start <= a["created_at"] <= week_end]
                tot = len(w_attempts)
                pas = len([a for a in w_attempts if a.get("passed")])
                sc = sum(a.get("score", 0) for a in w_attempts) / tot if tot > 0 else 0.0
                items.append(ProgressPeriodItem(date_label=week_label, attempts_count=tot, passed_count=pas, average_score=round(sc, 1)))

        else: # monthly
            # Last 6 months
            for i in range(5, -1, -1):
                m_label = (now - timedelta(days=30 * i)).strftime("%b %Y")
                m_attempts = [a for a in patient_attempts if a["created_at"].strftime("%b %Y") == m_label]
                tot = len(m_attempts)
                pas = len([a for a in m_attempts if a.get("passed")])
                sc = sum(a.get("score", 0) for a in m_attempts) / tot if tot > 0 else 0.0
                items.append(ProgressPeriodItem(date_label=m_label, attempts_count=tot, passed_count=pas, average_score=round(sc, 1)))

        return ProgressPeriodResponse(patient_uid=patient_uid, period_type=period_type, data=items)

    def apply_progress_correction(
        self,
        patient_uid: str,
        request: ProgressCorrectionRequest,
        current_admin: Dict[str, Any],
        ip_address: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Controlled Administrative Correction (Super Admin only).
        Never silently modifies history; creates a correction adjustment entry and logs full audit trail.
        """
        patient = patient_repo.get_by_uid(patient_uid)
        if not patient:
            raise NotFoundException("Patient", patient_uid)

        correction_id = f"corr-{uuid.uuid4().hex[:8]}"
        passed = request.corrected_score >= 70.0

        correction_attempt = {
            "id": correction_id,
            "patient_uid": patient_uid,
            "alphabet_name": request.alphabet_name,
            "level_key": request.level_key,
            "category": request.category,
            "item_id": request.item_id,
            "item_text": f"Administrative Correction: {request.item_id}",
            "score": request.corrected_score,
            "passed": passed,
            "audio_recording_url": None,
            "is_correction": True,
            "corrected_by_admin_id": current_admin["id"],
            "correction_reason": request.reason,
            "created_at": datetime.now(timezone.utc)
        }

        with db._lock:
            db.attempts[correction_id] = correction_attempt

        audit_service.log(
            admin=current_admin,
            action="progress:correction",
            entity_type="patient_progress",
            entity_id=patient_uid,
            details={
                "alphabet_name": request.alphabet_name,
                "level_key": request.level_key,
                "category": request.category,
                "item_id": request.item_id,
                "corrected_score": request.corrected_score,
                "passed": passed
            },
            reason=request.reason,
            ip_address=ip_address
        )

        return {
            "message": "Administrative progress correction recorded successfully.",
            "correction_id": correction_id,
            "corrected_score": request.corrected_score,
            "passed": passed
        }

progress_service = ProgressService()
