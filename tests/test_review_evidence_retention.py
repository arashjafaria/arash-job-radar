"""Transient source failures must not destroy cached description evidence."""
import unittest
from unittest.mock import patch
from scripts import review_digest as review

ROW={'source':'linkedin','job_id':'example','title':'Test Engineer','location':'Munich'}
CACHED={'description':'Original vehicle test duties and qualifications.',
        'requirements':['Experience in vehicle testing'], 'tasks':['Read CAN traces'],
        'decision':'apply','breakdown':{'gates_pass':True}}


class EvidenceRetentionTests(unittest.TestCase):
    def test_compact_queue_loads_cache_only_after_failed_refetch(self):
        with patch.object(review,'fresh_details',return_value=None),patch.object(review,'get_job_record',return_value={'decision_evidence':CACHED}) as get:
            decision,evidence,score=review.review(ROW)
        get.assert_called_once_with('linkedin','example')
        self.assertEqual(decision,'manual')
        self.assertEqual(evidence['description'],CACHED['description'])
        self.assertEqual(evidence['requirements'],CACHED['requirements'])
        self.assertFalse(evidence['fresh_description_available'])
        self.assertIsNone(score)
        self.assertEqual(CACHED['decision'],'apply')

    def test_no_extra_cache_read_after_successful_description_fetch(self):
        details={'description':'Current test duties','requirements':[],'location':'Munich'}
        with patch.object(review,'fresh_details',return_value=details),patch.object(review,'get_job_record') as get:
            review.review(ROW)
        get.assert_not_called()

    def test_saved_exclusions_checked_even_when_queue_has_no_text(self):
        for keyword in ('FPGA','PCB design'):
            with patch.object(review,'fresh_details',return_value=None),patch.object(review,'get_job_record',return_value={'decision_evidence':{'description':keyword}}):
                decision,evidence,_=review.review(ROW)
            self.assertEqual(decision,'reject',keyword)
            self.assertIn(keyword.lower().split()[0],evidence['reason'].lower())

    def test_failed_cache_lookup_stops_before_overwriting_or_notifying(self):
        with patch.object(review,'fresh_details',return_value=None),patch.object(review,'get_job_record',side_effect=RuntimeError('unavailable')),patch.object(review,'record_decision') as record,patch.object(review,'notify_job_once') as notify:
            with self.assertRaises(RuntimeError):review.review(ROW)
        record.assert_not_called();notify.assert_not_called()

    def test_cache_already_provided_requires_no_second_read(self):
        with patch.object(review,'fresh_details',return_value=None),patch.object(review,'get_job_record') as get:
            _,evidence,_=review.review({**ROW,'decision_evidence':CACHED})
        get.assert_not_called()
        self.assertEqual(evidence['description'],CACHED['description'])


if __name__=='__main__':unittest.main()
