-- One fixed setup/probe workflow; private and invoker-only.
CREATE OR REPLACE FUNCTION radar_scheduler.setup_arash_description_buttons()
RETURNS bigint LANGUAGE plpgsql SECURITY INVOKER
SET search_path = pg_catalog, pg_temp AS $$
DECLARE github_token text; request_id bigint;
BEGIN
  SELECT decrypted_secret INTO github_token FROM vault.decrypted_secrets
    WHERE name='github_kiarashjay_radar_token' LIMIT 1;
  IF github_token IS NULL THEN RAISE EXCEPTION 'Arash scheduler credential missing'; END IF;
  SELECT net.http_post(
    url := 'https://api.github.com/repos/kiarashjay/arash-job-radar/actions/workflows/description-button-setup.yml/dispatches',
    headers := jsonb_build_object('Authorization','Bearer ' || github_token,
      'Accept','application/vnd.github+json','Content-Type','application/json'),
    body := '{"ref":"main"}'::jsonb
  ) INTO request_id;
  RETURN request_id;
END $$;
REVOKE ALL ON FUNCTION radar_scheduler.setup_arash_description_buttons()
  FROM PUBLIC, anon, authenticated, service_role;
