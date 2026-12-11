from datetime import datetime, timezone, timedelta
from typing import Dict, List, Any, Optional
import threading
from app.core.security import get_password_hash
from app.core.config import settings
import secrets

_HASH_CACHE: Dict[str, tuple] = {}
_DEMO_FALLBACK_PASSWORD = secrets.token_urlsafe(24)


def _password_hash_once(key: str, password: str) -> str:
    """Hashes a seed password once per process (seeding runs again in every test)."""
    cached = _HASH_CACHE.get(key)
    if cached is None or cached[0] != password:
        cached = (password, get_password_hash(password))
        _HASH_CACHE[key] = cached
    return cached[1]

class InMemoryDatabase:
    """
    Thread-safe operational database repository for SpeechEasy Admin Portal.
    Acts as the repository layer bridging FastAPI to the database/Supabase layer.
    """
    def __init__(self):
        self._lock = threading.RLock()
        self.admins: Dict[str, Dict[str, Any]] = {}
        self.users: Dict[str, Dict[str, Any]] = {}
        self.invitations: Dict[str, Dict[str, Any]] = {}
        self.therapists: Dict[str, Dict[str, Any]] = {}
        self.patients: Dict[str, Dict[str, Any]] = {}
        self.attempts: Dict[str, Dict[str, Any]] = {}
        self.progress_events: Dict[str, Dict[str, Any]] = {}
        self.curriculum: Dict[str, Dict[str, Any]] = {}
        self.daily_tips: Dict[str, Dict[str, Any]] = {}
        self.notifications: Dict[str, Dict[str, Any]] = {}
        self.ratings: Dict[str, Dict[str, Any]] = {}
        self.audit_logs: List[Dict[str, Any]] = []
        self._doctor_code_counter: int = 1000

        # ---- Live synchronization state (see app/db/live_sync.py) ----
        # public.patients rows (therapist <-> child links), keyed by patients.id
        self.patient_links: Dict[str, Dict[str, Any]] = {}
        # Raw rows from the previous live refresh, used to detect app-side removals
        self.live_state: Dict[str, Dict[str, Dict[str, Any]]] = {}
        # Monotonic counter that changes whenever user/therapist data visible to admins changes
        self.data_version: int = 0
        # Incremented by every admin write so a refresh fetched before the write is not applied
        self.mutation_gen: int = 0
        # Entity ids removed by an admin (never reported as app-side removals)
        self.admin_removed_ids: set = set()
        self.last_live_sync_at: Optional[datetime] = None

        self.seed_initial_data()

    def seed_initial_data(self):
        with self._lock:
            # 1. Built-in Super Admin. Its credentials come only from the environment
            #    (INITIAL_SUPER_ADMIN_EMAIL / INITIAL_SUPER_ADMIN_PASSWORD) and are checked like any other account.
            super_admin_id = "5a005cea-cdf9-406d-a3f3-82898e923327"
            if settings.INITIAL_SUPER_ADMIN_EMAIL and settings.INITIAL_SUPER_ADMIN_PASSWORD:
                self.admins[super_admin_id] = {
                    "id": super_admin_id,
                    "email": settings.INITIAL_SUPER_ADMIN_EMAIL.lower().strip(),
                    "hashed_password": _password_hash_once("super", settings.INITIAL_SUPER_ADMIN_PASSWORD),
                    "full_name": settings.INITIAL_SUPER_ADMIN_NAME,
                    "role": "super_admin",
                    "is_active": True,
                    "created_at": datetime.now(timezone.utc) - timedelta(days=90),
                    "last_login": datetime.now(timezone.utc)
                }

            # Everything below is local demo data. Production serves only real Supabase data,
            # even if Supabase cannot be reached at startup.
            if settings.is_production:
                return

            # Demo admin (development/tests). Without DEMO_ADMIN_PASSWORD its password is random,
            # so it cannot be used to sign in with a password.
            admin_id = "admin-std-01"
            self.admins[admin_id] = {
                "id": admin_id,
                "email": "clinical.admin@speakeasy.internal",
                "hashed_password": _password_hash_once("demo", settings.DEMO_ADMIN_PASSWORD or _DEMO_FALLBACK_PASSWORD),
                "full_name": "Dr. Sarah Khan",
                "role": "admin",
                "is_active": True,
                "created_at": datetime.now(timezone.utc) - timedelta(days=60),
                "last_login": datetime.now(timezone.utc)
            }

            # 2. Seed Therapists
            t1_id = "th-001"
            self.therapists[t1_id] = {
                "id": t1_id,
                "full_name": "Dr. Ayesha Malik",
                "email": "ayesha.malik@slp-clinic.pk",
                "phone": "+923001234567",
                "status": "approved",
                "doctor_code": "SPK-1001",
                "specialization": "Pediatric Speech Therapy & Urdu Phonology",
                "qualifications": "M.Sc. Speech-Language Pathology (King Edward Medical Univ)",
                "clinic_address": "House 45, Street 12, F-8/2, Islamabad",
                "is_active": True,
                "created_at": datetime.now(timezone.utc) - timedelta(days=45),
                "updated_at": datetime.now(timezone.utc) - timedelta(days=40)
            }

            t2_id = "th-002"
            self.therapists[t2_id] = {
                "id": t2_id,
                "full_name": "Dr. Usman Tariq",
                "email": "usman.tariq@lahore-speech.pk",
                "phone": "+923214567890",
                "status": "pending",
                "doctor_code": None,
                "specialization": "Childhood Apraxia & Stuttering",
                "qualifications": "BS SLP, MS Clinical Psychology",
                "clinic_address": "Gulberg III, Lahore",
                "is_active": True,
                "created_at": datetime.now(timezone.utc) - timedelta(days=2),
                "updated_at": None
            }

            self._doctor_code_counter = 1001

            # 3. Seed Patients
            p1_uid = "pat-001"
            self.patients[p1_uid] = {
                "patient_uid": p1_uid,
                "parent_name": "Bilal Ahmed",
                "child_name": "Zayd Ahmed",
                "age": 6,
                "phone": "+923335551234",
                "doctor_code": "SPK-1001",
                "focus_sound": "bay",
                "is_active": True,
                "created_at": datetime.now(timezone.utc) - timedelta(days=30),
                "updated_at": datetime.now(timezone.utc) - timedelta(days=5)
            }

            p2_uid = "pat-002"
            self.patients[p2_uid] = {
                "patient_uid": p2_uid,
                "parent_name": "Fatima Noor",
                "child_name": "Hania Noor",
                "age": 5,
                "phone": "+923458889999",
                "doctor_code": "SPK-1001",
                "focus_sound": "pay",
                "is_active": True,
                "created_at": datetime.now(timezone.utc) - timedelta(days=20),
                "updated_at": None
            }

            # 4. Seed Attempts
            att1 = "att-001"
            self.attempts[att1] = {
                "id": att1,
                "patient_uid": p1_uid,
                "alphabet_name": "bay",
                "level_key": "level_1",
                "category": "Words",
                "item_id": "bay_word_billi",
                "item_text": "بلی",
                "score": 85.0,
                "passed": True,
                "audio_recording_url": "https://storage.speakeasy.pk/recordings/att-001.wav",
                "created_at": datetime.now(timezone.utc) - timedelta(days=3)
            }

            att2 = "att-002"
            self.attempts[att2] = {
                "id": att2,
                "patient_uid": p1_uid,
                "alphabet_name": "bay",
                "level_key": "level_1",
                "category": "Words",
                "item_id": "bay_word_basta",
                "item_text": "بستہ",
                "score": 62.0,
                "passed": False,
                "audio_recording_url": "https://storage.speakeasy.pk/recordings/att-002.wav",
                "created_at": datetime.now(timezone.utc) - timedelta(days=2)
            }

            att3 = "att-003"
            self.attempts[att3] = {
                "id": att3,
                "patient_uid": p1_uid,
                "alphabet_name": "bay",
                "level_key": "level_1",
                "category": "Words",
                "item_id": "bay_word_basta",
                "item_text": "بستہ",
                "score": 78.0,
                "passed": True,
                "audio_recording_url": "https://storage.speakeasy.pk/recordings/att-003.wav",
                "created_at": datetime.now(timezone.utc) - timedelta(days=1)
            }

            # 5. Seed Progress Events
            pe1 = "pe-001"
            self.progress_events[pe1] = {
                "id": pe1,
                "patient_uid": p1_uid,
                "event_type": "sound_mastered",
                "alphabet_name": "alif",
                "details": "Patient passed all level 1 words with average score > 80%",
                "created_at": datetime.now(timezone.utc) - timedelta(days=10)
            }

            # 6. Seed Curriculum Items
            curr1 = "curr-001"
            self.curriculum[curr1] = {
                "item_id": curr1,
                "alphabet_name": "alif",
                "level_key": "level_1",
                "category": "Words",
                "title": "Anaar (Pomegranate)",
                "urdu_text": "انار",
                "roman_text": "Anaar",
                "english_translation": "Pomegranate",
                "audio_url": "https://storage.speakeasy.pk/audio/alif_anaar.mp3",
                "image_url": "https://storage.speakeasy.pk/images/anaar.png",
                "order_index": 1,
                "is_active": True,
                "created_at": datetime.now(timezone.utc) - timedelta(days=60),
                "updated_at": None
            }

            curr2 = "curr-002"
            self.curriculum[curr2] = {
                "item_id": curr2,
                "alphabet_name": "bay",
                "level_key": "level_1",
                "category": "Words",
                "title": "Billi (Cat)",
                "urdu_text": "بلی",
                "roman_text": "Billi",
                "english_translation": "Cat",
                "audio_url": "https://storage.speakeasy.pk/audio/bay_billi.mp3",
                "image_url": "https://storage.speakeasy.pk/images/billi.png",
                "order_index": 1,
                "is_active": True,
                "created_at": datetime.now(timezone.utc) - timedelta(days=60),
                "updated_at": None
            }

            # 7. Seed Daily Tips
            tip1 = "tip-001"
            self.daily_tips[tip1] = {
                "id": tip1,
                "title": "Patience and Repetition in Urdu Phonetics",
                "content": "Practice sounds in 10-minute intervals before bedtime to encourage sound retention in young learners.",
                "category": "Clinical Guidance",
                "order_index": 1,
                "is_active": True,
                "created_at": datetime.now(timezone.utc) - timedelta(days=30),
                "updated_at": None
            }

            # 8. Seed Notifications
            notif1 = "notif-001"
            self.notifications[notif1] = {
                "id": notif1,
                "title": "Weekly Practice Reminder",
                "message": "Complete this week's Urdu articulation exercises to keep your progress on track!",
                "target_type": "all",
                "target_patient_uids": [],
                "is_sent": True,
                "sent_by_admin_id": super_admin_id,
                "recipient_count": 2,
                "created_at": datetime.now(timezone.utc) - timedelta(days=4)
            }

            # 9. Seed Ratings
            rate1 = "rate-001"
            self.ratings[rate1] = {
                "id": rate1,
                "therapist_id": t1_id,
                "therapist_name": "Dr. Ayesha Malik",
                "patient_uid": p1_uid,
                "patient_name": "Zayd Ahmed",
                "rating_value": 5,
                "review_text": "Dr. Ayesha is wonderful with children and our child has shown huge improvement with Urdu pronunciation!",
                "is_moderated": False,
                "moderation_status": "approved",
                "moderation_notes": None,
                "created_at": datetime.now(timezone.utc) - timedelta(days=7)
            }

            # 10. Seed Audit Logs
            log1 = {
                "id": "audit-001",
                "admin_id": super_admin_id,
                "admin_email": settings.INITIAL_SUPER_ADMIN_EMAIL,
                "action": "therapist:approve",
                "entity_type": "therapist",
                "entity_id": t1_id,
                "details": {"doctor_code": "SPK-1001", "status": "approved"},
                "reason": "Credentials and SLP license verified",
                "ip_address": "127.0.0.1",
                "created_at": datetime.now(timezone.utc) - timedelta(days=40)
            }
            self.audit_logs.append(log1)

    def bump_version(self) -> int:
        with self._lock:
            self.data_version += 1
            return self.data_version

    def mark_admin_mutation(self, removed_ids: Optional[List[str]] = None) -> None:
        """Called after an admin write reached Supabase: invalidates in-flight refreshes and notifies clients."""
        with self._lock:
            self.mutation_gen += 1
            for rid in removed_ids or []:
                if rid:
                    self.admin_removed_ids.add(str(rid))
            self.data_version += 1

    def generate_unique_doctor_code(self) -> str:
        with self._lock:
            self._doctor_code_counter += 1
            code = f"SPK-{self._doctor_code_counter:04d}"
            # Ensure uniqueness
            existing_codes = {t.get("doctor_code") for t in self.therapists.values() if t.get("doctor_code")}
            while code in existing_codes:
                self._doctor_code_counter += 1
                code = f"SPK-{self._doctor_code_counter:04d}"
            return code

db = InMemoryDatabase()
