-- ==============================================================================
-- SPEECHEASY ADMIN PORTAL — SUPABASE POSTGRESQL EXTENSION SCHEMA
-- ==============================================================================
-- Run this SQL in your Supabase SQL Editor (https://supabase.com/dashboard/project/eovutzvbeunwzfziufdc/sql)
-- This creates the 4 extra tables required for the Administrative Portal:
-- 1. admins (Administrative user accounts & roles)
-- 2. admin_invitations (Secure staff & therapist onboarding invitation tokens)
-- 3. audit_logs (Immutable clinical & administrative action trail)
-- 4. curriculum (Urdu phoneme lessons & speech therapy exercises)
-- ==============================================================================

-- 1. ADMINS TABLE
CREATE TABLE IF NOT EXISTS public.admins (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE NOT NULL,
    hashed_password TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'admin' CHECK (role IN ('super_admin', 'admin', 'auditor')),
    is_active BOOLEAN NOT NULL DEFAULT true,
    last_login TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Index for admin lookups
CREATE INDEX IF NOT EXISTS idx_admins_email ON public.admins(email);
CREATE INDEX IF NOT EXISTS idx_admins_role ON public.admins(role);

-- 2. ADMIN INVITATIONS TABLE
CREATE TABLE IF NOT EXISTS public.admin_invitations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'admin' CHECK (role IN ('super_admin', 'admin', 'auditor', 'therapist')),
    token TEXT UNIQUE NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'revoked', 'expired')),
    invited_by_admin_id UUID REFERENCES public.admins(id) ON DELETE SET NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_admin_invitations_token ON public.admin_invitations(token);
CREATE INDEX IF NOT EXISTS idx_admin_invitations_email ON public.admin_invitations(email);

-- 3. AUDIT LOGS TABLE (Immutable compliance log)
CREATE TABLE IF NOT EXISTS public.audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    admin_id TEXT NOT NULL,
    admin_email TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT,
    details JSONB DEFAULT '{}'::jsonb,
    reason TEXT,
    ip_address TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_entity ON public.audit_logs(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_admin_id ON public.audit_logs(admin_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created_at ON public.audit_logs(created_at DESC);

-- 4. CURRICULUM TABLE (Urdu Phoneme Lessons)
CREATE TABLE IF NOT EXISTS public.curriculum (
    item_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    alphabet_name TEXT NOT NULL,
    level_key TEXT NOT NULL DEFAULT 'words' CHECK (level_key IN ('words', 'sentences', 'blanks', 'poems', 'story')),
    category TEXT NOT NULL DEFAULT 'words',
    title TEXT NOT NULL,
    urdu_text TEXT NOT NULL,
    roman_text TEXT,
    english_translation TEXT,
    audio_url TEXT,
    image_url TEXT,
    difficulty_level INT DEFAULT 1,
    order_index INT DEFAULT 1,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_curriculum_alphabet ON public.curriculum(alphabet_name);
CREATE INDEX IF NOT EXISTS idx_curriculum_category ON public.curriculum(category);

-- Enable Row Level Security (Service role key bypasses RLS automatically)
ALTER TABLE public.admins ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.admin_invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.curriculum ENABLE ROW LEVEL SECURITY;

-- Grant service role full access
GRANT ALL ON public.admins TO service_role;
GRANT ALL ON public.admin_invitations TO service_role;
GRANT ALL ON public.audit_logs TO service_role;
GRANT ALL ON public.curriculum TO service_role;
