-- ==========================================================
-- SpeechEasy Admin Portal - Complete Supabase PostgreSQL Schema
-- ==========================================================

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- 1. Admins Table
CREATE TABLE IF NOT EXISTS admins (
    id VARCHAR(50) PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    hashed_password TEXT NOT NULL,
    full_name VARCHAR(100) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'admin' CHECK (role IN ('admin', 'super_admin')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    reset_token VARCHAR(255),
    reset_token_expires_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    last_login TIMESTAMP WITH TIME ZONE
);

-- 2. Admin Invitations Table
CREATE TABLE IF NOT EXISTS admin_invitations (
    id VARCHAR(50) PRIMARY KEY,
    email VARCHAR(255) NOT NULL,
    full_name VARCHAR(100) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'admin' CHECK (role IN ('admin', 'super_admin')),
    token VARCHAR(255) UNIQUE NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'revoked', 'expired')),
    invited_by_admin_id VARCHAR(50) REFERENCES admins(id) ON DELETE SET NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 3. Therapists Table
CREATE TABLE IF NOT EXISTS therapists (
    id VARCHAR(50) PRIMARY KEY,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    phone VARCHAR(30),
    status VARCHAR(20) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'deactivated')),
    doctor_code VARCHAR(20) UNIQUE,
    specialization TEXT,
    qualifications TEXT,
    clinic_address TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE
);

-- 4. Patients Table
CREATE TABLE IF NOT EXISTS patients (
    patient_uid VARCHAR(50) PRIMARY KEY,
    parent_name VARCHAR(100) NOT NULL,
    child_name VARCHAR(100) NOT NULL,
    age INT NOT NULL CHECK (age >= 1 AND age <= 100),
    phone VARCHAR(30) NOT NULL,
    doctor_code VARCHAR(20) REFERENCES therapists(doctor_code) ON DELETE SET NULL,
    focus_sound VARCHAR(50) NOT NULL DEFAULT 'alif',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE
);

-- 5. Practice Attempts Table
CREATE TABLE IF NOT EXISTS attempts (
    id VARCHAR(50) PRIMARY KEY,
    patient_uid VARCHAR(50) NOT NULL REFERENCES patients(patient_uid) ON DELETE CASCADE,
    alphabet_name VARCHAR(50) NOT NULL,
    level_key VARCHAR(50) NOT NULL,
    category VARCHAR(50) NOT NULL,
    item_id VARCHAR(100) NOT NULL,
    item_text TEXT,
    score NUMERIC(5, 2) NOT NULL CHECK (score >= 0 AND score <= 100),
    passed BOOLEAN NOT NULL, -- Calculated as score >= 70
    audio_recording_url TEXT,
    is_correction BOOLEAN DEFAULT FALSE,
    corrected_by_admin_id VARCHAR(50) REFERENCES admins(id),
    correction_reason TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 6. Progress Events Table
CREATE TABLE IF NOT EXISTS progress_events (
    id VARCHAR(50) PRIMARY KEY,
    patient_uid VARCHAR(50) NOT NULL REFERENCES patients(patient_uid) ON DELETE CASCADE,
    event_type VARCHAR(50) NOT NULL,
    alphabet_name VARCHAR(50),
    details TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 7. Curriculum Content Table
CREATE TABLE IF NOT EXISTS curriculum (
    item_id VARCHAR(100) PRIMARY KEY,
    alphabet_name VARCHAR(50) NOT NULL,
    level_key VARCHAR(50) NOT NULL,
    category VARCHAR(50) NOT NULL CHECK (category IN ('Words', 'Sentences', 'Fill Blanks', 'Poems', 'Story')),
    title VARCHAR(200) NOT NULL,
    urdu_text TEXT NOT NULL,
    roman_text TEXT,
    english_translation TEXT,
    audio_url TEXT,
    image_url TEXT,
    order_index INT NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE
);

-- 8. Daily Tips Table
CREATE TABLE IF NOT EXISTS daily_tips (
    id VARCHAR(50) PRIMARY KEY,
    title VARCHAR(200) NOT NULL,
    content TEXT NOT NULL,
    category VARCHAR(50) NOT NULL DEFAULT 'General',
    order_index INT NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE
);

-- 9. Notifications Table
CREATE TABLE IF NOT EXISTS notifications (
    id VARCHAR(50) PRIMARY KEY,
    title VARCHAR(150) NOT NULL,
    message TEXT NOT NULL,
    target_type VARCHAR(20) NOT NULL DEFAULT 'all' CHECK (target_type IN ('all', 'selected', 'individual')),
    target_patient_uids JSONB DEFAULT '[]'::jsonb,
    is_sent BOOLEAN NOT NULL DEFAULT TRUE,
    sent_by_admin_id VARCHAR(50) REFERENCES admins(id) ON DELETE SET NULL,
    recipient_count INT NOT NULL DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 10. Ratings Table
CREATE TABLE IF NOT EXISTS ratings (
    id VARCHAR(50) PRIMARY KEY,
    therapist_id VARCHAR(50) NOT NULL REFERENCES therapists(id) ON DELETE CASCADE,
    therapist_name VARCHAR(100) NOT NULL,
    patient_uid VARCHAR(50) NOT NULL REFERENCES patients(patient_uid) ON DELETE CASCADE,
    patient_name VARCHAR(100) NOT NULL,
    rating_value INT NOT NULL CHECK (rating_value >= 1 AND rating_value <= 5),
    review_text TEXT,
    is_moderated BOOLEAN NOT NULL DEFAULT FALSE,
    moderation_status VARCHAR(20) NOT NULL DEFAULT 'approved' CHECK (moderation_status IN ('approved', 'hidden', 'flagged')),
    moderation_notes TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 11. Immutable Audit Logs Table
CREATE TABLE IF NOT EXISTS audit_logs (
    id VARCHAR(50) PRIMARY KEY,
    admin_id VARCHAR(50) NOT NULL,
    admin_email VARCHAR(255) NOT NULL,
    action VARCHAR(100) NOT NULL,
    entity_type VARCHAR(50) NOT NULL,
    entity_id VARCHAR(100) NOT NULL,
    details JSONB DEFAULT '{}'::jsonb,
    reason TEXT,
    ip_address VARCHAR(45),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Performance Indexes
CREATE INDEX IF NOT EXISTS idx_therapists_doctor_code ON therapists(doctor_code);
CREATE INDEX IF NOT EXISTS idx_patients_doctor_code ON patients(doctor_code);
CREATE INDEX IF NOT EXISTS idx_attempts_patient_uid ON attempts(patient_uid);
CREATE INDEX IF NOT EXISTS idx_attempts_alphabet ON attempts(alphabet_name);
CREATE INDEX IF NOT EXISTS idx_curriculum_alphabet ON curriculum(alphabet_name);
CREATE INDEX IF NOT EXISTS idx_audit_logs_admin ON audit_logs(admin_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs(created_at DESC);
