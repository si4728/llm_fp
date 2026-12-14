import copy
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock,patch

from src.adaptive_runner import AdaptiveRunner
from src.backend import Reply,SharedBackend
from src.evaluation import digest,load_config,normalize,metric_row
from src.hybrid_runner import HybridRunner
from src.improvement import inherited_rejections,role_specs,run_study,study_plan
from src.openai_backend import OpenAIFatalError,OpenAIResponseError
from src.parser import parse_json_response,validate_schema
from src.planner import PLAN_SCHEMA,Planner
from src.executor import Executor
from src.response_contracts import (PLAN_WIRE_SCHEMA,RESULT_WIRE_SCHEMA,VALIDATOR_WIRE_SCHEMA,
                                    adaptive_decision_schema,tool_selection_schema,ensure_strict_schema)
from src.tools import TOOL_DESCRIPTIONS

ROOT=Path(__file__).resolve().parents[1]
KEY='fixture-structured-api-key-not-live'


def fixture_result(schema):
    props=schema['properties']
    if 'task_type' in props:return {'task_type':'add','execution_steps':['Add the two supplied integers']}
    if 'expected' in props:return {'expected':385,'decision':'valid','reason':'fixture'}
    if 'executor_type' in props:return {'executor_type':'tool','tool':'add'}
    if 'tool' in props:return {'tool':'add'}
    return {'result':385,'status':'success'}


class QueueBackend:
    def __init__(self,replies):self.replies=list(replies);self.schemas=[]
    def generate(self,spec,messages,**kwargs):
        self.schemas.append(kwargs['response_schema'])
        value=self.replies.pop(0)
        if isinstance(value,BaseException):raise value
        return Reply(json.dumps(value),{'prompt_tokens':1,'completion_tokens':1})


