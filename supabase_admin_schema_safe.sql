-- ==============================================================================
-- SPEECHEASY ADMIN PORTAL — SAFE EXTENSION MIGRATION FOR SUPABASE POSTGRESQL
-- ==============================================================================
-- Target Database: https://eovutzvbeunwzfziufdc.supabase.co
-- Safety Policy: NON-DESTRUCTIVE. No tables, columns, or production data dropped.
-- Compatibility: 100% compatible with existing Flutter Patient & Therapist Apps.
-- ==============================================================================

-- Enable UUID extension if not already present
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ==============================================================================
-- 1. EXTENSION TABLE: public.admins
-- ==============================================================================
CREATE TABLE IF NOT EXISTS public.admins (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE NOT NULL,
    hashed_password TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'admin' CHECK (role IN ('super_admin', 'admin', 'auditor')),
    is_active BOOLEAN NOT NULL DEFAULT true,
    last_login TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_admins_email ON public.admins(email);
CREATE INDEX IF NOT EXISTS idx_admins_role ON public.admins(role);
CREATE INDEX IF NOT EXISTS idx_admins_is_active ON public.admins(is_active);

-- ==============================================================================
-- 2. EXTENSION TABLE: public.admin_invitations
-- ==============================================================================
-- Restricted ONLY to administrative roles (super_admin, admin, auditor).
CREATE TABLE IF NOT EXISTS public.admin_invitations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'admin' CHECK (role IN ('super_admin', 'admin', 'auditor')),
    token_hash TEXT UNIQUE NOT NULL,
    invited_by UUID NOT NULL REFERENCES public.admins(id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ NULL,
    revoked_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_admin_invitations_token_hash ON public.admin_invitations(token_hash);
CREATE INDEX IF NOT EXISTS idx_admin_invitations_email ON public.admin_invitations(email);
CREATE INDEX IF NOT EXISTS idx_admin_invitations_invited_by ON public.admin_invitations(invited_by);
CREATE INDEX IF NOT EXISTS idx_admin_invitations_expires_at ON public.admin_invitations(expires_at);
CREATE INDEX IF NOT EXISTS idx_admin_invitations_used_at ON public.admin_invitations(used_at);
CREATE INDEX IF NOT EXISTS idx_admin_invitations_revoked_at ON public.admin_invitations(revoked_at);

-- ==============================================================================
-- 3. EXTENSION TABLE: public.audit_logs
-- ==============================================================================
-- Append-only compliance and administrative trail.
CREATE TABLE IF NOT EXISTS public.audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    admin_id UUID NULL REFERENCES public.admins(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NULL,
    description TEXT NULL,
    metadata JSONB NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_admin_id ON public.audit_logs(admin_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON public.audit_logs(action);
CREATE INDEX IF NOT EXISTS idx_audit_logs_entity ON public.audit_logs(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created_at ON public.audit_logs(created_at DESC);

-- ==============================================================================
-- 4. EXTENSION TABLE: public.curriculum
-- ==============================================================================
-- Supports 5 categories: words, sentences, fill_blanks, poems, story.
CREATE TABLE IF NOT EXISTS public.curriculum (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    alphabet_name TEXT NOT NULL,
    alphabet_order INTEGER NOT NULL CHECK (alphabet_order >= 1),
    level_key TEXT NOT NULL CHECK (level_key IN ('words', 'sentences', 'fill_blanks', 'poems', 'story')),
    item_id TEXT NOT NULL,
    content JSONB NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_curriculum_alphabet_level_item UNIQUE (alphabet_name, level_key, item_id)
);

CREATE INDEX IF NOT EXISTS idx_curriculum_alphabet_order ON public.curriculum(alphabet_order);
CREATE INDEX IF NOT EXISTS idx_curriculum_alphabet_name ON public.curriculum(alphabet_name);
CREATE INDEX IF NOT EXISTS idx_curriculum_level_key ON public.curriculum(level_key);
CREATE INDEX IF NOT EXISTS idx_curriculum_is_active ON public.curriculum(is_active);

-- ==============================================================================
-- 5. SAFE EXTENSIONS TO EXISTING TABLES (ADD COLUMN IF NOT EXISTS)
-- ==============================================================================

-- A. daily_tips (Preserves tip_text, sort_order, is_active while adding admin metadata)
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public' AND tablename = 'daily_tips') THEN
        ALTER TABLE public.daily_tips ADD COLUMN IF NOT EXISTS title TEXT NULL;
        ALTER TABLE public.daily_tips ADD COLUMN IF NOT EXISTS category TEXT NULL DEFAULT 'General';
        ALTER TABLE public.daily_tips ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NULL;
        ALTER TABLE public.daily_tips ADD COLUMN IF NOT EXISTS created_by UUID NULL REFERENCES public.admins(id) ON DELETE SET NULL;
    END IF;
END $$;

-- B. ratings (Preserves rating, doctor_id, patient_uid while adding moderation metadata)
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public' AND tablename = 'ratings') THEN
        ALTER TABLE public.ratings ADD COLUMN IF NOT EXISTS review_text TEXT NULL;
        ALTER TABLE public.ratings ADD COLUMN IF NOT EXISTS is_moderated BOOLEAN NOT NULL DEFAULT false;
        ALTER TABLE public.ratings ADD COLUMN IF NOT EXISTS moderation_status TEXT NOT NULL DEFAULT 'approved';
        ALTER TABLE public.ratings ADD COLUMN IF NOT EXISTS moderation_notes TEXT NULL;
    END IF;
END $$;

-- C. notifications (Preserves patient_uid, icon, message, is_read while adding admin metadata)
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public' AND tablename = 'notifications') THEN
        ALTER TABLE public.notifications ADD COLUMN IF NOT EXISTS title TEXT NULL;
        ALTER TABLE public.notifications ADD COLUMN IF NOT EXISTS target_type TEXT NOT NULL DEFAULT 'patient';
        ALTER TABLE public.notifications ADD COLUMN IF NOT EXISTS sent_by_admin_id UUID NULL REFERENCES public.admins(id) ON DELETE SET NULL;
    END IF;
END $$;

-- ==============================================================================
-- 6. SECURITY & ROW LEVEL SECURITY (RLS) POLICIES
-- ==============================================================================
-- Enable RLS on all admin extension tables
ALTER TABLE public.admins ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.admin_invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.curriculum ENABLE ROW LEVEL SECURITY;

-- Grant Full Access to the Backend Service Role (bypasses RLS)
GRANT ALL ON public.admins TO service_role;
GRANT ALL ON public.admin_invitations TO service_role;
GRANT ALL ON public.audit_logs TO service_role;
GRANT ALL ON public.curriculum TO service_role;

-- Grant Read Access to Authenticated Backend API
GRANT SELECT, INSERT, UPDATE, DELETE ON public.admins TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.admin_invitations TO authenticated;
GRANT SELECT, INSERT ON public.audit_logs TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.curriculum TO authenticated;

-- ==============================================================================
-- 7. INITIAL SUPER ADMIN SEED
-- ==============================================================================
-- Inserts a Super Admin row. Replace the placeholder with a bcrypt hash of YOUR OWN password
-- (never commit a real password or its hash). Note: the live backend uses INITIAL_SUPER_ADMIN_* env vars instead.
INSERT INTO public.admins (email, hashed_password, full_name, role, is_active)
VALUES (
    'superadmin@speakeasy.internal',
    '<bcrypt-hash-of-your-password>',
    'Chief Clinical Officer',
    'super_admin',
    true
)
ON CONFLICT (email) DO NOTHING;
