import contextlib
import copy
import csv
from io import BytesIO,StringIO
import json
import os
from pathlib import Path
import shutil
import tempfile
import importlib
import unittest
from unittest.mock import MagicMock,patch
from urllib.error import HTTPError

from scripts.prepare_paper_final import audit,make_cases
from scripts.prepare_paper_final_openai import artifacts
from src.backend import SharedBackend,GroqResponseError,Reply
from src.openai_backend import OpenAIFatalError,OpenAIResponseError
from src.evaluation import bootstrap_pairs,load_config,evaluate
from src.improvement import run_study,study_plan,validate_execution
from src.paper_final import CHECKS,freeze,validate_local_digest
from src.response_contracts import RESULT_WIRE_SCHEMA

ROOT=Path(__file__).resolve().parents[1]


class FixtureBackend:
    """No real network/model; exercise all A-D runner paths on development input."""
    def generate(self,spec,messages,**kw):
        public=json.loads(messages[1]['content']);p=public['payload'];answer=p['a']+p['b']
        props=kw['response_schema']['properties']
        if 'task_type' in props:result={'task_type':'add','execution_steps':['add a and b']}
        elif 'expected' in props:result={'expected':answer,'decision':'valid','reason':'fixture'}
        elif 'executor_type' in props:result={'executor_type':'tool','tool':'add'}
        elif 'tool' in props:result={'tool':'add'}
        else:result={'result':answer,'status':'success'}
        return Reply(json.dumps(result),{'prompt_tokens':1,'completion_tokens':1})
    def close(self):pass


