from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List
from app.db.database import db
from app.schemas.dashboard import (
    DashboardResponse, DashboardStatistics, RecentActivityItem,
    AnalyticsOverviewResponse, AnalyticsPatientsResponse,
    AnalyticsTherapistsResponse, AnalyticsProgressResponse,
    AnalyticsAttemptsResponse
)


def _to_dt(val: Any) -> datetime:
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    if isinstance(val, str) and val.strip():
        try:
            dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            pass
    return datetime.min.replace(tzinfo=timezone.utc)


class DashboardService:
    def get_dashboard_data(self) -> DashboardResponse:
        with db._lock:
            total_patients = len(db.patients)
            active_patients = len([p for p in db.patients.values() if p.get("is_active", True)])
            total_therapists = len([t for t in db.therapists.values() if t.get("status") != "removed"])
            approved_therapists = len([t for t in db.therapists.values() if t.get("status") == "approved"])
            pending_therapists = len([t for t in db.therapists.values() if t.get("status") == "pending"])
            total_attempts = len(db.attempts)
            passed_attempts = len([a for a in db.attempts.values() if a.get("passed", False)])

            # Derive average mastery from focus_sound progress (or pass rate if no focus_sound records)
            mastery_vals = [float(p.get("mastery_percentage") or 0.0) for p in db.patients.values() if p.get("mastery_percentage") is not None]
            if mastery_vals and any(v > 0 for v in mastery_vals):
                avg_mastery = sum(mastery_vals) / len(mastery_vals)
            else:
                avg_mastery = (passed_attempts / total_attempts * 100.0) if total_attempts > 0 else 0.0

            active_admins = len([a for a in db.admins.values() if a.get("is_active", True)])

            stats = DashboardStatistics(
                total_patients=total_patients,
                active_patients=active_patients,
                total_therapists=total_therapists,
                approved_therapists=approved_therapists,
                pending_therapists=pending_therapists,
                total_attempts=total_attempts,
                passed_attempts=passed_attempts,
                average_mastery=round(avg_mastery, 1),
                active_admins=active_admins
            )

            # Audit logs table does not exist in PostgreSQL schema; only return real records if present
            recent_logs = sorted(db.audit_logs, key=lambda x: _to_dt(x.get("created_at")), reverse=True)[:10]
            activities = []
            for l in recent_logs:
                admin_obj = db.admins.get(l.get("admin_id"))
                admin_name = (admin_obj.get("email") if admin_obj else None) or l.get("admin_email", "Admin")
                activities.append(RecentActivityItem(
                    id=str(l.get("id", "")),
                    action=l.get("action", ""),
                    admin_name=admin_name,
                    entity_type=l.get("entity_type", ""),
                    entity_id=str(l.get("entity_id") or ""),
                    description=l.get("description") or l.get("action", ""),
                    timestamp=_to_dt(l.get("created_at"))
                ))

            therapist_stats = {
                "approved_count": approved_therapists,
                "pending_count": pending_therapists,
                "rejected_count": len([t for t in db.therapists.values() if t.get("status") == "rejected"])
            }

            ages = [int(p["age"]) for p in db.patients.values() if p.get("age") is not None]
            patient_stats = {
                "total_patients": total_patients,
                "average_age": round(sum(ages) / len(ages), 1) if ages else 0
            }

            progress_stats = {
                "total_recorded_attempts": total_attempts,
                "passed_attempts_count": passed_attempts,
                "overall_pass_rate": round((passed_attempts / total_attempts * 100.0) if total_attempts > 0 else 0.0, 1)
            }

            now = datetime.now(timezone.utc)
            daily_labels = [(now - timedelta(days=i)).strftime("%a") for i in range(6, -1, -1)]
            daily_counts = [
                len([a for a in db.attempts.values() if _to_dt(a.get("attempted_at") or a.get("created_at")).strftime("%Y-%m-%d") == (now - timedelta(days=i)).strftime("%Y-%m-%d")])
                for i in range(6, -1, -1)
            ]

            # Derive level_key averages from real attempts instead of hardcoded category scores
            level_scores: Dict[str, List[float]] = {}
            for a in db.attempts.values():
                lk = str(a.get("level_key") or "words")
                level_scores.setdefault(lk, []).append(float(a.get("score") or 0.0))

            # Ratings summary from real ratings table
            all_ratings = [int(r.get("rating_value") or r.get("rating") or 0) for r in db.ratings.values() if (r.get("rating_value") or r.get("rating"))]
            rating_avg = round(sum(all_ratings) / len(all_ratings), 1) if all_ratings else 0.0
            rating_dist = {
                str(star): round(len([v for v in all_ratings if v == star]) * 100.0 / len(all_ratings), 1) if all_ratings else 0.0
                for star in range(5, 0, -1)
            }

            charts = {
                "practice_trend": {
                    "labels": daily_labels,
                    "values": daily_counts
                },
                "level_averages": {
                    k: round(sum(v) / len(v), 1) for k, v in level_scores.items()
                },
                "ratings_summary": {
                    "average": rating_avg,
                    "total": len(all_ratings),
                    "distribution": rating_dist
                }
            }

            return DashboardResponse(
                statistics=stats,
                recent_activities=activities,
                therapist_statistics=therapist_stats,
                patient_statistics=patient_stats,
                progress_statistics=progress_stats,
                charts=charts
            )

    def get_overview_analytics(self) -> AnalyticsOverviewResponse:
        with db._lock:
            total_attempts = len(db.attempts)
            scores = [float(a.get("score") or 0.0) for a in db.attempts.values()]
            accuracy = (sum(scores) / len(scores)) if scores else 0.0
            cutoff = datetime.now(timezone.utc) - timedelta(days=30)
            active_uids = {
                a.get("patient_uid") for a in db.attempts.values()
                if a.get("patient_uid") and _to_dt(a.get("attempted_at") or a.get("created_at")) >= cutoff
            }
            return AnalyticsOverviewResponse(
                total_practice_sessions=total_attempts,
                total_audio_attempts=total_attempts,
                overall_accuracy_rate=round(accuracy, 1),
                active_learners_30d=len(active_uids),
                growth_rate_percentage=0.0,
                retention_rate_percentage=0.0
            )

    def get_patients_analytics(self) -> AnalyticsPatientsResponse:
        with db._lock:
            age_dist: Dict[str, int] = {}
            for p in db.patients.values():
                if p.get("age") is not None:
                    age_group = f"{p['age']} years"
                    age_dist[age_group] = age_dist.get(age_group, 0) + 1

            alpha_scores: Dict[str, List[float]] = {}
            for a in db.attempts.values():
                an = a.get("alphabet_name")
                if an:
                    alpha_scores.setdefault(an, []).append(float(a.get("score") or 0.0))

            day_counts: Dict[str, int] = {"Mon": 0, "Tue": 0, "Wed": 0, "Thu": 0, "Fri": 0, "Sat": 0, "Sun": 0}
            for a in db.attempts.values():
                dt = _to_dt(a.get("attempted_at") or a.get("created_at"))
                if dt.year > 1900:
                    day = dt.strftime("%a")
                    if day in day_counts:
                        day_counts[day] += 1

            return AnalyticsPatientsResponse(
                age_distribution=age_dist,
                sound_mastery_breakdown={k: round(sum(v) / len(v), 1) for k, v in alpha_scores.items()},
                activity_by_day_of_week=day_counts,
                average_session_duration_minutes=0.0
            )

    def get_therapists_analytics(self) -> AnalyticsTherapistsResponse:
        with db._lock:
            tot = len([t for t in db.therapists.values() if t.get("status") != "removed"])
            appr = len([t for t in db.therapists.values() if t.get("status") == "approved"])
            rate = (appr / tot * 100.0) if tot > 0 else 0.0
            assigned = len([p for p in db.patients.values() if p.get("doctor_id")])
            return AnalyticsTherapistsResponse(
                total_registered=tot,
                approval_rate_percentage=round(rate, 1),
                average_assigned_patients=round(assigned / max(appr, 1), 1),
                top_specializations={}
            )

    def get_progress_analytics(self) -> AnalyticsProgressResponse:
        with db._lock:
            level_scores: Dict[str, List[float]] = {}
            alpha_stats: Dict[str, List[float]] = {}
            for a in db.attempts.values():
                lk = str(a.get("level_key") or "words")
                level_scores.setdefault(lk, []).append(float(a.get("score") or 0.0))
                an = a.get("alphabet_name")
                if an:
                    alpha_stats.setdefault(an, []).append(float(a.get("score") or 0.0))

            practiced = sorted(
                [{"alphabet": k, "count": len(v)} for k, v in alpha_stats.items()],
                key=lambda x: x["count"], reverse=True
            )[:5]
            challenging = sorted(
                [{"alphabet": k, "avg_score": round(sum(v) / len(v), 1)} for k, v in alpha_stats.items()],
                key=lambda x: x["avg_score"]
            )[:5]

            return AnalyticsProgressResponse(
                category_averages={k: round(sum(v) / len(v), 1) for k, v in level_scores.items()},
                difficulty_levels_pass_rate={},
                most_practiced_alphabets=practiced,
                most_challenging_alphabets=challenging
            )

    def get_attempts_analytics(self) -> AnalyticsAttemptsResponse:
        with db._lock:
            tot = len(db.attempts)
            passed = len([a for a in db.attempts.values() if a.get("passed")])
            failed = tot - passed

            now = datetime.now(timezone.utc)
            daily_trend = []
            for i in range(6, -1, -1):
                d_str = (now - timedelta(days=i)).strftime("%Y-%m-%d")
                d_attempts = [
                    a for a in db.attempts.values()
                    if _to_dt(a.get("attempted_at") or a.get("created_at")).strftime("%Y-%m-%d") == d_str
                ]
                daily_trend.append({"date": d_str, "attempts": len(d_attempts)})

            return AnalyticsAttemptsResponse(
                total_attempts_by_day=daily_trend,
                pass_vs_fail_ratio={"passed": passed, "failed": failed},
                average_score_trend=[]
            )


dashboard_service = DashboardService()
