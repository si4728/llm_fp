import copy
import fcntl
import csv
import json
from pathlib import Path
import tempfile
import unittest
import contextlib
import io
from unittest.mock import patch
from unittest.mock import MagicMock
from urllib.error import HTTPError
from io import BytesIO

from src.backend import Reply,SharedBackend,GroqAPIError
from src.evaluation import (bootstrap_pairs, choose_attempts, confusion, evaluate, load_config,
                            metric_row, normalize, result_signature, safe, digest)
from src.improvement import execute_one, run_study, study_plan, validate_execution
from src.logging_store import JSONLLogger

ROOT=Path(__file__).resolve().parents[1]


def row(**kw):
    r=dict(run_id='run',model_id='model',case_id='case',repeat_id=1,experimental_group='A',
           execution_mode='llm_only',oracle_correct=False,executor_parsed={'result':7,'status':'success'},
           total_latency_ms=100,started_at='2026-01-01T00:00:00+00:00',prompt_version='v1')
    r.update(kw)
    return r


def norm(r,file='a.jsonl',line=1):
    x=normalize(r,dict(source_file=file,source_line=line,source_sha256='hash'),{})
    x['dataset_id']='fixture';x['dataset_verified']=True
    return x


class FakeBackend:
    def __init__(self,break_first_executor=False):
        self.break_first_executor=break_first_executor;self.executor_calls=0;self.calls=0
    def generate(self,spec,messages,**kw):
        self.calls+=1
        user=json.loads(messages[1]['content']);payload=user['payload'];answer=payload['a']+payload['b']
        props=kw['response_schema']['properties']
        if 'task_type' in props:
            result={'task_type':'add','execution_steps':['add'],'output_schema':{}}
            if 'output_schema' not in props:result.pop('output_schema')
        elif 'expected' in props:result={'expected':answer,'decision':'valid','reason':'fixture'}
        elif 'executor_type' in props:result={'executor_type':'tool','tool':'add'}
        elif 'tool' in props:result={'tool':'add'}
        else:
            self.executor_calls+=1
            if self.break_first_executor and self.executor_calls==1:return Reply('invalid-json',{})
            result={'result':answer,'status':'success'}
        return Reply(json.dumps(result),{'prompt_tokens':10,'completion_tokens':5,'_provider_request_count':1})
    def close(self):pass