class PaperFinalTests(unittest.TestCase):
    def test_active_plan_uses_openai_only_and_all_groq_entrypoints_are_reference_only(self):
        cfg=load_config(ROOT/'configs/paper_final_openai_candidate.yaml')
        with patch('src.backend.urlopen',side_effect=AssertionError('Groq network forbidden')),patch('src.openai_backend.urlopen',side_effect=AssertionError('OpenAI network forbidden')):
            plan=study_plan(ROOT,cfg)
            providers=set()
            for job in plan['jobs']:
                p=job['profile'];specs=[p] if p.get('provider') else [p['router_model'],p['executor_model'],p['validator_model']]
                providers.update(s['provider'] for s in specs)
            self.assertEqual(providers,{'openai','ollama'})
            with self.assertRaisesRegex(ValueError,'Groq is disabled'):study_plan(ROOT,load_config(ROOT/'configs/paper_final_groq_candidate.yaml'))
            for module,args in [('scripts.run_paper_final_groq',['run']),('scripts.run_groq_experiment',['--execute']),('scripts.test_groq_connection',[])]:
                with patch('sys.argv',[module]+args),contextlib.redirect_stderr(StringIO()),self.assertRaises(SystemExit) as stopped:
                    importlib.import_module(module).main()
                self.assertEqual(stopped.exception.code,2)

    def test_openai_preflight_uses_metadata_gets_without_generating_outputs_or_exposing_key(self):
        module=importlib.import_module('scripts.run_paper_final_openai')
        cfg=load_config(ROOT/'configs/paper_final_openai_candidate.yaml')
        payloads=[{'id':'gpt-6-luna'},{'models':[{'name':'qwen2.5:3b','digest':'fixture-digest'}]},{'version':'fixture-version'}]
        responses=[]
        for data in payloads:
            response=MagicMock();response.__enter__.return_value=response;response.read.return_value=json.dumps(data).encode();responses.append(response)
        with tempfile.TemporaryDirectory() as td,patch.object(module,'ROOT',Path(td)),patch.dict(os.environ,{'OPENAI_API_KEY':'fixture-secret-not-live'}),patch.object(module,'urlopen',side_effect=responses) as network,patch.object(module.shutil,'which',return_value=None):
            saved=module.preflight(cfg);result=json.loads((Path(td)/saved).read_text())
            self.assertEqual(result['openai_model_id'],'gpt-6-luna')
            self.assertNotIn('fixture-secret-not-live',json.dumps(result))
            request=network.call_args_list[0].args[0]
            self.assertEqual(request.get_method(),'GET')
            self.assertEqual(request.full_url,'https://api.openai.com/v1/models/gpt-6-luna')
            self.assertEqual(network.call_count,3)

    def test_candidates_are_verified_and_private_labels_are_absent_from_public_payload(self):
        cases,answers,rules=make_cases();report=audit(ROOT,cases,answers,rules)
        self.assertEqual(report['oracle_checks'],90);self.assertEqual(report['tool_checks'],90)
        self.assertEqual(report['exact_request_payload_overlap'],0)
        self.assertEqual(len(report['payload_reused_case_ids']),11)
        for c in cases:
            self.assertNotIn('expected',c['payload']);self.assertNotIn('operation',c['payload'])
        answers[cases[0]['case_id']]['expected']=0
        with self.assertRaisesRegex(ValueError,'Authored answer/Oracle'):audit(ROOT,cases,answers,rules)

    def test_final_plan_is_5400_balanced_and_cannot_leak_through_smoke_or_exploratory(self):
        cfg=load_config(ROOT/'configs/paper_final_openai_candidate.yaml')
        with patch('src.backend.urlopen',side_effect=AssertionError('no network')):
            plan=study_plan(ROOT,cfg)
            self.assertEqual(len(plan['jobs']),5400)
            with self.assertRaisesRegex(ValueError,'Human review'):validate_execution(ROOT,cfg,plan)
            with self.assertRaisesRegex(ValueError,'Held-out'):study_plan(ROOT,cfg,smoke=True)
            with self.assertRaisesRegex(ValueError,'Held-out'):study_plan(ROOT,cfg,exploratory=True)
            with self.assertRaises(ValueError):run_study(ROOT,cfg,backend_factory=lambda: (_ for _ in ()).throw(AssertionError('backend loaded')))
        for i in range(0,len(plan['jobs']),2):
            a,b=plan['jobs'][i:i+2]
            self.assertEqual((a['case']['case_id'],a['repeat_id'],a['profile']['model']),(b['case']['case_id'],b['repeat_id'],b['profile']['model']))
            self.assertNotEqual(a['condition']['version'],b['condition']['version'])
            self.assertEqual(a['condition']['version'],'baseline-no-repair' if i//2%2==0 else 'format-repair-v1')
        with self.assertRaisesRegex(ValueError,'Groq is disabled'):study_plan(ROOT,load_config(ROOT/'configs/improvement_groq_stopped.yaml'))

    def test_development_smoke_runs_all_12_paths_and_resume_does_not_duplicate(self):
        cfg=load_config(ROOT/'configs/paper_final_openai_development.yaml')
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{'OPENAI_API_KEY':'fixture-not-live'}),contextlib.redirect_stdout(StringIO()):
            cfg['output_root']=td
            with patch('src.backend.urlopen',side_effect=AssertionError('real network forbidden')):
                out,n=run_study(ROOT,cfg,smoke=True,backend_factory=FixtureBackend)
                self.assertEqual(n,12)
                rows=[json.loads(l) for l in (out/'runs.jsonl').read_text().splitlines()]
                self.assertTrue(all(r['oracle_correct'] for r in rows))
                self.assertTrue(all(r['case_id'].startswith('E-') for r in rows))
                _,n=run_study(ROOT,cfg,smoke=True,resume=True,backend_factory=FixtureBackend)
                self.assertEqual(n,0)
                self.assertEqual(len((out/'runs.jsonl').read_text().splitlines()),12)
                analysis=load_config(out/'evaluation_config.json')
                analysis.update(analysis_id='fixture-balanced-analysis',output_root=str(Path(td)/'analysis'),bootstrap_iterations=100)
                analyzed,_=evaluate(ROOT,analysis)
                with (analyzed/'condition_summary.csv').open(encoding='utf-8-sig') as f:conditions=list(csv.DictReader(f))
                ids={r['condition_id']:r['run_id'] for r in conditions}
                with (analyzed/'paired_comparisons.csv').open(encoding='utf-8-sig') as f:paired=list(csv.DictReader(f))
                self.assertEqual(len(paired),6)
                self.assertTrue(all('baseline-no-repair' in ids[r['left_condition']] and 'format-repair-v1' in ids[r['right_condition']] for r in paired))
                self.assertTrue(all(r['population']=='same_attempted_units' and r['paired_n']=='1' for r in paired))

    def test_groq_strict_body_telemetry_incomplete_and_refusal(self):
        spec=load_config(ROOT/'config/paper_final_groq_group_a.json')['models'][0]
        data=dict(id='fixture-response',model='openai/gpt-oss-120b',choices=[dict(finish_reason='stop',message=dict(role='assistant',content='{"result":3,"status":"success"}'))],usage=dict(prompt_tokens=12,completion_tokens=7))
        response=MagicMock();response.__enter__.return_value=response
        def invoke(d):
            response.read.return_value=json.dumps(d).encode()
            return SharedBackend().generate(spec,[],response_schema=RESULT_WIRE_SCHEMA)
        with patch.dict(os.environ,{'GROQ_API_KEY':'fixture-secret'}),patch('src.backend.time.sleep') as sleep,patch('src.backend.urlopen',return_value=response) as network:
            reply=invoke(data);body=json.loads(network.call_args.args[0].data)
            self.assertEqual(body['temperature'],0)
            self.assertTrue(body['response_format']['json_schema']['strict'])
            self.assertEqual(body['response_format']['json_schema']['schema'],RESULT_WIRE_SCHEMA)
            self.assertIsNone(reply.usage['_response_settings']['temperature_confirmed'])
            self.assertNotIn('fixture-secret',json.dumps(reply.usage));sleep.assert_called_with(4.0)
            data['choices'][0]['finish_reason']='length'
            with self.assertRaises(GroqResponseError) as caught:invoke(data)
            self.assertTrue(caught.exception.format_repairable)
            self.assertEqual(caught.exception.usage['completion_tokens'],7)
            data['choices'][0].update(finish_reason='stop',message={'refusal':'fixture refusal'})
            with self.assertRaises(GroqResponseError) as caught:invoke(data)
            self.assertTrue(caught.exception.request_rejected)
            self.assertFalse(caught.exception.format_repairable)

    def test_explicit_groq_prompt_rejection_is_not_http_retried(self):
        error=HTTPError('https://api.groq.com',400,'Bad Request',{},BytesIO(b'{"error":{"code":"invalid_prompt","message":"rejected"}}'))
        with patch.dict(os.environ,{'GROQ_API_KEY':'fixture'}),patch('src.backend.time.sleep'),patch('src.backend.urlopen',side_effect=error) as network:
            with self.assertRaises(Exception) as caught:SharedBackend().generate({'provider':'groq','model':'openai/gpt-oss-120b'},[])
            self.assertTrue(caught.exception.request_rejected);self.assertEqual(network.call_count,1)
        error.close()

    def test_rejected_case_is_not_sent_again_across_profiles_and_fatal_http_stops(self):
        class Reject(FixtureBackend):
            calls=0
            def generate(self,*args,**kwargs):
                self.calls+=1
                error=OpenAIResponseError('fixture rejection');error.request_rejected=True;error.usage=dict(prompt_tokens=1,completion_tokens=0)
                raise error
        class Fatal(FixtureBackend):
            def generate(self,*args,**kwargs):raise OpenAIFatalError(401,'invalid_api_key','fixture key failure')
        cfg=load_config(ROOT/'configs/paper_final_openai_development.yaml')
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{'OPENAI_API_KEY':'fixture-only'}),contextlib.redirect_stdout(StringIO()):
            cfg['output_root']=td;backend=Reject()
            out,n=run_study(ROOT,cfg,smoke=True,backend_factory=lambda:backend)
            rows=[json.loads(l) for l in (out/'runs.jsonl').read_text().splitlines()]
            self.assertEqual(n,12);self.assertEqual(backend.calls,1)
            self.assertEqual(sum(r.get('not_executed_due_to_provider_rejection') is True for r in rows),11)
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{'OPENAI_API_KEY':'fixture-only'}),contextlib.redirect_stdout(StringIO()):
            cfg['output_root']=td
            with self.assertRaises(OpenAIFatalError):run_study(ROOT,cfg,smoke=True,backend_factory=Fatal)
            path=Path(td)/(cfg['study_id']+'-smoke')/'runs.jsonl'
            self.assertEqual(len(path.read_text().splitlines()),1)

    def test_same_attempted_population_pairs_both_rates_and_interval(self):
        def r(cid,correct,skip=False):return dict(case_id=cid,repeat_id=1,case_hash=cid,function_id='C01' if cid=='one' else 'C02',oracle_correct=correct,not_executed_due_to_provider_rejection=skip)
        left=[r('one',False),r('two',True),r('three',False,True)]
        right=[r('one',True),r('two',True),r('three',False,True)]
        x=bootstrap_pairs(left,right,population='same_attempted_units',iterations=100,seed=42)
        self.assertEqual(x['paired_n'],2);self.assertEqual(x['left_common_accuracy'],.5);self.assertEqual(x['right_common_accuracy'],1)
        self.assertEqual(x['difference_pp'],50)
        right[1]['not_executed_due_to_provider_rejection']=True
        self.assertEqual(bootstrap_pairs(left,right,population='same_attempted_units',iterations=100)['paired_n'],1)

    def test_freeze_requires_all_signatures_then_detects_tampering_and_model_change(self):
        # All signatures below are TEST FIXTURES, written only in a temporary tree.
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);files,_=artifacts(ROOT)
            for name,data in files.items():(root/name).parent.mkdir(parents=True,exist_ok=True);(root/name).write_bytes(data)
            for folder in ('src','scripts'):
                (root/folder).mkdir(exist_ok=True)
                for p in (ROOT/folder).glob('*.py'):shutil.copyfile(p,root/folder/p.name)
            configpath='configs/paper_final_openai_candidate.yaml';cfg=load_config(root/configpath)
            with self.assertRaisesRegex(ValueError,'Human review'):freeze(root,configpath)
            def fill_csv(path,change):
                with path.open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
                for r in rows:change(r)
                with path.open('w',encoding='utf-8-sig',newline='') as f:
                    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
            fill_csv(root/cfg['review_csv'],lambda r:r.update(**{k:'approved' for k in CHECKS},review_status='approved',reviewed_by='TEST FIXTURE ONLY',reviewed_at_kst='2026-11-22T00:00:00+09:00',reuse_decision='retain_with_disclosure',review_notes='TEST FIXTURE ONLY'))
            decision=root/cfg['rejection_decisions_csv'];decision.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/cfg['rejection_decisions_csv'],decision)
            fill_csv(decision,lambda r:r.update(openai_review_decision='historical_only',reason='test fixture only',reviewed_by='TEST FIXTURE ONLY',reviewed_at_kst='2026-11-22T00:00:00+09:00'))
            env=root/cfg['environment_file'];env.parent.mkdir(parents=True,exist_ok=True)
            env.write_text(json.dumps(dict(openai_model_id='gpt-6-luna',ollama_model_digest='fixture-digest',checked_at='fixture')))
            frozen=freeze(root,configpath);fc=load_config(root/frozen);plan=study_plan(root,fc)
            validate_execution(root,fc,plan)
            with self.assertRaises(FileExistsError):freeze(root,configpath)
            (root/'src/oracle.py').write_text('# changed after freeze')
            with self.assertRaisesRegex(ValueError,'Code changed'):validate_execution(root,fc,plan)
            response=MagicMock();response.__enter__.return_value=response
            response.read.return_value=b'{"models":[{"name":"qwen2.5:3b","digest":"different"}]}'
            with patch('urllib.request.urlopen',return_value=response):
                with self.assertRaisesRegex(ValueError,'digest differs'):validate_local_digest(root,fc)


if __name__=='__main__':unittest.main()
