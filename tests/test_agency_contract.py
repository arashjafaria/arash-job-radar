"""Agency placement alone cannot establish a fixed-term employment contract."""
import unittest
from job_matcher import contract_status
from decisions import evaluate_details


class AgencyContractTests(unittest.TestCase):
    def test_both_spellings_allow_review_with_contract_warning(self):
        for placement in ('Arbeitnehmerüberlassung', 'Arbeitnehmerueberlassung'):
            with self.subTest(placement=placement):
                rejected, reason = contract_status({}, 'Verification Engineer im Rahmen der ' + placement)
                self.assertFalse(rejected)
                self.assertIn('verify full-time hours and contract duration', reason)

    def test_permanent_full_time_agency_job_is_not_rejected(self):
        rejected, _ = contract_status({'employment type': 'FULL_TIME'},
            'Unbefristeter Arbeitsvertrag in Vollzeit. Einsatz in Arbeitnehmerüberlassung.')
        self.assertFalse(rejected)

    def test_explicit_other_exclusions_still_apply_to_agency_jobs(self):
        for wording in ('befristet für 12 Monate', 'fixed-term employment', 'Teilzeit',
                        'part-time contract', 'temporary contract', 'freelance', 'Wir bieten ein Praktikum an'):
            with self.subTest(wording=wording):
                self.assertTrue(contract_status({}, 'Arbeitnehmerüberlassung. ' + wording)[0])

    def test_second_review_does_not_stop_at_agency_placement(self):
        row={'title':'Verification Engineer Test Automation','location':'Munich'}
        decision,evidence,score=evaluate_details(row, {
            'title':row['title'],'location':'Munich','criteria':{'employment type':'FULL_TIME'},
            'description':'Software verification, Python test automation. Arbeitnehmerüberlassung.',
            'requirements':['Experience in software testing and Python.'],
            'tasks':['Implement automated verification tests and analyze failures.']})
        self.assertIn('Agency placement',evidence['checks']['contract'])
        self.assertNotEqual(evidence['reason'],'Non-permanent or non-full-time contract detected')
        self.assertIsNotNone(score)

if __name__=='__main__': unittest.main()
