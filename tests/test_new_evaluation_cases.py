import copy
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.build_unseen_evaluation_cases import (
    CASE_PATH, MANIFEST_PATH, REVIEW_PATH, SPEC_PATH, artifacts, make_cases, verify,
)
from src.evaluation import load_config
from src.improvement import run_study, study_plan
from src.request_input import case_data, user_input

ROOT = Path(__file__).resolve().parents[1]


class NewEvaluationCasesTests(unittest.TestCase):
    def test_authored_answers_match_oracle_binding_and_tools_for_all_90(self):
        cases, answers, rules = make_cases()
        audit, rows = verify(ROOT, cases, answers, rules)
        self.assertEqual(audit['oracle_checks_passed'], 90)
        self.assertEqual(audit['tool_checks_passed'], 90)
        self.assertEqual(audit['exact_public_input_overlap'], 0)
        self.assertEqual(audit['within_dataset_payload_duplicate_case_ids'], [])
        self.assertTrue(all(cid.startswith('N2-C17-') for cid in audit['prior_payload_overlap_case_ids']))
        self.assertEqual(len(rows), 90)

    def test_frozen_files_and_default_config_point_to_new_90_questions(self):
        files = artifacts(ROOT)
        for path in (CASE_PATH, 'cases/delegation_evaluation_v2.review.csv'):
            self.assertEqual((ROOT/path).read_bytes(), files[path])
        manifest = load_config(ROOT/MANIFEST_PATH)
        self.assertEqual(manifest['sha256'], hashlib.sha256((ROOT/CASE_PATH).read_bytes()).hexdigest())
        config = load_config(ROOT/'configs/improvement.yaml')
        self.assertEqual(config, load_config(ROOT/'configs/improvement_unseen.yaml'))
        self.assertEqual(config['case_file'], CASE_PATH)
        with patch('src.backend.urlopen', side_effect=AssertionError('network forbidden')):
            plan = study_plan(ROOT, config)
        self.assertEqual(len(plan['cases']), 90)
        self.assertEqual(len(plan['jobs']), 5400)
        self.assertEqual(len(study_plan(ROOT, config, smoke=True)['jobs']), 12)

    def test_no_automatic_human_review_or_real_execution(self):
        manifest = load_config(ROOT/MANIFEST_PATH)
        review = load_config(ROOT/REVIEW_PATH)
        spec = load_config(ROOT/SPEC_PATH)
        self.assertFalse(manifest['human_reviewed'])
        self.assertFalse(spec['reviewed'])
        self.assertIsNone(review['reviewed_by'])
        config = load_config(ROOT/'configs/improvement.yaml')
        def forbidden():
            raise AssertionError('backend must not be initialized before human review')
        with self.assertRaises(ValueError):
            run_study(ROOT, config, backend_factory=forbidden)

    def test_authored_answer_corruption_is_rejected(self):
        cases, answers, rules = make_cases()
        answers['N2-C05-02']['expected'] = 3  # visible grapheme count is not code-point count
        with self.assertRaisesRegex(ValueError, 'Authored expected/Oracle disagreement'):
            verify(ROOT, cases, answers, rules)

    def test_old_public_input_and_wrong_argument_contract_are_rejected(self):
        cases, answers, rules = make_cases()
        old = json.loads((ROOT/'cases/delegation_evaluation_v1.json').read_text())[0]
        duplicate = copy.deepcopy(cases)
        duplicate[0]['request'] = old['request']
        duplicate[0]['payload'] = old['payload']
        with self.assertRaisesRegex(ValueError, 'Duplicate public request'):
            verify(ROOT, duplicate, answers, rules)
        rules['N2-C01-01']['arguments_by_function']['add']['a'] = 0
        with self.assertRaisesRegex(ValueError, 'Argument binding differs'):
            verify(ROOT, cases, answers, rules)

    def test_private_expectations_are_not_in_llm_visible_input(self):
        cases, answers, _ = make_cases()
        for case in cases:
            request, payload, _ = case_data(case)
            public = user_input(request, payload)
            self.assertEqual(set(public), {'request', 'payload'})
            self.assertNotIn('expected', payload)
            self.assertNotIn('operation', payload)
            self.assertNotIn('oracle_case_id', public)
            self.assertNotIn('contract', public)
            self.assertIn(case['case_id'], answers)


if __name__ == '__main__':
    unittest.main()
