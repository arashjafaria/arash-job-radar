-- Existing jobs only; preserves active state, commands, secrets and notification history.
-- Deploy matching workflows first. All schedules are UTC.
BEGIN;
SELECT cron.alter_job((SELECT jobid FROM cron.job WHERE jobname='arash-linkedin-job-radar'), schedule := '*/30 * * * *');
SELECT cron.alter_job((SELECT jobid FROM cron.job WHERE jobname='arash-bmw-job-radar'), schedule := '2 * * * *');
SELECT cron.alter_job((SELECT jobid FROM cron.job WHERE jobname='arash-review-digest'), schedule := '13 * * * *');
SELECT cron.alter_job((SELECT jobid FROM cron.job WHERE jobname='arash-indeed-xing'), schedule := '9 * * * *');
SELECT cron.alter_job((SELECT jobid FROM cron.job WHERE jobname='arash-alten-website'), schedule := '17 */4 * * *');
SELECT cron.alter_job((SELECT jobid FROM cron.job WHERE jobname='arash-ferchau-website'), schedule := '27 */4 * * *');
COMMIT;
