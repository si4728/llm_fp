import contextlib
import copy
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from src.backend import Reply
from src.evaluation import load_config
from src.improvement import run_study,study_plan,validate_execution
from src.paper_self_review import CONFIG,DIRECTORY,independent_expected,inspect_cases,prepare

ROOT=Path(__file__).resolve().parents[1]


def fixture_root(path):
    cfg=load_config(ROOT/'configs/paper_final_openai_candidate.yaml')
    files=['configs/paper_final_openai_candidate.yaml',cfg['case_file'],cfg['answer_file'],cfg['case_manifest'],cfg['delegation_spec']]+cfg['condition_configs']
    manifest=load_config(ROOT/cfg['case_manifest'])
    files += [r['path'] for r in manifest['verification']['history_files']]
    for name in files:
        target=path/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,target)
    for folder in ('src','scripts'):
        (path/folder).mkdir(exist_ok=True)
        for p in (ROOT/folder).glob('*.py'):shutil.copyfile(p,path/folder/p.name)
    env=path/cfg['environment_file'];env.parent.mkdir(parents=True,exist_ok=True)
    env.write_text(json.dumps({'openai_model_id':'gpt-6-luna','ollama_model_digest':'fixture-digest','checked_at':'fixture'}))
    return cfg


class SelfReviewTests(unittest.TestCase):
    def test_all_authored_cases_independently_match_and_wrong_answer_is_rejected(self):
        cfg=load_config(ROOT/'configs/paper_final_openai_candidate.yaml');checks=inspect_cases(ROOT,cfg)
        self.assertEqual(len(checks),90);self.assertEqual(sum(c['payload_reused'] for c in checks),11)
        self.assertTrue(all(c['human_reviewed'] is False and c['review_authority']=='ai_self_review' for c in checks))
        self.assertEqual(independent_expected('C16',{'value':2.675}),2.67)
        self.assertEqual(independent_expected('C05',{'text':'A👩\u200d💻'}),4)
        self.assertEqual(independent_expected('C06',{'text':'D\u200c E\ufeff\nF'}),5)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td);cfg=fixture_root(path)
            answers=load_config(path/cfg['answer_file']);answers['cases']['N3-C01-01']['expected']=904
            (path/cfg['answer_file']).write_text(json.dumps(answers))
            with self.assertRaisesRegex(ValueError,'Independent expected answer differs'):inspect_cases(path,cfg)

    def test_self_review_is_frozen_exploratory_and_cannot_impersonate_human(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td);fixture_root(path);prepare(path);cfg=load_config(path/CONFIG)
            with self.assertRaisesRegex(ValueError,'exploratory mode'):study_plan(path,cfg)
            plan=study_plan(path,cfg,exploratory=True);validate_execution(path,cfg,plan,exploratory=True)
            self.assertEqual(len(plan['jobs']),5400);self.assertEqual(plan['evaluation_use'],'exploratory')
            self.assertTrue(plan['study_id'].endswith('-exploratory'))
            bad=copy.deepcopy(cfg);bad.update(data_use='heldout_candidate',dataset_status='reviewed_frozen_unseen')
            with self.assertRaisesRegex(ValueError,'relabeled'):study_plan(path,bad)
            self.assertFalse(load_config(path/'configs/delegation_spec_v3.json')['reviewed'])
            self.assertFalse(load_config(path/(DIRECTORY+'/review.json'))['human_reviewed'])
            with self.assertRaises(FileExistsError):prepare(path)
            report=load_config(path/(DIRECTORY+'/review.json'));report['human_reviewed']=True
            (path/(DIRECTORY+'/review.json')).write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError,'artifact changed'):validate_execution(path,cfg,plan,exploratory=True)

    def test_mock_execution_records_ai_authority_and_does_not_enable_human_gold(self):
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{'OPENAI_API_KEY':'fixture-not-live'}),contextlib.redirect_stdout(StringIO()):
            path=Path(td);candidate=fixture_root(path);prepare(path);cfg=load_config(path/CONFIG)
            cases=load_config(path/candidate['case_file'])
            by_request={(c['request'],json.dumps(c['payload'],sort_keys=True)):c['oracle_case_id'] for c in cases}
            class FixtureBackend:
                def generate(self,spec,messages,**kwargs):
                    user=json.loads(messages[1]['content']);fid=by_request[user['request'],json.dumps(user['payload'],sort_keys=True)]
                    answer=independent_expected(fid,user['payload']);props=kwargs['response_schema']['properties']
                    if 'task_type' in props:output={'task_type':'fixture','execution_steps':['fixture']}
                    elif 'expected' in props:output={'expected':answer,'decision':'valid','reason':'fixture'}
                    elif 'tool' in props:raise AssertionError('First balanced job should be C')
                    else:output={'result':answer,'status':'success'}
                    return Reply(json.dumps(output),{'prompt_tokens':1,'completion_tokens':1})
                def close(self):pass
            with patch('src.paper_final.validate_local_digest'),patch('src.backend.urlopen',side_effect=AssertionError('No real network')):
                out,n=run_study(path,cfg,exploratory=True,max_jobs=1,backend_factory=FixtureBackend)
            rows=[json.loads(l) for l in (out/'runs.jsonl').read_text().splitlines()]
            self.assertEqual(n,1);self.assertTrue(rows[0]['oracle_correct'])
            self.assertEqual(rows[0]['review_authority'],'ai_self_review');self.assertFalse(rows[0]['human_reviewed'])
            manifest=load_config(out/'cases.manifest.json')
            self.assertEqual(manifest['evaluation_use'],'exploratory');self.assertFalse(manifest['human_reviewed'])
            self.assertNotIn('delegation_spec',load_config(out/'evaluation_config.json'))


if __name__=='__main__':unittest.main()
