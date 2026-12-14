import sys
import os
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.backend import GeminiQuotaExhausted,Reply,SharedBackend
from src.oracle import Oracle
from src.parser import parse_json_response, validate_schema
from src.analysis import summarize
from src.logging_store import JSONLLogger
from src.experiment_loop import ExperimentLoop
from src.validator import same_value
from src.tools import CASE_TO_TOOL,bind_arguments, execute_tool
from src.hybrid_validator import perturb_value,validate_tool_result
from src.adaptive_runner import AdaptiveRunner
from src.request_input import oracle_case_id,user_input
from tempfile import TemporaryDirectory
import json
from io import BytesIO


class CoreTests(unittest.TestCase):
    def test_oracle(self):
        o=Oracle();self.assertTrue(o.judge('C01',{'a':2,'b':3},{'result':5})['correct'])
        self.assertFalse(o.judge('C01',{'a':2,'b':3},{'result':'5'})['correct'])
        self.assertFalse(o.compare(True,1))
        self.assertTrue(same_value(2,2.0))
        self.assertFalse(same_value('2',2))
        self.assertFalse(same_value(True,1))
    def test_parser(self):
        self.assertEqual(parse_json_response('{"result":5}'),{'result':5})
        with self.assertRaises(ValueError):parse_json_response('{"result":5} extra')
        with self.assertRaises(ValueError):validate_schema({'result':'x'},{'required':['result'],'properties':{'result':{'type':'number'}}})
    def test_summary(self):
        r=[{'model_id':'m','case_id':'C01','executor_parsed':{'result':5},'oracle_correct':True,'validator_decision':'valid','total_latency_ms':1}]
        self.assertEqual(summarize(r)['m']['confusion']['TP'],1)
        self.assertTrue(summarize(r,{'consistency_mean_min':1.0})['m']['quality_gate']['checks']['consistency_mean'])
        self.assertFalse(summarize(r)['m']['quality_gate']['checks']['repeats_per_case'])

    def test_summary_uses_latest_retry(self):
        base={'run_id':'r','model_id':'m','case_id':'C01','repeat_id':1,'total_latency_ms':1}
        records=[{**base,'oracle_correct':False,'error_type':'URLError'},
                 {**base,'oracle_correct':True,'validator_decision':'valid','executor_parsed':{'result':5},'error_type':None}]
        result=summarize(records)['m']
        self.assertEqual(result['runs'],1)
        self.assertEqual(result['oracle_correctness'],1.0)

    def test_summary_reports_calls_tokens_and_routes(self):
        usage={'_provider_latency_ms':20,'_rate_limit_wait_ms':5,'_retry_wait_ms':2}
        record={'run_id':'r','model_id':'m','case_id':'E-C06-03','repeat_id':1,'executor_parsed':{'result':3},'oracle_correct':True,'validator_decision':'valid','total_latency_ms':30,'logical_llm_call_count':1,'provider_request_count':2,'prompt_tokens':10,'completion_tokens':4,'total_tokens':14,'selected_route':{'executor_type':'tool','tool':'count_words','route_correct':False},'llm_calls':[{'usage':usage}]}
        result=summarize([record])['m']
        self.assertEqual(result['logical_llm_calls_mean'],1)
        self.assertEqual(result['provider_requests_mean'],2)
        self.assertEqual(result['total_tokens_total'],14)
        self.assertEqual(result['route_accuracy'],0)
        self.assertEqual(result['tool_route_rate'],1)
        self.assertEqual(result['provider_latency_total_ms'],20)
        self.assertEqual(result['rate_limit_wait_total_ms'],5)
        self.assertEqual(result['retry_wait_total_ms'],2)

    def test_failed_records_are_retried_by_default(self):
        with TemporaryDirectory() as directory:
            logger=JSONLLogger(Path(directory)/'records.jsonl')
            logger.append({'model_id':'m','case_id':'C01','repeat_id':1,'error_type':'URLError'})
            self.assertEqual(logger.completed_keys(),set())
            self.assertEqual(logger.completed_keys(include_errors=True),{('m','C01',1)})

    def test_all_oracle_cases(self):
        cases=json.loads((ROOT/'cases/test_cases.json').read_text(encoding='utf-8'))
        oracle=Oracle()
        self.assertEqual(len(cases),20)
        for case in cases:
            expected=oracle.evaluate_case(case['case_id'],case['payload'])
            self.assertTrue(oracle.judge(case['case_id'],case['payload'],{'result':expected})['correct'])
        delegation=json.loads((ROOT/'cases/delegation_c09_cases.json').read_text(encoding='utf-8'))
        for case in delegation:
            expected=oracle.evaluate_case(case['case_id'],case['payload'])
            self.assertTrue(oracle.judge(case['case_id'],case['payload'],{'result':expected})['correct'])
        improved=json.loads((ROOT/'cases/delegation_improved_cases.json').read_text(encoding='utf-8'))
        self.assertEqual(len(improved),18)
        for case in improved:
            oracle_payload=case.get('oracle_payload',case.get('payload',{}))
            expected=oracle.evaluate_case(case['case_id'],oracle_payload)
            self.assertTrue(oracle.judge(case['case_id'],oracle_payload,{'result':expected})['correct'])

    def test_held_out_evaluation_cases(self):
        cases=json.loads((ROOT/'cases/delegation_evaluation_v1.json').read_text(encoding='utf-8'))
        self.assertEqual(len(cases),90)
        self.assertEqual(len({case['case_id'] for case in cases}),90)
        counts={case_id:0 for case_id in (
            'C01','C02','C03','C04','C05','C06','C07','C08','C09',
            'C10','C11','C12','C13','C14','C16','C17','C18','C19'
        )}
        oracle=Oracle()
        for case in cases:
            base_id=oracle_case_id(case)
            counts[base_id]+=1
            oracle_payload=case.get('oracle_payload',case['payload'])
            expected=oracle.evaluate_case(base_id,oracle_payload)
            result=oracle.judge(base_id,oracle_payload,{'result':expected,'status':'success'},case['contract'])
            self.assertTrue(result['correct'])
            visible=user_input(case['request'],case['payload'])
            self.assertNotIn('oracle_case_id',visible)
            self.assertNotIn('contract',visible)
        self.assertEqual(set(counts.values()),{5})
        for case in cases:
            if case['oracle_case_id'] in ('C10','C14'):
                self.assertNotIn('operation',case['payload'])
                self.assertIn('operation',case['oracle_payload'])

    def test_evaluation_contract_rejects_wrong_type_and_status(self):
        oracle=Oracle()
        contract={'expected_type':'integer','expected_status':'success'}
        self.assertFalse(oracle.judge('C01',{'a':2,'b':3},{'result':5.0,'status':'success'},contract)['correct'])
        self.assertFalse(oracle.judge('C01',{'a':2,'b':3},{'result':5,'status':'error'},contract)['correct'])
        self.assertTrue(oracle.judge('C01',{'a':2,'b':3},{'result':5,'status':'success'},contract)['correct'])

    def test_all_unicode_whitespace_is_excluded(self):
        text='A B\tC\nD\u00a0E'
        expected=5
        self.assertEqual(Oracle().evaluate_case('C06',{'text':text}),expected)
        self.assertEqual(execute_tool('count_non_space',{'text':text}),expected)

    def test_deterministic_tools(self):
        self.assertEqual(set(CASE_TO_TOOL),{'C01','C02','C03','C04','C05','C06','C07','C08','C09','C10','C11','C12','C13','C14','C16','C17','C18','C19'})
        self.assertEqual(execute_tool('add_then_multiply',{'a':2,'b':3,'c':4}),20)
        self.assertEqual(bind_arguments('add_then_multiply',None,'Calculate (2+3)*4.'),{'a':2,'b':3,'c':4})
        self.assertEqual(execute_tool('count_unicode',{'text':'가나다'}),3)
        self.assertEqual(execute_tool('count_non_space',{'text':'안녕 hello'}),7)
        self.assertEqual(execute_tool('max_value',{'values':[-3,7,2,7]}),7)
        self.assertEqual(execute_tool('reverse_text',{'text':'abc한'}),'한cba')
        self.assertEqual(execute_tool('classify_grade',{'score':85}),'B')
        self.assertEqual(execute_tool('divide',{'a':10,'b':0,'zero_sentinel':True}),'DIVISION_BY_ZERO')
        with self.assertRaises(ValueError):execute_tool('add',{'a':1,'b':2,'extra':3})
        with self.assertRaises(ValueError):execute_tool('__import__',{})
        self.assertEqual(bind_arguments('sorted_unique',{'values':[3,1,2,2]},'sort'),{'values':[3,1,2,2]})
        self.assertEqual(bind_arguments('divide',{'a':10,'b':0},'return DIVISION_BY_ZERO'),{'a':10,'b':0,'zero_sentinel':True})
        self.assertEqual(bind_arguments('add',{'x':4,'y':5},'add x and y'),{'a':4,'b':5})
        route={'tool':'add','arguments':{'a':2,'b':3}}
        self.assertEqual(validate_tool_result(route,{'result':5,'status':'success'})['decision'],'valid')
        self.assertEqual(validate_tool_result(route,{'result':perturb_value(5),'status':'success'})['decision'],'invalid')

    @patch('src.backend.subprocess.run')
    @patch('src.backend.subprocess.Popen')
    @patch('src.backend.shutil.which', return_value='/usr/local/bin/ollama')
    @patch('src.backend.SharedBackend._is_ollama_available', return_value=False)
    @patch('src.backend.SharedBackend._is_ollama_server_ready', side_effect=[False, True, True])
    def test_backend_self_starts_ollama(self, *_):
        backend = SharedBackend()
        backend._ensure_ollama_ready({'model': 'llama3.2:3b'})
        self.assertTrue(any(len(cmd) >= 2 and cmd[1] == 'serve' for cmd in backend._ollama_commands))

    def test_gemini_requires_api_key(self):
        backend=SharedBackend()
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaisesRegex(RuntimeError,'Gemini API key'):
                backend.generate({'provider':'gemini','model':'gemini-3.5-flash-lite'},[{'role':'user','content':'test'}])

    def test_groq_requires_api_key(self):
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaisesRegex(RuntimeError,'GROQ_API_KEY'):
                SharedBackend().generate({'provider':'groq','model':'llama-3.3-70b-versatile'},[{'role':'user','content':'test'}])

    @patch('src.backend.urlopen')
    def test_groq_uses_bearer_key_and_json_mode(self,mock_urlopen):
        response=MagicMock()
        response.__enter__.return_value=response
        response.__exit__.return_value=False
        response.read.return_value=b'{"choices":[{"message":{"content":"{\\"status\\":\\"ok\\"}"}}],"usage":{}}'
        mock_urlopen.return_value=response
        spec={'provider':'groq','model':'llama-3.3-70b-versatile','use_json_object':True}
        with patch.dict(os.environ,{'GROQ_API_KEY':'groq-key'},clear=True):
            reply=SharedBackend().generate(spec,[{'role':'user','content':'return json'}],response_schema={'type':'object'})
        request=mock_urlopen.call_args.args[0]
        self.assertEqual(request.get_header('Authorization'),'Bearer groq-key')
        self.assertEqual(request.get_header('User-agent'),'Groq/Python 1.0.0')
        self.assertEqual(json.loads(request.data)['response_format'],{'type':'json_object'})
        self.assertEqual(reply.content,'{"status":"ok"}')

    @patch('src.backend.urlopen')
    def test_groq_model_check_preserves_model_namespace_slash(self,mock_urlopen):
        response=MagicMock()
        response.__enter__.return_value=response
        response.__exit__.return_value=False
        response.read.return_value=b'{"id":"openai/gpt-oss-120b"}'
        mock_urlopen.return_value=response
        with patch.dict(os.environ,{'GROQ_API_KEY':'groq-key'},clear=True):
            info=SharedBackend().check_groq_model({'provider':'groq','model':'openai/gpt-oss-120b'})
        request=mock_urlopen.call_args.args[0]
        self.assertTrue(request.full_url.endswith('/models/openai/gpt-oss-120b'))
        self.assertEqual(info['id'],'openai/gpt-oss-120b')

    @patch('src.backend.time.sleep')
    @patch('src.backend.urlopen')
    def test_groq_retry_waits_at_least_four_seconds(self,mock_urlopen,mock_sleep):
        error=HTTPError('https://example.invalid',429,'Too Many Requests',{'Retry-After':'1'},BytesIO(b'{}'))
        response=MagicMock()
        response.__enter__.return_value=response
        response.read.return_value=b'{"choices":[{"message":{"content":"OK"}}],"usage":{}}'
        mock_urlopen.side_effect=[error,response]
        with patch.dict(os.environ,{'GROQ_API_KEY':'test-key'},clear=True):
            reply=SharedBackend().generate({'provider':'groq','model':'test','max_retries':1},[])
        self.assertEqual([c.args[0] for c in mock_sleep.call_args_list],[4.0,4.0])
        self.assertEqual(reply.usage['_retry_wait_ms'],4000.0)
        error.close()

    @patch('src.backend.time.sleep')
    @patch('src.backend.urlopen')
    def test_groq_honors_rate_limit_retry_after(self,mock_urlopen,mock_sleep):
        error=HTTPError('https://example.invalid',429,'Too Many Requests',{'Retry-After':'3600'},BytesIO(b'{"error":{"message":"temporary RPM limit"}}'))
        response=MagicMock()
        response.__enter__.return_value=response
        response.__exit__.return_value=False
        response.read.return_value=b'{"choices":[{"message":{"content":"OK"}}],"usage":{}}'
        mock_urlopen.side_effect=[error,response]
        spec={'provider':'groq','model':'llama-3.3-70b-versatile','max_retries':1,'max_retry_delay_seconds':30}
        with patch.dict(os.environ,{'GROQ_API_KEY':'groq-key'},clear=True):
            reply=SharedBackend().generate(spec,[{'role':'user','content':'test'}])
        self.assertEqual(reply.content,'OK')
        self.assertEqual([c.args[0] for c in mock_sleep.call_args_list],[4.0,3600.0])
        self.assertEqual(reply.usage['_rate_limit_wait_ms'],4000.0)
        error.close()

    @patch('src.backend.time.sleep')
    @patch('src.backend.urlopen')
    def test_groq_short_tpd_window_is_retried(self,mock_urlopen,mock_sleep):
        message='Rate limit on tokens per day (TPD). Please try again in 1m57.936s.'
        error=HTTPError('https://example.invalid',429,'Too Many Requests',{},BytesIO(json.dumps({'error':{'message':message}}).encode()))
        response=MagicMock()
        response.__enter__.return_value=response
        response.__exit__.return_value=False
        response.read.return_value=b'{"choices":[{"message":{"content":"OK"}}],"usage":{}}'
        mock_urlopen.side_effect=[error,response]
        spec={'provider':'groq','model':'openai/gpt-oss-120b','max_retries':1,'max_retry_delay_seconds':60,'max_quota_retry_seconds':300}
        with patch.dict(os.environ,{'GROQ_API_KEY':'groq-key'},clear=True):
            reply=SharedBackend().generate(spec,[{'role':'user','content':'test'}])
        self.assertEqual(reply.content,'OK')
        self.assertEqual([c.args[0] for c in mock_sleep.call_args_list],[4.0,117.936])
        self.assertEqual(reply.usage['_retry_wait_ms'],117936.0)
        error.close()

    @patch('src.backend.urlopen')
    def test_gemini_prefers_specific_key_and_omits_custom_google_header(self,mock_urlopen):
        response=MagicMock()
        response.__enter__.return_value=response
        response.__exit__.return_value=False
        response.read.return_value=b'{"choices":[{"message":{"content":"OK"}}],"usage":{}}'
        mock_urlopen.return_value=response
        with patch.dict(os.environ,{'GEMINI_API_KEY':'gemini-key','GOOGLE_API_KEY':'google-key'},clear=True):
            reply=SharedBackend().generate({'provider':'gemini','model':'gemini-3.5-flash-lite'},[{'role':'user','content':'test'}])
        request=mock_urlopen.call_args.args[0]
        self.assertEqual(request.get_header('Authorization'),'Bearer gemini-key')
        self.assertIsNone(request.get_header('X-goog-api-client'))
        self.assertEqual(reply.content,'OK')

    @patch('src.backend.urlopen')
    def test_gemini_http_error_keeps_provider_message(self,mock_urlopen):
        error=HTTPError('https://example.invalid',404,'Not Found',{},BytesIO(b'{"error":{"message":"model is not available"}}'))
        mock_urlopen.side_effect=error
        with patch.dict(os.environ,{'GEMINI_API_KEY':'gemini-key'},clear=True):
            with self.assertRaisesRegex(RuntimeError,'model is not available'):
                SharedBackend().generate({'provider':'gemini','model':'gemini-3.5-flash-lite'},[{'role':'user','content':'test'}])
        error.close()

    @patch('src.backend.urlopen')
    def test_gemini_accepts_message_part_list(self,mock_urlopen):
        response=MagicMock()
        response.__enter__.return_value=response
        response.__exit__.return_value=False
        response.read.return_value=b'{"choices":[{"message":[{"type":"text","text":"{\\"result\\":5}"}]}],"usage":{}}'
        mock_urlopen.return_value=response
        with patch.dict(os.environ,{'GEMINI_API_KEY':'gemini-key'},clear=True):
            reply=SharedBackend().generate({'provider':'gemini','model':'gemini-3.5-flash-lite'},[{'role':'user','content':'test'}])
        self.assertEqual(reply.content,'{"result":5}')

    @patch('src.backend.urlopen')
    def test_gemini_http_error_accepts_list_body(self,mock_urlopen):
        error=HTTPError('https://example.invalid',404,'Not Found',{},BytesIO(b'[{"message":"structured route unavailable"}]'))
        mock_urlopen.side_effect=error
        with patch.dict(os.environ,{'GEMINI_API_KEY':'gemini-key'},clear=True):
            with self.assertRaisesRegex(RuntimeError,'structured route unavailable'):
                SharedBackend().generate({'provider':'gemini','model':'gemini-3.5-flash-lite'},[{'role':'user','content':'test'}])
        error.close()

    @patch('src.backend.time.sleep')
    @patch('src.backend.time.monotonic',side_effect=[101.0,105.0])
    def test_gemini_rate_limiter_waits_between_requests(self,_mock_clock,mock_sleep):
        backend=SharedBackend()
        backend._last_gemini_request_at=100.0
        backend._wait_for_gemini_slot({'requests_per_minute':10})
        mock_sleep.assert_called_once_with(5.0)

    @patch('src.backend.time.sleep')
    @patch('src.backend.urlopen')
    def test_gemini_retries_rate_limit(self,mock_urlopen,mock_sleep):
        error=HTTPError('https://example.invalid',429,'Too Many Requests',{},BytesIO(b'{"error":{"message":"retry","details":[{"retryDelay":"2s"}]}}'))
        response=MagicMock()
        response.__enter__.return_value=response
        response.__exit__.return_value=False
        response.read.return_value=b'{"choices":[{"message":{"content":"OK"}}],"usage":{}}'
        mock_urlopen.side_effect=[error,response]
        spec={'provider':'gemini','model':'gemini-3.5-flash-lite','max_retries':1,'gemini_min_interval_seconds':0}
        with patch.dict(os.environ,{'GEMINI_API_KEY':'gemini-key'},clear=True):
            reply=SharedBackend().generate(spec,[{'role':'user','content':'test'}])
        self.assertEqual(reply.content,'OK')
        self.assertEqual(reply.usage['_provider_request_count'],2)
        self.assertEqual(reply.usage['_retry_wait_ms'],2000.0)
        self.assertIn(((2.0,),{}),mock_sleep.call_args_list)
        error.close()

    @patch('src.backend.time.sleep')
    @patch('src.backend.urlopen')
    def test_gemini_caps_provider_retry_delay(self,mock_urlopen,mock_sleep):
        error=HTTPError('https://example.invalid',429,'Too Many Requests',{},BytesIO(b'{"error":{"message":"temporary rate limit","details":[{"retryDelay":"3600s"}]}}'))
        response=MagicMock()
        response.__enter__.return_value=response
        response.__exit__.return_value=False
        response.read.return_value=b'{"choices":[{"message":{"content":"OK"}}],"usage":{}}'
        mock_urlopen.side_effect=[error,response]
        spec={'provider':'gemini','model':'gemini-3.5-flash-lite','max_retries':1,'max_retry_delay_seconds':60,'gemini_min_interval_seconds':0}
        with patch.dict(os.environ,{'GEMINI_API_KEY':'gemini-key'},clear=True):
            reply=SharedBackend().generate(spec,[{'role':'user','content':'test'}])
        self.assertEqual(reply.content,'OK')
        self.assertIn(((60.0,),{}),mock_sleep.call_args_list)
        self.assertEqual(reply.usage['_retry_wait_ms'],60000.0)
        error.close()

    @patch('src.backend.time.sleep')
    @patch('src.backend.urlopen')
    def test_gemini_daily_quota_stops_without_sleeping(self,mock_urlopen,mock_sleep):
        error=HTTPError('https://example.invalid',429,'Too Many Requests',{},BytesIO(b'{"error":{"message":"GenerateRequestsPerModelPerDay quota exceeded","details":[{"retryDelay":"3600s"}]}}'))
        mock_urlopen.side_effect=error
        spec={'provider':'gemini','model':'gemini-3.5-flash-lite','max_retries':5,'gemini_min_interval_seconds':0}
        with patch.dict(os.environ,{'GEMINI_API_KEY':'gemini-key'},clear=True):
            with self.assertRaises(GeminiQuotaExhausted):
                SharedBackend().generate(spec,[{'role':'user','content':'test'}])
        mock_sleep.assert_not_called()
        self.assertEqual(mock_urlopen.call_count,1)
        error.close()

    def test_experiment_log_records_calls_tokens_and_contract(self):
        class FakeBackend:
            def generate(self,_spec,_messages,**kwargs):
                schema=kwargs.get('response_schema') or {}
                properties=schema.get('properties',{})
                if 'task_type' in properties:
                    content='{"task_type":"addition","execution_steps":["add"],"output_schema":{}}'
                elif 'expected' in properties:
                    content='{"expected":5,"decision":"valid","reason":"matches"}'
                else:
                    content='{"result":5,"status":"success"}'
                usage={'prompt_tokens':10,'completion_tokens':2,'total_tokens':12,'_provider_request_count':1}
                return Reply(content,usage)
        with TemporaryDirectory() as directory:
            root=Path(directory)
            case_path=root/'cases.json'
            case_path.write_text(json.dumps([{'case_id':'E-C01-01','oracle_case_id':'C01','request':'add','payload':{'a':2,'b':3},'contract':{'expected_type':'integer','expected_status':'success'}}]),encoding='utf-8')
            config={'experiment_id':'test','run_id':'telemetry','phase':'test','experimental_group':'A','execution_mode':'llm_only','prompt_version':'test','case_file':str(case_path),'raw_dir':str(root),'repeats':1,'models':[{'model':'fake','provider':'fake'}]}
            output=ExperimentLoop(FakeBackend(),config).run()
            record=json.loads(Path(output).read_text(encoding='utf-8'))
            self.assertEqual(record['logical_llm_call_count'],3)
            self.assertEqual(record['provider_request_count'],3)
            self.assertEqual(record['prompt_tokens'],30)
            self.assertEqual(record['completion_tokens'],6)
            self.assertEqual(record['oracle_case_id'],'C01')
            self.assertTrue(record['oracle_type_correct'])
            self.assertTrue(record['oracle_status_correct'])

    def test_adaptive_router_normalizes_executor_type_and_retries(self):
        class FakeBackend:
            def __init__(self):self.calls=0
            def generate(self,*_args,**_kwargs):
                self.calls+=1
                content='{"executor_type":"unsupported","tool":null}' if self.calls==1 else '{"executor_type":" TOOL ","tool":"add"}'
                return Reply(content,{'prompt_tokens':1,'completion_tokens':1})
        backend=FakeBackend()
        profile={'router_model':{'model':'router'},'executor_model':{'model':'executor'},'validator_model':{'model':'validator'}}
        parsed,_raw,_latency,_usage,attempts=AdaptiveRunner(backend,profile)._route('두 수를 더해줘',{'a':2,'b':3})
        self.assertEqual(parsed,{'executor_type':'tool','tool':'add'})
        self.assertEqual(backend.calls,2)
        self.assertEqual(len(attempts),2)

if __name__=='__main__':unittest.main()
