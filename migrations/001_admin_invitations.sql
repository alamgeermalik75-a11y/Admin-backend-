-- Migration 001: Dedicated Admin Invitations Table
-- Creates public.admin_invitations without modifying any existing tables.

CREATE TABLE IF NOT EXISTS public.admin_invitations (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  email text NOT NULL,
  invited_by_admin_id uuid NULL,
  token_hash text NOT NULL,
  role text NOT NULL DEFAULT 'admin'::text,
  status text NOT NULL DEFAULT 'pending'::text,
  expires_at timestamp with time zone NOT NULL,
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  accepted_at timestamp with time zone NULL,
  revoked_at timestamp with time zone NULL,
  CONSTRAINT admin_invitations_pkey PRIMARY KEY (id),
  CONSTRAINT admin_invitations_token_hash_key UNIQUE (token_hash),
  CONSTRAINT admin_invitations_invited_by_fkey FOREIGN KEY (invited_by_admin_id)
    REFERENCES public.admins (id) ON DELETE SET NULL,
  CONSTRAINT admin_invitations_role_check CHECK (role = ANY (ARRAY['admin'::text, 'super_admin'::text])),
  CONSTRAINT admin_invitations_status_check CHECK (status = ANY (ARRAY['pending'::text, 'accepted'::text, 'expired'::text, 'revoked'::text]))
);

CREATE INDEX IF NOT EXISTS idx_admin_invitations_email ON public.admin_invitations USING btree (lower(email));
CREATE INDEX IF NOT EXISTS idx_admin_invitations_status ON public.admin_invitations USING btree (status);
CREATE INDEX IF NOT EXISTS idx_admin_invitations_invited_by ON public.admin_invitations USING btree (invited_by_admin_id);
CREATE INDEX IF NOT EXISTS idx_admin_invitations_expires_at ON public.admin_invitations USING btree (expires_at);

ALTER TABLE public.admin_invitations ENABLE ROW LEVEL SECURITY;

-- Only authenticated admins (via backend service role or admin JWT) can read invitations
CREATE POLICY "Admins can view invitations"
  ON public.admin_invitations
  FOR SELECT
  TO authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.admins a WHERE a.id = auth.uid()
    )
  );
