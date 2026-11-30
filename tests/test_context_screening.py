import unittest
from unittest.mock import Mock, patch

from screening_policy import screen_job
from description_policy import description_block_reason, PCB_REASON, FPGA_REASON
from decisions import fit_decision, evaluate_details
from delivery_policy import delivery_block_reason
from job_matcher import evaluate_fit
from notifications import notify_job_once
from review_priority import build_priority


class ContextScreeningTests(unittest.TestCase):
    def test_positive_titles_cannot_bypass_old_exclusions(self):
        for title in ('Working Student Test Engineer', 'Full-Stack Test Engineer',
                      'IT Test Engineer', 'Mechanical Engineer ADAS Testing'):
            with self.subTest(title=title):
                self.assertTrue(delivery_block_reason({'title': title, 'location': 'Munich'}))
                self.assertEqual('reject', fit_decision(title, 99, {'gates_pass': True})[0])

    def test_definite_unrelated_roles_rejected_even_with_test(self):
        for title in ('GMP Validation Engineer', 'ASIC Test Engineer',
                      'ERP Integration Engineer', 'Verilog-Prüfingenieur',
                      'Testing Operator - Space Hardware Testing'):
            with self.subTest(title=title):
                score, _, _, b = evaluate_fit(title, 'Test automation', ['Python'])
                self.assertEqual('reject', fit_decision(title, score, b)[0])
                self.assertTrue(delivery_block_reason({'title': title, 'location': 'Munich'}))

    def test_broad_adjacent_titles_are_reviewable(self):
        for title in ('Application Engineer', 'Requirements Engineer',
                      'Functional Safety Engineer', 'Automotive Consultant',
                      'Research Engineer ADAS'):
            with self.subTest(title=title):
                screen = screen_job(title, 'UDS diagnostics and ECU integration', ['CANoe'], ['Systemtest'])
                self.assertIsNone(screen['reject_reason'])
                self.assertTrue(screen['review_required'])
                score, _, _, b = evaluate_fit(title, 'UDS diagnostics', ['CANoe'], ['ECU testing'])
                self.assertNotEqual('reject', fit_decision(title, score, b)[0])

    def test_formal_requirements_need_context(self):
        for text in ('EU citizenship is not required.', 'EU citizenship preferred.',
                     'PhD preferred.', 'PhD is not required.',
                     'PhD or Master degree required.',
                     'We support companies employing EU citizens.',
                     'EU citizenship or valid work permit required.'):
            with self.subTest(text=text):
                self.assertIsNone(screen_job('Test Engineer', text)['reject_reason'])
        for text in ('EU citizenship is required.', 'Must hold a PhD.',
                     'Abgeschlossene Promotion erforderlich.',
                     'Deutsche Staatsangehörigkeit ist Voraussetzung.'):
            with self.subTest(text=text):
                self.assertTrue(screen_job('Test Engineer', text)['reject_reason'])

    def test_optional_clause_cannot_waive_separate_formal_requirement(self):
        for text in ('PhD preferred and EU citizenship required.',
                     'EU citizenship not required; PhD mandatory.',
                     'EU citizenship preferred. PhD required.'):
            with self.subTest(text=text):
                self.assertTrue(screen_job('Test Engineer', text)['reject_reason'])

    def test_clearance_is_flag_not_assumed_ineligibility(self):
        for text in ('Security clearance is required.', 'Sicherheitsüberprüfung Ü2 erforderlich.',
                     'Must be eligible to obtain and maintain NATO SECRET clearance.'):
            result = screen_job('Test Engineer', text)
            self.assertIsNone(result['reject_reason'])
            self.assertIn('CLEARANCE_CHECK', result['flags'])
            self.assertTrue(result['review_required'])
        self.assertNotIn('CLEARANCE_CHECK', screen_job('Test Engineer', 'Security clearance is not required.')['flags'])

    def test_company_boilerplate_does_not_establish_core_field(self):
        result = screen_job('Test Engineer',
            'Our clients include Pharma, GMP, Life Science and defence. We use SAP.',
            ['CANoe experience'], ['ECU integration testing', 'UDS diagnostics'])
        self.assertIsNone(result['reject_reason'])

    def test_generic_title_is_checked_against_real_duties(self):
        result = screen_job('Entwicklungsingenieur',
            'DAS ERWARTET DICH Weiterentwicklung von Abgasreinigungsanlagen. '
            'DU BRINGST MIT Studium Plasmaphysik.',
            [], [])
        self.assertTrue(result['reject_reason'])

    def test_optional_peripheral_domain_does_not_remove_ecu_testing(self):
        result = screen_job('Test Engineer', '',
            ['Mechanical design knowledge preferred', 'GMP experience is optional'],
            ['ECU integration testing', 'CANoe automation'])
        self.assertIsNone(result['reject_reason'])

    def test_acronyms_company_names_and_english_tokens_have_boundaries(self):
        result = screen_job('Hilfe Rosengarten', 'Wir sind ein starkes Team mit leadership.')
        self.assertNotIn('hil', result['title_signals'])
        self.assertNotIn('ros', result['title_signals'])
        self.assertNotIn('DEFENCE_CHECK', result['flags'])
        self.assertNotIn('SENIOR_OR_LEAD', result['flags'])
        self.assertIn('test', screen_job('Testingenieur')['title_signals'])
        self.assertIn('ros', screen_job('ROS Engineer')['title_signals'])

    def test_pcb_design_variants_and_fpga_rules_remain_hard(self):
        for text in ('Designing a PCB', 'Design of PCBs', 'PCB design',
                     'Leiterplattenlayout', 'Entwicklung von PCBs', 'Design von Leiterplatten'):
            with self.subTest(text=text):
                self.assertEqual(PCB_REASON, description_block_reason(text))
        for text in ('PCB testing', 'Design tests for PCBs', 'Read PCB schematics'):
            self.assertIsNone(description_block_reason(text))
        for text in ('FPGA programming', 'FPGA experience optional'):
            self.assertEqual(FPGA_REASON, description_block_reason(text))

    def test_rejected_manual_review_never_claims_or_sends(self):
        with patch('notifications.claim_notification') as claim:
            sender = Mock()
            self.assertFalse(notify_job_once({'source': 'linkedin', 'job_id': 'sample',
                'title': 'Test Engineer', 'location': 'Munich',
                'decision_evidence': {'description': 'EU citizenship is required.'}},
                'MANUAL REVIEW', sender))
        claim.assert_not_called();sender.assert_not_called()

    def test_geography_and_language_still_apply_to_positive_titles(self):
        decision, _, _ = evaluate_details({'title': 'ADAS Test Engineer'}, {
            'location': 'Berlin', 'description': 'Mobiles Arbeiten möglich. CANoe testing.'})
        self.assertEqual('reject', decision)
        decision, _, _ = evaluate_details({'title': 'ADAS Test Engineer'}, {
            'location': 'Munich', 'description': 'Fluent German required. CANoe testing.'})
        self.assertEqual('reject', decision)
        decision, _, _ = evaluate_details({'title': 'ADAS Test Engineer'}, {
            'location': 'Munich', 'description': 'Exzellente Deutschkenntnisse erforderlich.'})
        self.assertEqual('reject', decision)

    def test_signals_change_priority_not_fit_or_recency_rules(self):
        b = {'core_requirements': 60, 'core_evidence': True, 'requirements': 60,
             'responsibilities': 60, 'evidence_coverage_percent': 60,
             'responsibility_details': [{'verified': True}]}
        base = build_priority({'breakdown': b})['base']
        enhanced = build_priority({'breakdown': {**b, 'screening': {
            'flags': {'GOOD_SIGNAL': ['UDS', 'CANoe']}}}})['base']
        self.assertEqual(base + 2, enhanced)


if __name__ == '__main__':
    unittest.main()
