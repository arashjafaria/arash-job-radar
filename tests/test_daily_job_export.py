import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import daily_job_export as export


class DailyExportTests(unittest.TestCase):
    def setUp(self):
        self.url_patch=patch.object(export,"SUPABASE_URL","https://database.invalid")
        self.url_patch.start()
        self.addCleanup(self.url_patch.stop)

    def test_berlin_boundary_before_after_and_exact_cutoff(self):
        for stamp, date in [('2026-11-29T22:29:59+00:00','2026-11-28'),
                            ('2026-11-29T22:30:00+00:00','2026-11-29'),
                            ('2026-11-30T02:00:00+00:00','2026-11-29')]:
            start,end=export.export_window(datetime.fromisoformat(stamp))
            self.assertEqual(end.date().isoformat(),date)
            self.assertEqual((end.hour,end.minute),(23,30))
            self.assertEqual((start.hour,start.minute),(23,30))

    def test_dst_uses_consecutive_local_days_without_a_gap_or_overlap(self):
        for stamp,hours in [('2026-03-29T22:00:00+00:00',23),('2026-10-25T23:00:00+00:00',25)]:
            start,end=export.export_window(datetime.fromisoformat(stamp))
            elapsed=(end.astimezone(timezone.utc)-start.astimezone(timezone.utc)).total_seconds()/3600
            self.assertEqual(elapsed,hours)
            _,previous_end=export.export_window(start)
            self.assertEqual(previous_end,start)

    def test_delayed_worker_keeps_original_scheduled_window(self):
        now=datetime.fromisoformat('2026-12-02T01:00:00+00:00')
        start,end=export.export_window(now,'2026-11-29T22:30:00+00:00')
        self.assertEqual(end.date().isoformat(),'2026-11-29')
        self.assertEqual(start.date().isoformat(),'2026-11-28')
        for invalid in ('2027-01-01T22:30:00Z','2026-11-29T22:00:00Z','2026-11-29T23:30:00'):
            with self.assertRaises(ValueError):export.export_window(now,invalid)

    @patch.object(export,'_check_config')
    def test_pages_history_and_batches_metadata_by_source(self, config):
        alerts=[{'source':'linkedin','job_id':str(i),'claimed_at':'2026-11-29T10:00:00Z'} for i in range(3)]
        start,end=export.export_window(datetime.fromisoformat('2026-11-29T23:00:00+00:00'))
        rows=[{**a,'title':'Test Engineer','description':'full original text'} for a in alerts]
        with patch.object(export,'PAGE_SIZE',2),patch.object(export,'read_json',side_effect=[alerts[:2],alerts[2:],rows]) as read:
            result=export.read_jobs(start,end)
        self.assertEqual(len(result),3)
        self.assertEqual(read.call_count,3)
        first=read.call_args_list[0].kwargs['params']
        self.assertEqual(first['outcome'],'eq.delivered')
        self.assertIn('claimed_at.gte.',first['and'])
        self.assertIn('claimed_at.lt.',first['and'])
        self.assertNotIn('posted_at',first['and'])
        self.assertNotIn('token',first['select'])

    @patch.object(export,'_check_config')
    def test_duplicate_history_rows_and_missing_job_record(self, config):
        alert={'source':'linkedin','job_id':'4494999799','claimed_at':'2026-11-29T12:00:00Z'}
        start,end=export.export_window(datetime.now(timezone.utc))
        with patch.object(export,'read_json',side_effect=[[alert,alert],[]]):
            jobs=export.read_jobs(start,end)
        self.assertEqual(len(jobs),1)
        text=export.render_document(jobs,start,end)
        self.assertIn('https://www.linkedin.com/jobs/view/4494999799/',text)
        self.assertIn('DESCRIPTION MISSING',text)

    def test_full_text_and_apply_links_preserved_without_collapsing_reposts(self):
        full='Unique source content\n' * 3000
        jobs=[{'source':'linkedin','job_id':str(i),'claimed_at':'2026-11-29T12:00:00Z',
               'title':'Same title','company':'Same company','description':full,
               'url':'https://example.invalid/apply/'+str(i)} for i in (1,2)]
        start,end=export.export_window(datetime.now(timezone.utc))
        text=export.render_document(jobs,start,end)
        self.assertEqual(text.count(full),2)
        self.assertIn('JOB 002',text)
        self.assertIn('https://example.invalid/apply/2',text)

    def test_preview_never_claims_or_sends(self):
        with tempfile.TemporaryDirectory() as directory,patch.object(export,'read_jobs',return_value=[]),patch.object(export,'claim_export') as claim,patch.object(export,'send_document') as send:
            result=export.export_batch(output_dir=directory)
            self.assertEqual(result['outcome'],'preview')
            self.assertEqual(len(list(Path(directory).glob('*.txt'))),1)
            claim.assert_not_called();send.assert_not_called()

    def test_duplicate_period_cannot_send_again(self):
        with tempfile.TemporaryDirectory() as directory,patch.object(export,'BOT_TOKEN','dummy'),patch.object(export,'CHAT_ID','dummy'),patch.object(export,'read_jobs',return_value=[]),patch.object(export,'claim_export',return_value=False),patch.object(export,'send_document') as send:
            self.assertEqual(export.export_batch(True,output_dir=directory)['outcome'],'already_reserved')
            send.assert_not_called()

    def test_failed_or_uncertain_send_is_reserved_and_not_retried(self):
        with tempfile.TemporaryDirectory() as directory,patch.object(export,'BOT_TOKEN','dummy'),patch.object(export,'CHAT_ID','dummy'),patch.object(export,'read_jobs',return_value=[]),patch.object(export,'claim_export',return_value=True),patch.object(export,'send_document',return_value=False) as send,patch.object(export,'finish_export') as finish:
            with self.assertRaises(RuntimeError):export.export_batch(True,output_dir=directory)
            self.assertEqual(send.call_count,1)
            self.assertFalse(finish.call_args.args[2])

    def test_telegram_timeout_never_retries_or_exposes_token(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'batch.txt';path.write_text('description')
            with patch.object(export,'BOT_TOKEN','secret'),patch.object(export.requests,'post',side_effect=export.requests.Timeout('secret')) as post:
                self.assertFalse(export.send_document(path,'caption'))
                self.assertEqual(post.call_count,1)

    def test_successful_document_records_delivery(self):
        with tempfile.TemporaryDirectory() as directory,patch.object(export,'BOT_TOKEN','dummy'),patch.object(export,'CHAT_ID','dummy'),patch.object(export,'read_jobs',return_value=[]),patch.object(export,'claim_export',return_value=True),patch.object(export,'send_document',return_value=True),patch.object(export,'finish_export') as finish:
            self.assertEqual(export.export_batch(True,output_dir=directory)['outcome'],'delivered')
            self.assertTrue(finish.call_args.args[2])


if __name__=='__main__':unittest.main()
