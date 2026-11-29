-- Separate document-delivery ledger; no job reservations are changed.
CREATE TABLE IF NOT EXISTS public.arash_export_deliveries (
  period_end timestamptz PRIMARY KEY,
  token text NOT NULL,
  outcome text NOT NULL CHECK (outcome IN ('claimed','delivered','uncertain')),
  job_count integer NOT NULL CHECK (job_count >= 0),
  claimed_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);
ALTER TABLE public.arash_export_deliveries ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.arash_export_deliveries FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.arash_export_deliveries TO service_role;
DROP POLICY IF EXISTS export_service_only ON public.arash_export_deliveries;
CREATE POLICY export_service_only ON public.arash_export_deliveries
  FOR ALL TO service_role USING (true) WITH CHECK (true);