class StructuredOutputsTests(unittest.TestCase):
    def test_all_role_schemas_are_closed_and_api_compatible(self):
        for schema in (PLAN_WIRE_SCHEMA,RESULT_WIRE_SCHEMA,VALIDATOR_WIRE_SCHEMA,
                       tool_selection_schema(TOOL_DESCRIPTIONS),adaptive_decision_schema(TOOL_DESCRIPTIONS)):
            ensure_strict_schema(schema)
            self.assertFalse(schema['additionalProperties'])
            self.assertEqual(set(schema['required']),set(schema['properties']))
        self.assertNotIn('output_schema',PLAN_WIRE_SCHEMA['properties'])
        with self.assertRaisesRegex(ValueError,'additionalProperties'):
            ensure_strict_schema(PLAN_SCHEMA)

    def test_recursive_schema_rejects_bad_enums_extra_fields_types_and_nested_items(self):
        bad=[({'tool':'execute_python'},tool_selection_schema(['add'])),
             ({'tool':'add','arguments':{}},tool_selection_schema(['add'])),
             ({'executor_type':'divide','tool':'divide'},adaptive_decision_schema(['divide'])),
             ({'executor_type':'tool'},adaptive_decision_schema(['divide'])),
             ({'executor_type':'tool','tool':'disabled'},adaptive_decision_schema(['divide'])),
             ({'task_type':'add','execution_steps':[123]},PLAN_WIRE_SCHEMA),
             ({'result':[True],'status':'success'},RESULT_WIRE_SCHEMA),
             ({'result':1,'status':'finished'},RESULT_WIRE_SCHEMA),
             ({'expected':1,'decision':'approve','reason':'x'},VALIDATOR_WIRE_SCHEMA)]
        for obj,schema in bad:
            with self.subTest(obj=obj),self.assertRaises(ValueError):validate_schema(obj,schema)
        for result in (7,0.5,'PASS',True,None,[],[-2.25,0,1.5]):
            validate_schema({'result':result,'status':'success'},RESULT_WIRE_SCHEMA)

    def test_parser_never_salvages_a_first_json_or_accepts_nonfinite_constants(self):
        for raw in ('Explanation {"tool":"add"}','{"tool":"add"}{"tool":"add"}',
                    '{"tool":"add"} extra','{"result":NaN}','{"result":Infinity}'):
            with self.subTest(raw=raw),self.assertRaises(ValueError):parse_json_response(raw)

    def test_report_separates_provider_skips_from_attempted_failures_without_dropping_them(self):
        base={'run_id':'fixture','model_id':'fixture','case_id':'case','repeat_id':1,
              'experimental_group':'A','execution_mode':'llm_only','oracle_correct':False}
        records=[dict(base,error_type='ProviderRejectedCaseSkipped',request_rejected=True,not_executed_due_to_provider_rejection=True),
                 dict(base,error_type='OpenAIPromptRejected',request_rejected=True),
                 dict(base,error_type='ValueError',request_rejected=False)]
        rows=[normalize(r,{'source_file':'fixture','source_line':i,'source_sha256':'fixture'}, {}) for i,r in enumerate(records,1)]
        metrics=metric_row(rows)
        self.assertEqual(metrics['attempts'],3)
        self.assertEqual(metrics['execution_failures'],3)
        self.assertEqual(metrics['provider_skipped_cases'],1)
        self.assertEqual(metrics['provider_rejected_requests'],1)
        self.assertEqual(metrics['execution_failures_excluding_provider_skips'],2)
        self.assertEqual(metrics['confirmed_correct_all_attempts'],0)

    def test_hybrid_unknown_tool_gets_format_retry_before_binding(self):
        backend=QueueBackend([{'tool':'execute_python'},{'tool':'add'}])
        route,_,attempts=HybridRunner(backend,{'structured_outputs':True,'semantic_max_attempts':2})._route('정수 a와 b를 더하세요',{'a':137,'b':248})
        self.assertEqual(route['arguments'],{'a':137,'b':248})
        self.assertEqual(len(attempts),2)
        self.assertFalse(backend.schemas[0]['additionalProperties'])

    def test_adaptive_path_is_not_a_function_name_and_disabled_tools_are_excluded(self):
        backend=QueueBackend([{'executor_type':'divide','tool':'divide'},{'executor_type':'tool','tool':'add'}])
        profile={'router_model':{'model':'fixture','structured_outputs':True,'semantic_max_attempts':2},
                 'executor_model':{'model':'fixture'},'adaptive_disabled_tools':['count_unicode']}
        route,_,_,_,attempts=AdaptiveRunner(backend,profile)._route('Add a and b',{'a':137,'b':248})
        self.assertEqual(route,{'executor_type':'tool','tool':'add'})
        self.assertEqual(len(attempts),2)
        schema=backend.schemas[0]
        self.assertEqual(schema['properties']['executor_type']['enum'],['tool','llm'])
        self.assertNotIn('count_unicode',schema['properties']['tool']['enum'])

    def test_adaptive_llm_requires_null_tool_instead_of_silent_correction(self):
        backend=QueueBackend([{'executor_type':'llm','tool':'add'},{'executor_type':'llm','tool':None}])
        profile={'router_model':{'model':'fixture','structured_outputs':True,'semantic_max_attempts':2},
                 'executor_model':{'model':'fixture'}}
        route,_,_,_,attempts=AdaptiveRunner(backend,profile)._route('Handle request',{})
        self.assertEqual(route,{'executor_type':'llm','tool':None})
        self.assertEqual(len(attempts),2)

    def test_adaptive_llm_fallback_validates_executor_and_validator_contracts(self):
        backend=QueueBackend([{'executor_type':'llm','tool':None},
                              {'result':5,'status':'success'},
                              {'expected':5,'decision':'valid','reason':'fixture'}])
        profile=load_config(ROOT/'config/openai_structured_group_d_adaptive.json')['models'][0]
        cases=json.loads((ROOT/'cases/delegation_evaluation_v2.json').read_text())
        case=next(c for c in cases if c['case_id']=='N2-C05-01')
        result=AdaptiveRunner(backend,profile).run_case(case)
        self.assertTrue(result['oracle']['correct'])
        self.assertEqual(len(backend.schemas),3)
        for schema in backend.schemas:ensure_strict_schema(schema)

    def test_schema_valid_but_semantically_wrong_function_remains_incorrect(self):
        backend=QueueBackend([{'tool':'add'}])
        spec=load_config(ROOT/'config/openai_structured_group_b_tool_hybrid.json')['models'][0]
        cases=json.loads((ROOT/'cases/delegation_evaluation_v2.json').read_text())
        case=next(c for c in cases if c['case_id']=='N2-C08-01')
        result=HybridRunner(backend,spec).run_case(case)
        self.assertFalse(result['oracle']['correct'])
        self.assertEqual(result['executor']['parsed']['result'],718)
        self.assertEqual(result['oracle']['expected'],144)

    def test_incomplete_output_repairs_share_the_existing_role_attempt_budget(self):
        spec={'model':'fixture','structured_outputs':True,'semantic_max_attempts':2}
        runners=[
            ('planner',fixture_result(PLAN_WIRE_SCHEMA),lambda b:Planner(b,spec).plan('Add',{'a':137,'b':248})['attempts']),
            ('executor',fixture_result(RESULT_WIRE_SCHEMA),lambda b:Executor(b,spec).execute('Add',{'a':137,'b':248},{'output_schema':RESULT_WIRE_SCHEMA})['attempts']),
            ('hybrid',{'tool':'add'},lambda b:HybridRunner(b,spec)._generate_json([],tool_selection_schema(['add']),'fixture')[2]),
            ('adaptive',{'executor_type':'tool','tool':'add'},lambda b:AdaptiveRunner(b,{'router_model':spec,'executor_model':spec})._route('Add',{'a':137,'b':248})[4]),
        ]
        for name,success,run in runners:
            with self.subTest(role=name):
                error=OpenAIResponseError('incomplete: max_output_tokens');error.format_repairable=True
                error.usage={'prompt_tokens':10,'completion_tokens':512};error.raw_response='{"status":"incomplete"}'
                backend=QueueBackend([error,success])
                attempts=run(backend)
                self.assertEqual(len(backend.schemas),2)
                self.assertTrue(attempts[0]['response_incomplete'])
                self.assertEqual(attempts[0]['usage']['completion_tokens'],512)
        error=OpenAIResponseError('incomplete: max_output_tokens');error.format_repairable=True
        backend=QueueBackend([error,{'result':385,'status':'success'}])
        with self.assertRaises(OpenAIResponseError):
            Executor(backend,dict(spec,semantic_max_attempts=1)).execute('Add',{'a':137,'b':248},{'output_schema':RESULT_WIRE_SCHEMA})
        self.assertEqual(len(backend.schemas),1)

    def test_refusals_never_use_format_repair_calls(self):
        error=OpenAIResponseError('refused');error.request_rejected=True;error.format_repairable=True
        backend=QueueBackend([error,{'tool':'add'}])
        with self.assertRaises(OpenAIResponseError):
            HybridRunner(backend,{'structured_outputs':True,'semantic_max_attempts':2})._generate_json([],tool_selection_schema(['add']),'fixture')
        self.assertEqual(len(backend.schemas),1)

    def test_strict_request_sends_schema_and_explicit_zero_temperature(self):
        spec=load_config(ROOT/'config/openai_structured_group_a_llm_only.json')['models'][0]
        response=MagicMock();response.__enter__.return_value=response;response.headers={'x-request-id':'req_fixture'}
        response.read.return_value=json.dumps({'status':'completed','model':'gpt-6-luna','temperature':0,
            'reasoning':{'effort':'none'},'text':{'format':{'type':'json_schema'}},
            'output':[{'type':'message','content':[{'type':'output_text','text':'{"result":385,"status":"success"}'}]}],
            'usage':{'input_tokens':10,'output_tokens':5}}).encode()
        with patch.dict(os.environ,{'OPENAI_API_KEY':KEY},clear=True),patch('src.openai_backend.urlopen',return_value=response) as network:
            result=SharedBackend().generate(spec,[],response_schema=RESULT_WIRE_SCHEMA)
        body=json.loads(network.call_args.args[0].data)
        self.assertEqual(body['temperature'],0)
        self.assertEqual(body['reasoning']['effort'],'none')
        self.assertTrue(body['text']['format']['strict'])
        self.assertEqual(body['text']['format']['schema'],RESULT_WIRE_SCHEMA)
        self.assertEqual(result.usage['_response_settings']['temperature'],0)

    def test_invalid_strict_schema_fails_before_http_and_unsupported_sampling_is_not_sent(self):
        spec=load_config(ROOT/'config/openai_structured_group_a_llm_only.json')['models'][0]
        with patch.dict(os.environ,{'OPENAI_API_KEY':KEY},clear=True),patch('src.openai_backend.urlopen') as network:
            with self.assertRaisesRegex(OpenAIFatalError,'invalid_json_schema_local'):
                SharedBackend().generate(spec,[],response_schema=PLAN_SCHEMA)
            bad=copy.deepcopy(spec);bad['reasoning_effort']='low'
            with self.assertRaisesRegex(OpenAIFatalError,'unsupported_sampling_configuration'):
                SharedBackend().generate(bad,[],response_schema=RESULT_WIRE_SCHEMA)
            network.assert_not_called()

    def test_inherited_rejections_are_hash_pinned_and_never_broadened_to_other_data(self):
        cfg=load_config(ROOT/'configs/improvement_openai_structured.yaml')
        cases=json.loads((ROOT/cfg['case_file']).read_text())
        with tempfile.TemporaryDirectory() as td:
            record={'case_id':cases[0]['case_id'],'case_hash':digest(json.dumps(cases[0],ensure_ascii=False,sort_keys=True).encode()),
                    'run_id':'fixture','repeat_id':1,'request_rejected':True,'error_type':'OpenAIPromptRejected'}
            path=Path(td)/'blocked.jsonl';path.write_text(json.dumps(record)+'\n')
            config={'rejection_sources':[{'path':str(path),'sha256':digest(path.read_bytes())}]}
            self.assertEqual(list(inherited_rejections(ROOT,config,cases)),[cases[0]['case_id']])
            path.write_text(json.dumps(dict(record,case_hash='wrong'))+'\n')
            with self.assertRaisesRegex(ValueError,'source changed'):
                inherited_rejections(ROOT,config,cases)
            config['rejection_sources'][0]['sha256']=digest(path.read_bytes())
            with self.assertRaisesRegex(ValueError,'case hash differs'):
                inherited_rejections(ROOT,config,cases)

    def test_structured_smoke_all_groups_transport_metadata_and_resume_offline(self):
        requests=[]
        def network(request,**kwargs):
            body=json.loads(request.data);requests.append(body)
            ensure_strict_schema(body['text']['format']['schema'])
            self.assertTrue(body['text']['format']['strict'])
            self.assertEqual(body['temperature'],0)
            self.assertNotIn('oracle_',json.dumps(body['input']))
            result=fixture_result(body['text']['format']['schema'])
            response=MagicMock();response.__enter__.return_value=response;response.headers={'x-request-id':'req_fixture'}
            response.read.return_value=json.dumps({'status':'completed','model':'gpt-6-luna','temperature':0,
                'reasoning':{'effort':'none'},'text':{'format':{'type':'json_schema'}},
                'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(result)}]}],
                'usage':{'input_tokens':10,'output_tokens':5}}).encode()
            return response
        class FixtureBackend(SharedBackend):
            def generate(self,spec,messages,**kwargs):
                if spec['provider']=='ollama':return Reply(json.dumps(fixture_result(kwargs['response_schema'])),{'prompt_tokens':10,'completion_tokens':5})
                return super().generate(spec,messages,**kwargs)
        cfg=load_config(ROOT/'configs/improvement_openai_structured.yaml')
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{'OPENAI_API_KEY':KEY},clear=True),patch('src.openai_backend.urlopen',side_effect=network):
            cfg['output_root']=td
            out,n=run_study(ROOT,cfg,smoke=True,backend_factory=FixtureBackend)
            self.assertEqual(n,12)
            records=[json.loads(l) for l in (out/'runs.jsonl').read_text().splitlines()]
            self.assertTrue(all(r['oracle_correct'] and not r['error_type'] for r in records))
            self.assertEqual({r['experimental_group'] for r in records},set('ABCD'))
            self.assertEqual(len(requests),16)
            for r in records:
                for c in r['response_trace']:
                    if c['provider']=='openai':self.assertEqual(c['response_settings']['temperature'],0)
            _,n=run_study(ROOT,cfg,smoke=True,resume=True,backend_factory=FixtureBackend)
            self.assertEqual(n,0)
            self.assertEqual(len(requests),16)


if __name__=='__main__':unittest.main()
