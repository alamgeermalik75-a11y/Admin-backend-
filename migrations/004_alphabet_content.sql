-- Migration 004: Dual-DB Alphabet Exercise Content Table
-- Stores the exact Firebase alphabet JSON document in JSONB for Dual-DB synchronization.

CREATE TABLE IF NOT EXISTS public.alphabet_content (
  doc_id text NOT NULL,
  alphabet text NOT NULL,
  content jsonb NOT NULL,
  sync_status text NOT NULL DEFAULT 'synced'::text,
  updated_at timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT alphabet_content_pkey PRIMARY KEY (doc_id)
);

CREATE INDEX IF NOT EXISTS idx_alphabet_content_alphabet ON public.alphabet_content USING btree (alphabet);

ALTER TABLE public.alphabet_content ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Anyone can read alphabet content"
  ON public.alphabet_content
  FOR SELECT
  USING (true);
