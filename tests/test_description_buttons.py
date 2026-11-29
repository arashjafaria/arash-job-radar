import json
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import description_files as files
import notifications

JOB={'source':'linkedin','job_id':'example','title':'Test Engineer','company':'Example',
     'location':'Munich','url':'https://example.invalid/apply','description':'Full original description\n'*50}


class DescriptionButtonTests(unittest.TestCase):
    def test_full_original_text_and_link_preserved_without_an_extra_database_read(self):
        with patch.object(files,'get_job_record') as read:
            data=files.job_document(JOB).decode()
        self.assertIn(JOB['description'].strip(),data)
        self.assertIn(JOB['url'],data)
        read.assert_not_called()

    def test_missing_text_uses_saved_evidence_and_labels_absence(self):
        job={k:v for k,v in JOB.items() if k!='description'}
        with patch.object(files,'get_job_record',return_value={'decision_evidence':{'description':'Saved original text'}}):
            self.assertIn(b'Saved original text',files.job_document(job))
        with patch.object(files,'get_job_record',return_value=None):
            self.assertIn(b'DESCRIPTION MISSING',files.job_document(job))

    def test_file_size_guard_never_silently_truncates(self):
        with self.assertRaises(files.StorageError):files.job_document({**JOB,'description':'x'*(files.MAX_BYTES+1)})

    def test_private_upload_and_signed_download_contain_no_api_credential(self):
        signed=Mock();signed.json.return_value={'signedURL':'/object/sign/arash-job-descriptions/file.txt?token=download-signature'}
        with patch.object(files,'SUPABASE_URL','https://project.supabase.co'),patch.object(files,'_api',side_effect=[Mock(),signed]) as api:
            url=files.create_description_url(JOB,datetime(2026,11,29,tzinfo=timezone.utc))
        self.assertTrue(url.startswith('https://project.supabase.co/storage/v1/object/sign/'))
        self.assertIn('download=Arash_job_',url)
        self.assertIn('/2026-11-29/',api.call_args_list[0].args[1])
        self.assertEqual(api.call_args_list[1].kwargs['json']['expiresIn'],7*86400)
        self.assertNotIn('apikey',url)
        self.assertNotIn('Authorization',url)

    def test_unexpected_download_host_is_rejected(self):
        signed=Mock();signed.json.return_value={'signedURL':'https://untrusted.invalid/file'}
        with patch.object(files,'SUPABASE_URL','https://project.supabase.co'),patch.object(files,'_api',side_effect=[Mock(),signed]):
            with self.assertRaises(files.StorageError):files.create_description_url(JOB)

    def test_private_bucket_setup_refuses_an_existing_public_bucket(self):
        response=Mock(status_code=200);response.json.return_value={'public':True}
        with patch.object(files,'_api',return_value=response):
            with self.assertRaises(files.StorageError):files.setup_bucket()

    def test_bucket_creation_handles_existing_bucket_without_requiring_a_404(self):
        created=Mock(status_code=200)
        private=Mock(status_code=200);private.json.return_value={'public':False}
        with patch.object(files,'_api',side_effect=[created,private]) as api:
            files.setup_bucket()
        self.assertEqual(api.call_args_list[0].args,('POST','/bucket'))
        self.assertFalse(api.call_args_list[0].kwargs['json']['public'])

    def test_retention_only_removes_expired_files_owned_by_this_feature(self):
        folders=Mock();folders.json.return_value=[{'name':'2026-11-01'},{'name':'2026-11-28'},{'name':'other-folder'}]
        objects=Mock();objects.json.return_value=[{'name':'a'*64+'.txt'},{'name':'do-not-delete.pdf'}]
        with patch.object(files,'_api',side_effect=[folders,objects,Mock()]) as api:
            self.assertEqual(files.prune_expired(datetime(2026,11,29,tzinfo=timezone.utc)),1)
        self.assertEqual(api.call_args.args,('DELETE','/object/arash-job-descriptions'))
        self.assertEqual(api.call_args.kwargs['json']['prefixes'],['2026-11-01/'+'a'*64+'.txt'])

    def test_duplicate_job_never_uploads_or_sends(self):
        with patch.object(notifications,'save_job'),patch.object(notifications,'update_job'),patch.object(notifications,'claim_notification',return_value=False),patch.object(notifications,'with_description_button') as button:
            sender=Mock()
            self.assertFalse(notifications.notify_job_once(JOB,'alert',sender))
        button.assert_not_called();sender.assert_not_called()

    def test_claim_precedes_document_creation_and_single_telegram_send(self):
        events=[]
        with patch.object(notifications,'save_job'),patch.object(notifications,'update_job'),patch.object(notifications,'claim_notification',side_effect=lambda *a:events.append('claim') or True),patch.object(notifications,'with_description_button',side_effect=lambda text,job:events.append('file') or files.JobAlert(text,'https://project.invalid/download')),patch.object(notifications,'finish_notification'):
            sender=Mock(side_effect=lambda text:events.append('send') or True)
            self.assertTrue(notifications.notify_job_once(JOB,'alert',sender))
        self.assertEqual(events,['claim','file','send'])
        self.assertEqual(str(sender.call_args.args[0]),'alert')
        self.assertIn('Full job description',sender.call_args.args[0].reply_markup)

    def test_document_failure_does_not_lose_or_duplicate_the_job_alert(self):
        with patch.object(notifications,'save_job'),patch.object(notifications,'update_job'),patch.object(notifications,'claim_notification',side_effect=[True,False]),patch.object(notifications,'with_description_button',side_effect=files.StorageError('unavailable')),patch.object(notifications,'finish_notification'):
            sender=Mock(return_value=True)
            self.assertTrue(notifications.notify_job_once(JOB,'alert',sender))
            self.assertFalse(notifications.notify_job_once(JOB,'alert',sender))
        sender.assert_called_once_with('alert')

    def test_all_active_text_senders_forward_the_inline_keyboard(self):
        import alten_monitor, bmw_monitor, job_boards_monitor, linkedin_monitor, market_monitor, public_sources_monitor
        from scripts import review_digest
        alert=files.JobAlert('alert','https://project.invalid/download')
        modules=[alten_monitor,bmw_monitor,job_boards_monitor,linkedin_monitor,market_monitor,public_sources_monitor,review_digest]
        with patch.dict('os.environ',{'BOT_TOKEN':'dummy','CHAT_ID':'dummy'}):
            for module in modules:
                response=Mock(status_code=200);response.json.return_value={'ok':True}
                with patch.object(module.requests,'post',return_value=response) as post,patch.object(linkedin_monitor,'TEST_MODE',False),patch.object(market_monitor,'DRY_RUN',False),patch.object(module,'BOT_TOKEN','dummy',create=True),patch.object(module,'CHAT_ID','dummy',create=True):
                    module.send_telegram(alert)
                self.assertEqual(post.call_args.kwargs['data']['reply_markup'],alert.reply_markup,module.__name__)
                self.assertEqual(post.call_args.kwargs['data']['text'],'alert',module.__name__)


if __name__=='__main__':unittest.main()
