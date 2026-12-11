DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM vault.secrets WHERE name='github_kiarashjay_radar_token') THEN RAISE EXCEPTION 'Verified scheduler credential must exist first'; END IF; END $$;
CREATE OR REPLACE FUNCTION public.trigger_arash_github_workflow(workflow_file text)
 RETURNS bigint
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'vault', 'net'
AS $function$
declare
    github_token text;
    request_id bigint;
begin

    select decrypted_secret
    into github_token
    from vault.decrypted_secrets
    where name = 'github_kiarashjay_radar_token'
    limit 1;


    if github_token is null then
        raise exception 'github_kiarashjay_radar_token not found in Vault';
    end if;


    select net.http_post(
        url :=
            'https://api.github.com/repos/kiarashjay/arash-job-radar/actions/workflows/'
            || workflow_file
            || '/dispatches',

        headers := jsonb_build_object(
            'Accept', 'application/vnd.github+json',
            'Authorization', 'Bearer ' || github_token,
            'User-Agent', 'Arash-Supabase-Job-Radar',
            'X-GitHub-Api-Version', '2022-11-28'
        ),

        body := jsonb_build_object(
            'ref', 'main'
        ),

        timeout_milliseconds := 10000
    )
    into request_id;


    return request_id;

end;
$function$;
CREATE OR REPLACE FUNCTION radar_scheduler.dispatch_arash_website(workflow_file text)
 RETURNS bigint
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
DECLARE github_token text; request_id bigint;
BEGIN
  IF workflow_file NOT IN ('job-boards.yml', 'alten-pilot.yml', 'ferchau-radar.yml') THEN
    RAISE EXCEPTION 'Unsupported Arash website workflow';
  END IF;
  SELECT decrypted_secret INTO github_token FROM vault.decrypted_secrets
    WHERE name = 'github_kiarashjay_radar_token' LIMIT 1;
  IF github_token IS NULL THEN RAISE EXCEPTION 'Arash scheduler credential missing'; END IF;
  SELECT net.http_post(
    url := 'https://api.github.com/repos/kiarashjay/arash-job-radar/actions/workflows/' || workflow_file || '/dispatches',
    headers := jsonb_build_object('Authorization','Bearer ' || github_token,
      'Accept','application/vnd.github+json','Content-Type','application/json'),
    body := '{"ref":"main"}'::jsonb
  ) INTO request_id;
  RETURN request_id;
END $function$;
CREATE OR REPLACE FUNCTION radar_scheduler.dispatch_arash_daily_export(manual boolean DEFAULT false, send_file boolean DEFAULT true)
 RETURNS bigint
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
DECLARE github_token text; request_id bigint;
BEGIN
  IF NOT manual AND to_char(now() AT TIME ZONE 'Europe/Berlin','HH24:MI') NOT IN ('11:30','23:30') THEN
    RETURN NULL;
  END IF;
  SELECT decrypted_secret INTO github_token FROM vault.decrypted_secrets
    WHERE name='github_kiarashjay_radar_token' LIMIT 1;
  IF github_token IS NULL THEN RAISE EXCEPTION 'Arash scheduler credential missing'; END IF;
  SELECT net.http_post(
    url := 'https://api.github.com/repos/kiarashjay/arash-job-radar/actions/workflows/daily-job-export.yml/dispatches',
    headers := jsonb_build_object('Authorization','Bearer ' || github_token,
      'Accept','application/vnd.github+json','Content-Type','application/json'),
    body := jsonb_build_object('ref','main','inputs',
      jsonb_build_object('post', CASE WHEN send_file THEN 'true' ELSE 'false' END,
        'window_end', CASE WHEN manual THEN '' ELSE
          (date_trunc('minute', now() AT TIME ZONE 'Europe/Berlin') AT TIME ZONE 'Europe/Berlin')::text END))
  ) INTO request_id;
  RETURN request_id;
END $function$;
CREATE OR REPLACE FUNCTION radar_scheduler.setup_arash_description_buttons()
 RETURNS bigint
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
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
END $function$;