class FinalEvaluationTests(unittest.TestCase):
    def test_saved_attempts_and_exact_cross_file_copy(self):
        a=norm(row(),line=1);b=norm(row(oracle_correct=True,started_at='2026-01-02T00:00:00+00:00'),line=2)
        copy_b=norm(b['_raw'],file='copy.jsonl',line=1)
        first,last,c=choose_attempts([a,b,copy_b],[])
        self.assertFalse(first[0]['oracle_correct']);self.assertTrue(last[0]['oracle_correct'])
        self.assertEqual(c['additional_attempts'],1);self.assertEqual(c['cross_file_copies'],1)

    def test_cross_file_ambiguous_order_is_not_guessed(self):
        a=norm(row(),file='one');b=norm(row(oracle_correct=True),file='two')
        issues=[];first,last,c=choose_attempts([a,b],issues)
        self.assertIsNone(last[0]['oracle_correct']);self.assertEqual(c['ordering_conflicts'],1)
        self.assertTrue(any(i['issue']=='attempt_order_conflict' for i in issues))

    def test_group_collision_is_reported_and_not_merged(self):
        a=norm(row());b=norm(row(experimental_group='B'),line=2)
        issues=[];first,last,_=choose_attempts([a,b],issues)
        self.assertEqual(len(last),2)
        self.assertTrue(any(i['issue']=='key_profile_collision' for i in issues))

    def test_missing_latency_and_tokens_remain_null(self):
        r=norm(row(total_latency_ms=None))
        m=metric_row([r])
        self.assertIsNone(m['latency_ms_mean']);self.assertEqual(m['latency_ms_missing'],1)
        self.assertIsNone(m['prompt_tokens_total'])
        self.assertIn('prompt_tokens',r['missing_reason'])

    def test_identical_wrong_five_times_is_consistent_not_correct(self):
        rows=[norm(row(repeat_id=i)) for i in range(1,6)]
        self.assertEqual(len({result_signature(r) for r in rows}),1)
        self.assertEqual(metric_row(rows)['confirmed_correct_all_attempts'],0)
        rows[-1]['parsed_result']['result']='7'
        self.assertEqual(len({result_signature(r) for r in rows}),2)

    def test_result_signature_preserves_status_order_and_spaces(self):
        def sig(v,status='success'):return result_signature(norm(row(executor_parsed={'result':v,'status':status})))
        self.assertNotEqual(sig(7),sig('7'));self.assertNotEqual(sig([1,2]),sig([2,1]))
        self.assertNotEqual(sig('a '),sig('a'));self.assertNotEqual(sig(7),sig(7,'error'))

    def test_failure_signature_and_ungradable_denominators(self):
        a=norm(row(error_type='TimeoutError',failure_stage='executor'))
        b=norm(row(error_type='TimeoutError',failure_stage='validator'))
        self.assertNotEqual(result_signature(a),result_signature(b))
        m=metric_row([norm(row(oracle_correct=None)),a])
        self.assertEqual(m['ungradable'],1);self.assertEqual(m['attempts'],2)

    def test_confusion_has_explicit_missing_denominators_and_null(self):
        rows=[norm(row(oracle_correct=True,validator_decision='valid')),
              norm(row(oracle_correct=False,validator_decision='valid')),
              norm(row(oracle_correct=False,validator_decision=None))]
        c=confusion(rows)
        self.assertEqual(c['wrong_acceptance_rate'],.5)
        self.assertEqual(c['approved_error_fraction'],.5)
        self.assertEqual(c['validator_missing_or_failed'],1)
        self.assertIsNone(confusion([])['approval_rate'])

    def test_p95_matches_existing_formula(self):
        m=metric_row([norm(row(total_latency_ms=v)) for v in range(1,21)])
        self.assertEqual(m['latency_ms_p95'],20)
        self.assertEqual(m['latency_ms_median'],10.5)

    def test_bootstrap_pairs_functions_deterministically(self):
        left=[];right=[]
        for f in ['f1','f2']:
            for rep in [1,2]:
                a=norm(row(case_id=f,repeat_id=rep));a['function_id']=f
                b=copy.deepcopy(a);b['oracle_correct']=True
                left.append(a);right.append(b)
        first=bootstrap_pairs(left,right,100,7)
        self.assertEqual(first,bootstrap_pairs(left,right,100,7))
        self.assertEqual(first['difference_pp'],100);self.assertEqual(first['cluster_n'],2)
        right[0]['case_hash']='different'
        self.assertEqual(bootstrap_pairs(left,right,100,7)['paired_n'],3)

    def test_redaction(self):
        with patch.dict('os.environ',{'GROQ_API_KEY':'test-secret-123456789'}):
            value=safe({'api_key':'plain','error':'test-secret-123456789 Bearer gsk_123456789abcdef'})
        self.assertNotIn('test-secret',json.dumps(value));self.assertNotIn('plain',json.dumps(value))

    def fixture_root(self,root):
        case={'case_id':'case','oracle_case_id':'C01','request':'add','payload':{'a':1,'b':2},
              'contract':{'variant_type':'normal','expected_type':'integer','expected_status':'success'}}
        data=json.dumps([case]).encode();(root/'cases.json').write_bytes(data)
        (root/'case_manifest.json').write_text(json.dumps({'sha256':digest(data),'dataset_id':'fixture'}))
        (root/'condition.json').write_text(json.dumps({'run_id':'run','models':[{'model':'model'}],
           'experimental_group':'A','execution_mode':'llm_only','prompt_version':'v1'}))
        (root/'results/raw').mkdir(parents=True)
        config={'analysis_id':'audit','case_file':'cases.json','case_manifest':'case_manifest.json','repeats':5,
                'bootstrap_iterations':100,'seed':1,'input_globs':['results/raw/*.jsonl'],
                'campaigns':[{'configs':['condition.json'],'run_id_template':'{base_run_id}'}]}
        return case,config

    def test_audit_damaged_rows_missing_hash_and_reproducibility(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);case,config=self.fixture_root(root)
            valid=row(case_hash=digest(json.dumps(case,ensure_ascii=False,sort_keys=True).encode()))
            p=root/'results/raw/fixture-paper-eval-v1.jsonl'
            p.write_text(json.dumps(valid)+'\nBROKEN\n'+json.dumps(row(repeat_id=2,total_latency_ms=None,oracle_correct=None))+'\n')
            before=p.read_bytes();out,counts=evaluate(root,config)
            self.assertEqual(counts['main_raw_rows'],3);self.assertEqual(counts['normalized_main_rows'],2);self.assertEqual(counts['unexecuted'],3)
            with (out/'integrity.csv').open(encoding='utf-8-sig') as f:issues=list(csv.DictReader(f))
            self.assertTrue({'damaged_json','case_hash_mismatch','missing_latency','ungradable'}<={r['issue'] for r in issues})
            second=dict(config,analysis_id='again');out2,_=evaluate(root,second)
            for p1 in out.glob('*.csv'):self.assertEqual(p1.read_bytes(),(out2/p1.name).read_bytes())
            self.assertEqual(before,p.read_bytes())
            with self.assertRaises(FileExistsError):evaluate(root,config)

    def test_human_spec_requires_review_and_dataset_binding(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);case,cfg=self.fixture_root(root)
            (root/'spec.json').write_text(json.dumps({'reviewed':True,'dataset_sha256':'wrong'}))
            cfg['delegation_spec']='spec.json'
            with self.assertRaises(ValueError):evaluate(root,cfg)

    def test_reviewed_argument_alternatives_are_evaluated_without_oracle_replay(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);case,cfg=self.fixture_root(root)
            spec={'reviewed':True,'reviewed_by':'fixture reviewer','dataset_sha256':digest((root/'cases.json').read_bytes()),
                  'rules':{'case':{'allowed_functions':['add'],'arguments_by_function':{'add':[{'a':1,'b':2},{'a':2,'b':1}]},'allowed_routes':['tool']}}}
            (root/'spec.json').write_text(json.dumps(spec));cfg['delegation_spec']='spec.json'
            r=row(case_hash=digest(json.dumps(case,ensure_ascii=False,sort_keys=True).encode()),
                  selected_route={'executor_type':'tool','tool':'add','arguments':{'a':2,'b':1}})
            (root/'results/raw/final-paper-eval-v1.jsonl').write_text(json.dumps(r)+'\n')
            out,_=evaluate(root,cfg)
            with (out/'route_summary.csv').open(encoding='utf-8-sig') as f:routes=list(csv.DictReader(f))
            self.assertTrue(all(r['human_binding_accuracy']=='1.0' and r['human_function_accuracy']=='1.0' for r in routes))

    def test_new_calls_only_openai_or_local_and_no_network_on_plan(self):
        cfg=load_config(ROOT/'configs/improvement.yaml')
        with patch('src.backend.urlopen',side_effect=AssertionError('network call')):
            plan=study_plan(ROOT,cfg,True)
        self.assertEqual(len(plan['jobs']),12)
        self.assertTrue(all(spec.get('provider')!='gemini' for j in plan['jobs'] for spec in __import__('src.improvement',fromlist=['role_specs']).role_specs(j['profile']).values()))

    def test_full_execution_rejects_development_exposed_data(self):
        cfg=load_config(ROOT/'configs/improvement.yaml')
        with self.assertRaises(ValueError):run_study(ROOT,cfg,backend_factory=lambda: (_ for _ in ()).throw(AssertionError('must not load backend')))

    def test_all_new_modes_mock_smoke_and_resume(self):
        cfg=load_config(ROOT/'configs/improvement.yaml')
        with tempfile.TemporaryDirectory() as td, patch.dict('os.environ',{'OPENAI_API_KEY':'fixture-key-not-live'}):
            cfg['output_root']=td
            out,n=run_study(ROOT,cfg,smoke=True,backend_factory=FakeBackend)
            self.assertEqual(n,12)
            records=[json.loads(l) for l in (out/'runs.jsonl').read_text().splitlines()]
            self.assertTrue(all(r['oracle_correct'] for r in records))
            self.assertEqual({r['experimental_group'] for r in records},{'A','B','C','D'})
            _,n=run_study(ROOT,cfg,smoke=True,resume=True,backend_factory=FakeBackend)
            self.assertEqual(n,0)
            self.assertTrue(all(r['code_revision'] and r['role_model_ids'] for r in records))
            self.assertNotIn('fixture-key-not-live',(out/'runs.jsonl').read_text())
            evaluation_config=load_config(out/'evaluation_config.json')
            evaluation_config['analysis_id']='mock-study-audit'
            evaluation_config['output_root']=td+'/analysis'
            analysis,counts=evaluate(ROOT,evaluation_config)
            self.assertEqual(counts['unique_latest_keys'],12)
            self.assertEqual(counts['unexecuted'],0)

    def test_new_pipeline_preserves_first_executor_failure_and_recovery(self):
        cfg=load_config(ROOT/'configs/improvement.yaml');plan=study_plan(ROOT,cfg,True)
        job=next(j for j in plan['jobs'] if j['condition']['version']=='format-repair-v1' and j['condition']['group']=='A')
        with tempfile.TemporaryDirectory() as td:
            logger=JSONLLogger(Path(td)/'events.jsonl')
            r,error=execute_one(FakeBackend(True),job,{'run_id':'fixture','model_id':job['profile']['model'],'case_id':job['case']['case_id'],'repeat_id':1,'attempt_id':1},logger,'fixturehash')
            self.assertIsNone(error);self.assertTrue(r['oracle_correct'])
            self.assertFalse(r['first_executor_response_correct']);self.assertTrue(r['recovered_by_repair'])
            self.assertIsNone(r['first_model_response_correct']);self.assertEqual(r['semantic_repair_calls'],1)
            self.assertTrue(r['response_trace'][1]['raw_response']=='invalid-json')

    def test_failed_saved_attempt_resumes_with_incremented_attempt_id(self):
        cfg=load_config(ROOT/'configs/improvement.yaml')
        with tempfile.TemporaryDirectory() as td, patch.dict('os.environ',{'OPENAI_API_KEY':'fixture-key-not-live'}):
            cfg['output_root']=td
            out,n=run_study(ROOT,cfg,smoke=True,max_jobs=1,backend_factory=lambda:FakeBackend(True))
            first=json.loads((out/'runs.jsonl').read_text().splitlines()[0])
            self.assertEqual(first['attempt_id'],1);self.assertIsNotNone(first['error_type'])
            out,n=run_study(ROOT,cfg,smoke=True,resume=True,max_jobs=1,backend_factory=FakeBackend)
            last=json.loads((out/'runs.jsonl').read_text().splitlines()[-1])
            self.assertEqual(last['attempt_id'],2);self.assertTrue(last['oracle_correct'])

    def test_interrupt_is_saved_before_resume(self):
        class Interrupted(FakeBackend):
            def generate(self,*args,**kwargs):raise KeyboardInterrupt('fixture interruption')
        cfg=load_config(ROOT/'configs/improvement.yaml')
        with tempfile.TemporaryDirectory() as td, patch.dict('os.environ',{'OPENAI_API_KEY':'fixture-key-not-live'}):
            cfg['output_root']=td
            with self.assertRaises(KeyboardInterrupt):run_study(ROOT,cfg,smoke=True,backend_factory=Interrupted)
            out,n=run_study(ROOT,cfg,smoke=True,resume=True,max_jobs=1,backend_factory=FakeBackend)
            records=[json.loads(l) for l in (out/'runs.jsonl').read_text().splitlines()]
            self.assertEqual(records[0]['error_type'],'KeyboardInterrupt')
            self.assertEqual(records[1]['attempt_id'],2)

    def test_new_external_gemini_profile_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            bad=load_config(ROOT/'config/groq_group_a_llm_only.json')
            bad['models'][0]['provider']='gemini'
            path=Path(td)/'bad.json';path.write_text(json.dumps(bad))
            cfg=load_config(ROOT/'configs/improvement.yaml');cfg['condition_configs']=[str(path)]
            with self.assertRaises(ValueError):study_plan(ROOT,cfg,True)

    def test_groq_http_attempt_events_and_key_redaction(self):
        response=MagicMock();response.__enter__.return_value=response
        response.read.return_value=b'{"choices":[{"message":{"content":"OK"}}],"usage":{}}'
        failure=HTTPError('https://example.invalid',429,'limit',{'Retry-After':'1'},BytesIO(b'{}'))
        events=[];backend=SharedBackend();backend.event_sink=events.append
        with patch.dict('os.environ',{'GROQ_API_KEY':'fixture-secret-key'}),patch('src.backend.time.sleep'),patch('src.backend.urlopen',side_effect=[failure,response]):
            backend.generate({'model':'test','provider':'groq','max_retries':1},[])
        self.assertEqual(sum(e['event']=='http_request_started' for e in events),2)
        self.assertEqual(sum(e['event']=='retry_wait' for e in events),1)
        self.assertEqual(sum(e['event']=='http_request_failed' for e in events),1)
        failure.close()
        failure=HTTPError('https://example.invalid',400,'bad',{},BytesIO(b'{"error":{"message":"fixture-secret-key"}}'))
        with patch.dict('os.environ',{'GROQ_API_KEY':'fixture-secret-key'}),patch('src.backend.time.sleep'),patch('src.backend.urlopen',side_effect=failure):
            with self.assertRaises(GroqAPIError) as caught:backend.generate({'model':'test','provider':'groq'},[])
            self.assertNotIn('fixture-secret-key',str(caught.exception))
        failure.close()

    def test_concurrent_resume_is_locked_before_backend_load(self):
        cfg=load_config(ROOT/'configs/improvement.yaml')
        with tempfile.TemporaryDirectory() as td,patch.dict('os.environ',{'OPENAI_API_KEY':'fixture-key-not-live'}):
            cfg['output_root']=td
            folder=Path(td)/(cfg['study_id']+'-smoke');folder.mkdir()
            with (folder/'.execution.lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with self.assertRaises(RuntimeError):run_study(ROOT,cfg,smoke=True,backend_factory=FakeBackend)

    def test_exploratory_plan_has_separate_ids_and_preserves_review_state(self):
        cfg=load_config(ROOT/'configs/improvement_unseen.yaml')
        before=copy.deepcopy(cfg)
        plan=study_plan(ROOT,cfg,exploratory=True)
        self.assertEqual(plan['study_id'],cfg['study_id']+'-exploratory')
        self.assertEqual(plan['evaluation_use'],'exploratory')
        self.assertEqual(len(plan['jobs']),5400)
        self.assertTrue(all('-exploratory-' in j['condition']['run_id'] for j in plan['jobs']))
        self.assertEqual(cfg,before)
        with self.assertRaisesRegex(ValueError,'--exploratory'):
            validate_execution(ROOT,cfg,study_plan(ROOT,cfg))
        validate_execution(ROOT,cfg,plan,exploratory=True)

    def test_exploratory_mock_execution_resume_and_analysis_are_labeled(self):
        cfg=load_config(ROOT/'configs/improvement_unseen.yaml')
        cfg['cases_per_function']=1;cfg['repeats']=1
        cfg['condition_configs']=['config/openai_group_a_llm_only.json']
        cfg['versions']=cfg['versions'][:1]
        with tempfile.TemporaryDirectory() as td,patch.dict('os.environ',{'OPENAI_API_KEY':'fixture-key-not-live'}):
            cfg['output_root']=td
            out,n=run_study(ROOT,cfg,exploratory=True,max_jobs=1,backend_factory=FakeBackend)
            self.assertEqual(n,1)
            self.assertTrue(out.name.endswith('-exploratory'))
            manifest=load_config(out/'manifest.json')
            self.assertEqual(manifest['evaluation_use'],'exploratory')
            self.assertEqual(manifest['dataset_status'],cfg['dataset_status'])
            self.assertIsNone(manifest['reviewed_by'])
            self.assertIsNone(cfg['reviewed_by'])
            out,n=run_study(ROOT,cfg,exploratory=True,resume=True,max_jobs=1,backend_factory=FakeBackend)
            records=[json.loads(line) for line in (out/'runs.jsonl').read_text().splitlines()]
            self.assertEqual(len(records),2)
            self.assertNotEqual(records[0]['case_id'],records[1]['case_id'])
            self.assertTrue(all(r['evaluation_use']=='exploratory' and r['reviewed_by'] is None for r in records))
            analysis_cfg=load_config(out/'evaluation_config.json')
            analysis_cfg['output_root']=td+'/analysis'
            analysis,counts=evaluate(ROOT,analysis_cfg,audit_only=True)
            self.assertEqual(counts['unique_latest_keys'],2)
            self.assertIn('이 결과는 탐색 실험입니다',(analysis/'summary.md').read_text())

    def test_cli_pending_review_message_has_action_without_traceback(self):
        from scripts.run_improvement_evaluation import main
        cfg=load_config(ROOT/'configs/improvement_unseen.yaml')
        cfg.update(dataset_status='frozen_candidate_pending_human_review',reviewed_by=None)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'pending.json';path.write_text(json.dumps(cfg))
            stderr=io.StringIO()
            with patch('sys.argv',['run_improvement_evaluation.py','--config',str(path),'--execute']),contextlib.redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as caught:main()
            self.assertEqual(caught.exception.code,2)
            self.assertIn('--exploratory --execute',stderr.getvalue())
            self.assertNotIn('Traceback',stderr.getvalue())

    def test_exploratory_still_requires_valid_hash_and_allowed_provider(self):
        cfg=load_config(ROOT/'configs/improvement_unseen.yaml')
        cfg['case_sha256']='bad-hash'
        with self.assertRaisesRegex(ValueError,'hash'):
            study_plan(ROOT,cfg,exploratory=True)
        with tempfile.TemporaryDirectory() as td:
            bad=load_config(ROOT/'config/groq_group_a_llm_only.json')
            bad['models'][0]['provider']='gemini'
            path=Path(td)/'bad.json';path.write_text(json.dumps(bad))
            cfg=load_config(ROOT/'configs/improvement_unseen.yaml');cfg['condition_configs']=[str(path)]
            with self.assertRaisesRegex(ValueError,'OpenAI'):
                study_plan(ROOT,cfg,exploratory=True)


if __name__=='__main__':unittest.main()
