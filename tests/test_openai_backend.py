import copy
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from src.backend import SharedBackend
from src.evaluation import load_config
from src.improvement import role_specs, run_study, study_plan, request_rejected, compatible_resume_patch
from src.evaluation import digest
from src.openai_backend import OpenAIFatalError, OpenAIResponseError, OpenAIPromptRejected, response_text, retry_after

ROOT = Path(__file__).resolve().parents[1]
KEY = 'fixture-openai-key-never-live'


def reply(text='{"result":385,"status":"success"}', usage=True):
    data = {'id':'resp_fixture','model':'gpt-6-luna','status':'completed',
            'output':[{'type':'reasoning','summary':[]},
                      {'type':'message','content':[{'type':'output_text','text':text}]}]}
    if usage: data['usage'] = {'input_tokens':100,'output_tokens':20,'total_tokens':120,
                             'output_tokens_details':{'reasoning_tokens':0}}
    response = MagicMock()
    response.__enter__.return_value = response
    response.read.return_value = json.dumps(data).encode()
    response.headers = {'x-request-id':'req_fixture'}
    return response


class OpenAIBackendTests(unittest.TestCase):
    def spec(self):
        return load_config(ROOT/'config/openai_group_a_llm_only.json')['models'][0]

    def test_requires_openai_key_without_groq_fallback(self):
        with patch.dict(os.environ,{'GROQ_API_KEY':'fixture-groq-key'},clear=True),patch('src.openai_backend.urlopen') as network:
            with self.assertRaisesRegex(RuntimeError,'OPENAI_API_KEY'):
                SharedBackend().generate(self.spec(),[])
            network.assert_not_called()

    def test_responses_auth_parameters_output_and_token_mapping_without_fixed_wait(self):
        events=[];backend=SharedBackend();backend.event_sink=events.append
        messages=[{'role':'user','content':'Return JSON for adding two numbers'}]
        with patch.dict(os.environ,{'OPENAI_API_KEY':KEY},clear=True),patch('src.openai_backend.urlopen',return_value=reply()) as network,patch('src.openai_backend.time.sleep') as sleep:
            value=backend.generate(self.spec(),messages,temperature=0,max_tokens=256,response_schema={'type':'object'})
            request=network.call_args.args[0];body=json.loads(request.data)
            self.assertEqual(request.full_url,'https://api.openai.com/v1/responses')
            self.assertEqual(request.get_header('Authorization'),'Bearer '+KEY)
            self.assertEqual(body['model'],'gpt-6-luna')
            self.assertEqual(body['input'],messages)
            self.assertFalse(body['store'])
            self.assertEqual(body['reasoning'],{'effort':'none'})
            self.assertNotIn('temperature',body)
            self.assertNotIn('include_reasoning',body)
            self.assertNotIn('response_format',body)
            self.assertEqual(body['max_output_tokens'],512)
            sleep.assert_not_called()
            self.assertEqual(json.loads(value.content)['result'],385)
            self.assertEqual(value.usage['prompt_tokens'],100)
            self.assertEqual(value.usage['completion_tokens'],20)
            self.assertEqual(value.usage['_provider_request_count'],1)
            self.assertIsNone(value.usage['_effective_settings']['temperature'])
            self.assertNotIn(KEY,json.dumps(events))

    def test_429_honors_server_delay_and_records_actual_wait(self):
        spec=self.spec();spec.update(max_retries=1,max_retry_delay_seconds=1,retry_jitter_seconds=0)
        failure=HTTPError('https://api.openai.com/v1/responses',429,'limit',{'Retry-After':'120'},BytesIO(b'{"error":{"code":"rate_limit_exceeded","message":"wait"}}'))
        clock=[0.0];events=[];backend=SharedBackend();backend.event_sink=events.append
        def sleep(seconds):clock[0]+=seconds
        with patch.dict(os.environ,{'OPENAI_API_KEY':KEY},clear=True),patch('src.openai_backend.urlopen',side_effect=[failure,reply()]),patch('src.openai_backend.time.sleep',side_effect=sleep) as wait,patch('src.openai_backend.time.perf_counter',side_effect=lambda:clock[0]):
            value=backend.generate(spec,[])
            self.assertEqual(wait.call_args.args[0],120)
            self.assertEqual(value.usage['_retry_wait_ms'],120000)
            self.assertEqual(value.usage['_provider_request_count'],2)
            self.assertEqual(sum(e['event']=='http_request_started' for e in events),2)
            self.assertTrue(any(e['event']=='retry_wait_started' for e in events))
        failure.close()

    def test_fatal_auth_model_and_billing_errors_stop_without_retry_or_key_exposure(self):
        for status,code in ((401,'invalid_api_key'),(404,'model_not_found'),(429,'insufficient_quota')):
            with self.subTest(status=status):
                failure=HTTPError('https://api.openai.com/v1/responses',status,'error',{},BytesIO(json.dumps({'error':{'code':code,'message':'secret '+KEY}}).encode()))
                with patch.dict(os.environ,{'OPENAI_API_KEY':KEY},clear=True),patch('src.openai_backend.urlopen',side_effect=failure) as network,patch('src.openai_backend.time.sleep') as sleep:
                    with self.assertRaises(OpenAIFatalError) as caught:
                        SharedBackend().generate(self.spec(),[])
                    self.assertNotIn(KEY,str(caught.exception))
                    self.assertEqual(network.call_count,1)
                    sleep.assert_not_called()
                failure.close()

    def test_incomplete_refusal_and_missing_text_are_not_accepted_as_answers(self):
        for data in ({'status':'incomplete','incomplete_details':{'reason':'max_output_tokens'}},
                     {'status':'completed','output':[{'type':'message','content':[{'type':'refusal'}]}]},
                     {'status':'completed','output':[{'type':'reasoning'}]}):
            with self.assertRaises(OpenAIResponseError):response_text(data)

    def test_missing_token_usage_remains_null_and_json_mode_uses_responses_shape(self):
        spec=self.spec();spec['use_json_object']=True
        with patch.dict(os.environ,{'OPENAI_API_KEY':KEY},clear=True),patch('src.openai_backend.urlopen',return_value=reply(usage=False)) as network:
            value=SharedBackend().generate(spec,[],response_schema={'type':'object'})
            body=json.loads(network.call_args.args[0].data)
            self.assertEqual(body['text']['format'],{'type':'json_object'})
            self.assertIsNone(value.usage['prompt_tokens'])
            self.assertIsNone(value.usage['completion_tokens'])

    def test_incomplete_transport_preserves_known_usage_but_never_marks_correct(self):
        response=reply()
        data=json.loads(response.read.return_value)
        data.update(status='incomplete',incomplete_details={'reason':'max_output_tokens'})
        response.read.return_value=json.dumps(data).encode()
        cfg=load_config(ROOT/'configs/improvement_openai_unstructured.yaml')
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{'OPENAI_API_KEY':KEY},clear=True),patch('src.openai_backend.urlopen',return_value=response):
            cfg['output_root']=td
            out,n=run_study(ROOT,cfg,smoke=True,max_jobs=1)
            record=json.loads((out/'runs.jsonl').read_text().splitlines()[0])
            self.assertFalse(record['oracle_correct'])
            self.assertEqual(record['error_type'],'OpenAIResponseError')
            self.assertEqual(record['prompt_tokens'],100)
            self.assertEqual(record['completion_tokens'],20)
            self.assertEqual(record['response_trace'][0]['applied_request_settings']['model'],'gpt-6-luna')

    def test_unknown_endpoint_cannot_receive_openai_credentials(self):
        spec=self.spec();spec['base_url']='https://api.groq.com/openai/v1'
        with patch.dict(os.environ,{'OPENAI_API_KEY':KEY},clear=True),patch('src.openai_backend.urlopen') as network:
            with self.assertRaisesRegex(ValueError,'api.openai.com'):
                SharedBackend().generate(spec,[])
            network.assert_not_called()

    def test_retry_after_delta_milliseconds_and_invalid_values(self):
        self.assertEqual(retry_after({'retry-after-ms':'2500'}),2.5)
        self.assertEqual(retry_after({'Retry-After':'6','retry-after-ms':'5000'}),6)
        self.assertIsNone(retry_after({'Retry-After':'nan'}))
        self.assertIsNone(retry_after({'Retry-After':'invalid'}))

    def test_default_plan_is_openai_5400_and_old_groq_configuration_is_disabled(self):
        cfg=load_config(ROOT/'configs/improvement.yaml')
        self.assertEqual(cfg,load_config(ROOT/'configs/improvement_openai.yaml'))
        self.assertEqual(cfg,load_config(ROOT/'configs/improvement_unseen.yaml'))
        with patch('src.openai_backend.urlopen',side_effect=AssertionError('plan must be offline')):
            plan=study_plan(ROOT,cfg,exploratory=True)
        self.assertEqual(len(plan['jobs']),5400)
        self.assertIn('openai-gpt-6-luna',plan['study_id'])
        specs=[s for j in plan['jobs'] for s in role_specs(j['profile']).values()]
        self.assertTrue(all(s['provider'] in ('openai','ollama','llama_cpp') for s in specs))
        old=load_config(ROOT/'configs/improvement_groq_stopped.yaml')
        with self.assertRaisesRegex(ValueError,'Groq is disabled'):
            study_plan(ROOT,old,exploratory=True)

    def test_openai_real_transport_fixture_counts_calls_and_stops_fatal_run_safely(self):
        cfg=load_config(ROOT/'configs/improvement_openai_unstructured.yaml')
        responses=[reply('{"task_type":"add","execution_steps":["add"],"output_schema":{}}'),
                   reply(), reply('{"expected":385,"decision":"valid","reason":"fixture"}')]
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{'OPENAI_API_KEY':KEY},clear=True),patch('src.openai_backend.urlopen',side_effect=responses):
            cfg['output_root']=td
            out,n=run_study(ROOT,cfg,smoke=True,max_jobs=1)
            self.assertEqual(n,1)
            record=json.loads((out/'runs.jsonl').read_text().splitlines()[0])
            self.assertEqual(record['provider_request_count'],3)
            self.assertEqual(record['logical_llm_call_count'],3)
            self.assertEqual(record['http_retries'],0)
            self.assertTrue(record['oracle_correct'])
            self.assertEqual(record['prompt_tokens'],300)
            self.assertTrue(all(c['response_model_id']=='gpt-6-luna' for c in record['response_trace']))
            self.assertNotIn(KEY,(out/'runs.jsonl').read_text())
        failure=HTTPError('https://api.openai.com/v1/responses',401,'auth',{},BytesIO(json.dumps({'error':{'code':'invalid_api_key','message':KEY}}).encode()))
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{'OPENAI_API_KEY':KEY},clear=True),patch('src.openai_backend.urlopen',side_effect=failure) as network:
            cfg['output_root']=td
            with self.assertRaises(OpenAIFatalError):run_study(ROOT,cfg,exploratory=True)
            files=list(Path(td).glob('*/runs.jsonl'))
            self.assertEqual(len(files),1)
            records=[json.loads(l) for l in files[0].read_text().splitlines()]
            self.assertEqual(len(records),1)
            self.assertEqual(records[0]['error_type'],'OpenAIFatalError')
            self.assertEqual(records[0]['provider_request_count'],1)
            self.assertEqual(network.call_count,1)
            self.assertNotIn(KEY,files[0].read_text())
        failure.close()

    def test_rejected_prompt_is_not_retried_and_other_cases_can_continue(self):
        failure=HTTPError('https://api.openai.com/v1/responses',400,'blocked',{},BytesIO(b'{"error":{"code":"invalid_prompt","message":"provider rejected request"}}'))
        events=[];backend=SharedBackend();backend.event_sink=events.append
        with patch.dict(os.environ,{'OPENAI_API_KEY':KEY},clear=True),patch('src.openai_backend.urlopen',side_effect=failure) as network,patch('src.openai_backend.time.sleep') as sleep:
            with self.assertRaises(OpenAIPromptRejected) as caught:backend.generate(self.spec(),[])
            self.assertTrue(caught.exception.request_rejected)
            self.assertNotIsInstance(caught.exception,OpenAIFatalError)
            self.assertEqual(network.call_count,1)
            sleep.assert_not_called()
        failure.close()
        legacy={'response_trace':[{'transport_events':[{'event':'http_request_failed','status':400,'error_code':'invalid_prompt'}]}]}
        self.assertTrue(request_rejected(legacy))
        self.assertFalse(request_rejected({'response_trace':[{'transport_events':[{'event':'http_request_failed','status':400,'error_code':'invalid_request_error'}]}]}))

    def test_blocked_case_repeats_are_saved_as_unexecuted_and_resume_never_resends(self):
        failure=HTTPError('https://api.openai.com/v1/responses',400,'blocked',{},BytesIO(b'{"error":{"code":"invalid_prompt","message":"provider rejected request"}}'))
        cfg=load_config(ROOT/'configs/improvement_openai_unstructured.yaml')
        cases=json.loads((ROOT/cfg['case_file']).read_text())[:2]
        success=[reply('{"task_type":"add","execution_steps":["add"],"output_schema":{}}'),
                 reply('{"result":170,"status":"success"}'),reply('{"expected":170,"decision":"valid","reason":"fixture"}')]
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{'OPENAI_API_KEY':KEY},clear=True),patch('src.openai_backend.urlopen',side_effect=[failure]+success+success) as network:
            data=(json.dumps(cases,ensure_ascii=False)+'\n').encode()
            path=Path(td)/'two.json';path.write_bytes(data)
            cfg.update(case_file=str(path),case_sha256=digest(data),cases_per_function=2,repeats=2,
                       versions=cfg['versions'][:1],condition_configs=['config/openai_group_a_llm_only.json'],output_root=td)
            out,n=run_study(ROOT,cfg,exploratory=True,max_jobs=3)
            self.assertEqual(n,3)
            records=[json.loads(l) for l in (out/'runs.jsonl').read_text().splitlines()]
            self.assertEqual(records[0]['error_type'],'OpenAIPromptRejected')
            self.assertEqual(records[1]['error_type'],'ProviderRejectedCaseSkipped')
            self.assertEqual(records[1]['provider_request_count'],0)
            self.assertIsNone(records[1]['total_latency_ms'])
            self.assertIsNone(records[1]['prompt_tokens'])
            self.assertTrue(records[2]['oracle_correct'])
            self.assertEqual(network.call_count,4)
            _,n=run_study(ROOT,cfg,exploratory=True,resume=True)
            self.assertEqual(n,1)
            self.assertEqual(network.call_count,7)
            self.assertEqual(len((out/'runs.jsonl').read_text().splitlines()),4)
        failure.close()

    def test_compatible_resume_patch_accepts_only_exact_pinned_hashes_and_paths(self):
        old={'code_revision':'old-revision','source_code_sha256':{'src/openai_backend.py':'a','src/improvement.py':'b','src/planner.py':'unchanged'}}
        hashes={'src/openai_backend.py':'new-a','src/improvement.py':'new-b','src/planner.py':'unchanged'}
        patch_data={'patch_id':'fixture-transport-fix','reason':'error handling only',
                    'from_code_revision':'old-revision','to_code_revision':'new-revision',
                    'changed_paths':['src/openai_backend.py','src/improvement.py']}
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)/'configs';folder.mkdir()
            (folder/'openai_transport_resume_patch.json').write_text(json.dumps(patch_data))
            approved=compatible_resume_patch(td,old,'new-revision',hashes)
            self.assertEqual(approved['previous_source_code_sha256'],old['source_code_sha256'])
            self.assertIsNone(compatible_resume_patch(td,old,'unknown-revision',hashes))
            altered=dict(hashes,**{'src/planner.py':'changed-prompt'})
            self.assertIsNone(compatible_resume_patch(td,old,'new-revision',altered))


if __name__=='__main__':unittest.main()
