import unittest
from unittest.mock import Mock, patch
from internship_policy import internship_reason
from job_matcher import contract_status, evaluate_fit
from decisions import fit_decision
from notifications import notify_job_once
from scripts import review_digest

TEXT = ('We are looking for a Robotics Engineering Intern to get robots to build control cabinets '
        'they have never seen before. Duration: 6 months; Start: flexible. '
        'You are studying robotics, mechatronics, computer science or something similar.')


class InternshipTests(unittest.TestCase):
    def test_reported_vetaion_offer_blocked_even_when_title_generic(self):
        for title in ('Robotics Engineering Intern', 'Robotics Engineer'):
            score, _, _, b = evaluate_fit(title, TEXT)
            self.assertEqual('reject', fit_decision(title, score, b)[0])
            with patch('notifications.claim_notification') as claim:
                sender=Mock()
                self.assertFalse(notify_job_once({'source':'linkedin','job_id':'4495199891',
                    'title':title,'location':'Garching','description':TEXT},'MANUAL REVIEW',sender))
            claim.assert_not_called();sender.assert_not_called()

    def test_internship_title_and_structured_employment(self):
        for title in ('Robotics Intern', 'INTERN - ADAS Test', 'Internship Test Engineer',
                      'Praktikant Robotik', 'Pflichtpraktikum Softwaretest'):
            self.assertTrue(internship_reason(title))
        self.assertTrue(contract_status({'employment type':'Internship'},'')[0])

    def test_related_words_past_experience_and_duration_do_not_exclude(self):
        for title,text in [('International Test Engineer','Internal testing of ECU'),
                           ('Test Engineer','Experience from an internship is welcome.'),
                           ('Robotics Engineer','Duration: 6 months.'),
                           ('Test Engineer','Mentor interns and junior engineers.'),
                           ('Robotics Engineer','This is not an internship.')]:
            self.assertIsNone(internship_reason(title,text))

    def test_cached_description_cannot_bypass_when_refetch_fails(self):
        with patch.object(review_digest,'fresh_details',return_value=None):
            decision,_,_=review_digest.review({'source':'linkedin','job_id':'4495199891',
                'title':'Robotics Engineer','decision_evidence':{'description':TEXT}})
        self.assertEqual('reject',decision)
