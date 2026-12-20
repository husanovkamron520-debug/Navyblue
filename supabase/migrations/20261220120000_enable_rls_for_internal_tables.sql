-- Enable RLS on internal tables that are accessed only by the trusted server.
-- No anon/authenticated policies are intentionally created:
--   * kb_notes is accessed by October Plus through the server-side REST adapter.
--   * the dated snapshot backup is retained for recovery and has no verified
--     application read/write path.
-- service_role bypasses RLS in Supabase; existing server-side access is preserved.
-- This migration does not alter, delete, truncate, or rewrite any rows.

ALTER TABLE public.kb_notes ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.sc_snapshot_order_dedupe_backup_20261210
  ENABLE ROW LEVEL SECURITY;

COMMENT ON TABLE public.kb_notes IS
  'Internal October Plus notes. Access is server-side only; RLS enabled with no client policies.';

COMMENT ON TABLE public.sc_snapshot_order_dedupe_backup_20261210 IS
  'Preserved dated recovery snapshot. No direct client access; RLS enabled with no client policies.';
