-- Migration 002: Dedicated Admin Activity Logs Table
-- Creates public.admin_activity_logs without modifying any existing tables.

CREATE TABLE IF NOT EXISTS public.admin_activity_logs (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  admin_id uuid NULL,
  admin_email text NOT NULL,
  action text NOT NULL,
  description text NOT NULL,
  entity_type text NOT NULL,
  entity_id text NULL,
  before_data jsonb NULL,
  after_data jsonb NULL,
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT admin_activity_logs_pkey PRIMARY KEY (id),
  CONSTRAINT admin_activity_logs_admin_id_fkey FOREIGN KEY (admin_id)
    REFERENCES public.admins (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_admin_activity_logs_admin_id ON public.admin_activity_logs USING btree (admin_id);
CREATE INDEX IF NOT EXISTS idx_admin_activity_logs_action ON public.admin_activity_logs USING btree (action);
CREATE INDEX IF NOT EXISTS idx_admin_activity_logs_entity ON public.admin_activity_logs USING btree (entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_admin_activity_logs_created_at ON public.admin_activity_logs USING btree (created_at DESC);

ALTER TABLE public.admin_activity_logs ENABLE ROW LEVEL SECURITY;

-- Admins can read activity logs; no client UPDATE or DELETE policies are granted (immutable via backend service role)
CREATE POLICY "Admins can read activity logs"
  ON public.admin_activity_logs
  FOR SELECT
  TO authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.admins a WHERE a.id = auth.uid()
    )
  );
