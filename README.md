# SpeechEasy Admin Backend (FastAPI)

Production-style administrative control center API for the **SpeechEasy Admin Portal**.

---

## 🏛️ Architecture & Philosophy

```text
Blazor Admin Portal (.NET 8)
        ↓  HTTPS REST API
FastAPI Admin Authorization (/api/v1/admin/...)
        ↓  Role Checks & Policies (ADMIN vs SUPER_ADMIN)
Business / Service Layer
        ↓  Audit Logging & Domain Logic
Repository Layer
        ↓
Supabase PostgreSQL
```

- **Zero Direct Supabase Access**: Blazor communicates exclusively with authenticated and authorized FastAPI endpoints. The Supabase service-role key is never exposed to the frontend.
- **Admin CRUD Philosophy**:
  - **Full CRUD**: Therapists, Patients, Editable Profiles, Curriculum, Daily Tips, Notifications, Admin Invitations.
  - **Controlled CRUD**: Focus Sound, Ratings Moderation, Admin Accounts, Controlled Progress Corrections (Super Admin only).
  - **Read Only**: Attempts, Progress Events, Audit Logs.
  - **Special Operations**: Approve Therapist (generates unique `SPK-XXXX` doctor code), Deactivate/Restore, Broadcast Notifications.

---

## 🔐 Administrative Permissions & Roles

| Resource / Action | ADMIN | SUPER_ADMIN | PATIENT / THERAPIST |
| :--- | :---: | :---: | :---: |
| **Therapist Management** | Full CRUD + Approve + Deactivate | Full CRUD + Approve + Deactivate | ❌ 403 Forbidden |
| **Patient Records** | Full CRUD + Deactivate + Restore | Full CRUD + Deactivate + Restore | ❌ 403 Forbidden |
| **Profile & Pakistan Phone Validation** | ✅ Allowed | ✅ Allowed | ❌ 403 Forbidden |
| **Curriculum & Daily Tips** | Full CRUD | Full CRUD | ❌ 403 Forbidden |
| **Notifications Broadcast** | ✅ Allowed | ✅ Allowed | ❌ 403 Forbidden |
| **Ratings Moderation** | ✅ Allowed | ✅ Allowed | ❌ 403 Forbidden |
| **Practice Attempts (Read Only)** | 👁️ Read Only | 👁️ Read Only | ❌ 403 Forbidden |
| **Progress Events & Audit Logs** | 👁️ Read Only | 👁️ Read Only | ❌ 403 Forbidden |
| **Controlled Progress Correction** | ❌ 403 Forbidden | ✅ Super Admin Only | ❌ 403 Forbidden |
| **Admin Accounts Deactivation** | ❌ 403 Forbidden | ✅ Super Admin Only | ❌ 403 Forbidden |

---

## 🚀 Running the Backend

1. **Install Dependencies**:
   ```bash
   cd speecheasy-backend
   pip install -r requirements.txt
   ```

2. **Run Server with Uvicorn**:
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
   ```

3. **Explore Interactive OpenAPI Docs**:
   - Swagger UI: `http://localhost:8000/api/v1/docs`
   - ReDoc: `http://localhost:8000/api/v1/redoc`

4. **Run Automated Test Suite**:
   ```bash
   pytest
   ```
