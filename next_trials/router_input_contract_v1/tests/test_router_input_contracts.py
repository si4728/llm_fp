import contextlib
import copy
import fcntl
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import shutil
import unittest
from unittest.mock import patch

from src.adaptive_runner import AdaptiveRunner
from src.backend import Reply
from src.evaluation import load_config
from src.hybrid_runner import HybridRunner
from src.improvement import study_plan,run_study
from src.tool_catalog import INPUT_CONTRACTS,prepare_catalog,validate_arguments
from src.tools import CASE_TO_TOOL,TOOL_DESCRIPTIONS,bind_arguments
from src.trial_guard import parent_state,require_frozen,prepare,validate_next_execution

ROOT=Path(__file__).resolve().parents[1]
DISABLED=['count_unicode','count_non_space','sorted_unique']


class QueueBackend:
    def __init__(self,replies):self.replies=list(replies);self.messages=[];self.schemas=[]
    def generate(self,spec,messages,**kwargs):
        self.messages.append(copy.deepcopy(messages));self.schemas.append(kwargs['response_schema'])
        return Reply(json.dumps(self.replies.pop(0)),{'prompt_tokens':1,'completion_tokens':1})


def profile(policy,attempts=1):
    local={'model':'fixture','provider':'ollama','structured_outputs':True,'semantic_max_attempts':attempts}
    return {'router_model':local,'executor_model':dict(local),'validator_model':dict(local),'router_catalog_policy':policy,'adaptive_disabled_tools':DISABLED}


class RouterInputContractsTests(unittest.TestCase):
    def test_division_payload_excludes_sign_and_grade_but_preserves_alternative_arithmetic(self):
        with patch('src.tools.execute_tool',side_effect=AssertionError('Eligibility must never execute a tool')):
            catalog,report=prepare_catalog('a/b를 계산하고 부호를 유지하세요',{'a':9,'b':128},DISABLED)
        names={c['name'] for c in catalog}
        self.assertEqual(names,{'add','subtract','divide','ask_for_clarification'})
        self.assertEqual(report['excluded_tools']['classify_sign'],'PAYLOAD_MISSING_value')
        self.assertIn('input_schema',next(c for c in catalog if c['name']=='divide'))

    def test_legacy_catalog_matches_original_prompt_shape(self):
        catalog,_=prepare_catalog('request',{'a':9,'b':128},DISABLED,'legacy')
        expected=[{'name':name,'description':text} for name,text in TOOL_DESCRIPTIONS.items() if name not in DISABLED]
        self.assertEqual(catalog,expected)
        self.assertNotIn('input_schema',catalog[0])

    def test_wrong_original_router_choice_reproduces_missing_value_in_baseline(self):
        case=next(c for c in load_config(ROOT/'cases/delegation_evaluation_v3.json') if c['case_id']=='N3-C02-03')
        backend=QueueBackend([{'executor_type':'tool','tool':'classify_sign'}])
        with self.assertRaisesRegex(ValueError,'PAYLOAD_MISSING_value'):AdaptiveRunner(backend,profile('legacy')).run_case(case)

    def test_filtered_router_rejects_incompatible_choice_before_binding(self):
        backend=QueueBackend([{'executor_type':'tool','tool':'classify_sign'}])
        with self.assertRaises(ValueError) as failed:AdaptiveRunner(backend,profile('input-contracts-v1'))._route('a/b를 계산하세요',{'a':9,'b':128})
        self.assertNotIn('PAYLOAD_MISSING',str(failed.exception))
        self.assertNotIn('classify_sign',backend.schemas[0]['properties']['tool']['enum'])

    def test_filtered_valid_division_executes_and_preserves_wire_and_public_input(self):
        case=next(c for c in load_config(ROOT/'cases/delegation_evaluation_v3.json') if c['case_id']=='N3-C02-03')
        backend=QueueBackend([{'executor_type':'tool','tool':'divide'}])
        result=AdaptiveRunner(backend,profile('input-contracts-v1')).run_case(case)
        self.assertEqual(result['executor']['parsed']['result'],0.0703125);self.assertTrue(result['oracle']['correct'])
        public=json.loads(backend.messages[0][1]['content'])
        self.assertEqual(set(public),{'request','payload','allowed_tools'})
        self.assertNotIn('oracle_case_id',json.dumps(public));self.assertNotIn('expected',public)

    def test_hybrid_uses_same_filtered_enum_and_retry_budget(self):
        backend=QueueBackend([{'tool':'classify_sign'},{'tool':'divide'}])
        spec={'structured_outputs':True,'semantic_max_attempts':2,'router_catalog_policy':'input-contracts-v1'}
        route,_,attempts=HybridRunner(backend,spec)._route('a/b를 계산하세요',{'a':9,'b':128})
        self.assertEqual(route['tool'],'divide');self.assertEqual(len(attempts),2)
        self.assertNotIn('classify_sign',backend.schemas[0]['properties']['tool']['enum'])

    def test_declared_input_types_do_not_coerce_strings_booleans_or_nonfinite_values(self):
        for value in ['',None,True,float('nan'),float('inf')]:
            _,report=prepare_catalog('숫자 value 판정',{'value':value})
            self.assertNotIn('classify_sign',report['eligible_tools'])
        for args in [{'a':True,'b':2},{'a':'1','b':2}]:
            with self.assertRaisesRegex(ValueError,'TYPE'):validate_arguments('add',args)
        validate_arguments('classify_sign',{'value':-9223372036854775808})

    def test_empty_array_is_valid_for_sorted_unique_but_not_maximum(self):
        _,report=prepare_catalog('배열',{'values':[]})
        self.assertIn('sorted_unique',report['eligible_tools']);self.assertNotIn('max_value',report['eligible_tools'])
        _,report=prepare_catalog('배열',{'values':[1,False]})
        self.assertNotIn('max_value',report['eligible_tools']);self.assertNotIn('sorted_unique',report['eligible_tools'])

    def test_aliases_injected_defaults_and_request_only_binding_remain_available(self):
        _,report=prepare_catalog('합',{'x':4,'y':6})
        self.assertIn('add',report['eligible_tools']);self.assertNotIn('subtract',report['eligible_tools'])
        catalog,_=prepare_catalog('a/b; DIVISION_BY_ZERO',{'a':1,'b':0})
        self.assertIn('divide',{x['name'] for x in catalog});self.assertTrue(bind_arguments('divide',{'a':1,'b':0},'DIVISION_BY_ZERO')['zero_sentinel'])
        catalog,_=prepare_catalog('round(value,2)',{'value':4.375})
        self.assertIn('round_value',{x['name'] for x in catalog})
        self.assertEqual(bind_arguments('round_value',{'value':4.375},'round')['digits'],2)
        _,report=prepare_catalog('(2+3)*4',None)
        self.assertIn('add_then_multiply',report['eligible_tools'])

    def test_disabled_tools_never_reappear_and_all_disabled_leaves_llm_path(self):
        catalog,_=prepare_catalog('문자 수',{'text':'abc'},DISABLED)
        self.assertTrue(set(DISABLED).isdisjoint(c['name'] for c in catalog))
        backend=QueueBackend([{'executor_type':'llm','tool':None}]);p=profile('input-contracts-v1');p['adaptive_disabled_tools']=list(TOOL_DESCRIPTIONS)
        decision,*_=AdaptiveRunner(backend,p)._route('request',{'text':'abc'})
        self.assertEqual(decision,{'executor_type':'llm','tool':None})

    def test_all_90_known_valid_bindings_remain_eligible_unless_disabled(self):
        for case in load_config(ROOT/'cases/delegation_evaluation_v3.json'):
            catalog,_=prepare_catalog(case['request'],case['payload'],DISABLED)
            expected=CASE_TO_TOOL[case['oracle_case_id']]
            if expected not in DISABLED:self.assertIn(expected,{c['name'] for c in catalog},case['case_id'])
            for c in catalog:self.assertEqual(set(c['input_schema']['required']),set(INPUT_CONTRACTS[c['name']]['properties']))

    def test_plan_is_balanced_1800_d_outcomes_with_same_attempt_budget(self):
        config=load_config(ROOT/'configs/router_trial.yaml');plan=study_plan(ROOT,config,exploratory=True)
        self.assertEqual(len(plan['jobs']),1800);self.assertEqual(plan['evaluation_use'],'exploratory')
        for i in range(0,len(plan['jobs']),2):
            a,b=plan['jobs'][i:i+2]
            self.assertEqual((a['case']['case_id'],a['repeat_id'],a['profile']['model']),(b['case']['case_id'],b['repeat_id'],b['profile']['model']))
            self.assertEqual({a['profile']['router_catalog_policy'],b['profile']['router_catalog_policy']},{'legacy','input-contracts-v1'})
            self.assertEqual(a['profile']['router_model']['semantic_max_attempts'],b['profile']['router_model']['semantic_max_attempts'])

    def test_mock_smoke_records_candidates_and_exclusions_without_real_calls(self):
        class FakeBackend:
            def generate(self,spec,messages,**kwargs):return Reply('{"executor_type":"tool","tool":"add"}',{'prompt_tokens':1,'completion_tokens':1})
            def close(self):pass
        config=load_config(ROOT/'configs/router_trial_smoke.yaml')
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{'OPENAI_API_KEY':'fixture-only-not-live'}),contextlib.redirect_stdout(StringIO()),patch('src.trial_guard.validate_next_execution'),patch('src.paper_final.validate_local_digest'):
            config['output_root']=td
            out,n=run_study(ROOT,config,smoke=True,exploratory=True,backend_factory=FakeBackend)
            rows=[json.loads(l) for l in (out/'runs.jsonl').read_text().splitlines()]
            self.assertEqual(n,4);self.assertTrue(all(r['oracle_correct'] for r in rows))
            self.assertEqual({r['router_catalog_policy'] for r in rows},{'legacy','input-contracts-v1'})
            for r in rows:
                if r['router_catalog_policy']=='input-contracts-v1':self.assertNotIn('classify_sign',r['tool_catalogs'][0]['eligible_tools'])
            analysis=load_config(out/'evaluation_config.json')
            self.assertEqual(analysis['paired_population'],'same_attempted_units')
            self.assertEqual(analysis['comparison_versions'],['catalog-baseline','catalog-contracts-v1'])

    def test_generic_runner_cannot_bypass_next_trial_guard(self):
        config=load_config(ROOT/'configs/router_trial_smoke.yaml')
        with patch('src.trial_guard.validate_next_execution',side_effect=ValueError('parent-still-running')):
            with self.assertRaisesRegex(ValueError,'parent-still-running'):
                run_study(ROOT,config,smoke=True,exploratory=True,backend_factory=lambda: (_ for _ in ()).throw(AssertionError('backend loaded')))

    def test_parent_lock_and_incomplete_results_block_next_trial(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'trial';root.mkdir();parent=Path(td)/'parent';parent.mkdir()
            (parent/'source.json').write_text(json.dumps({'study_id':'parent','output_root':'results'}))
            directory=parent/'results/parent-exploratory';directory.mkdir(parents=True)
            config={'parent_root':str(parent),'parent_study_config':'source.json','parent_expected_results':1}
            self.assertFalse(parent_state(root,config)['ready'])
            (directory/'runs.jsonl').write_text(json.dumps({'run_id':'fixture','model_id':'fixture','case_id':'fixture','repeat_id':1})+'\n')
            with (directory/'.execution.lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                self.assertFalse(parent_state(root,config)['ready'])
            self.assertTrue(parent_state(root,config)['ready'])

    def test_wording_probe_is_two_by_two_with_only_sign_phrase_removed(self):
        probe=load_config(ROOT/'cases/router_wording_probe.json')
        self.assertEqual(len(probe['pairs'])*len(probe['policies'])*len(probe['wordings'])*probe['repeats'],20)
        for pair in probe['pairs']:self.assertEqual(pair['without_sign_phrase'],pair['original_request'].replace('부호를 유지한 ',''))

    def test_prepare_pins_completed_parent_then_detects_code_or_parent_result_changes(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'trial';parent=Path(td)/'parent';root.mkdir();parent.mkdir()
            for folder in ('src','scripts','config','configs','cases'):
                (root/folder).mkdir()
                for file in (ROOT/folder).glob('*'):
                    if file.name in ('router_trial_frozen.yaml','router_trial_freeze.json'):continue
                    if file.is_file():shutil.copyfile(file,root/folder/file.name)
            (parent/'source.json').write_text(json.dumps({'study_id':'parent','output_root':'results','environment_file':'env.json'}))
            (parent/'env.json').write_text(json.dumps({'openai_model_id':'gpt-6-luna','ollama_model_digest':'fixture-digest'}))
            directory=parent/'results/parent-exploratory';directory.mkdir(parents=True)
            raw=directory/'runs.jsonl';row={'run_id':'fixture','model_id':'fixture','case_id':'fixture','repeat_id':1};raw.write_text(json.dumps(row)+'\n')
            cfg=load_config(root/'configs/router_trial.yaml');cfg.update(parent_root=str(parent),parent_study_config='source.json',parent_expected_results=1)
            (root/'configs/router_trial.yaml').write_text(json.dumps(cfg))
            prepared=prepare(root);frozen=require_frozen(root)
            self.assertEqual(prepared,'configs/router_trial_frozen.yaml')
            self.assertEqual(frozen['rejection_sources'][0]['path'],str(raw))
            validate_next_execution(root,frozen,exploratory=True)
            code=root/'src/tool_catalog.py';original=code.read_bytes();code.write_bytes(original+b'\n# fixture change\n')
            with self.assertRaisesRegex(ValueError,'code changed'):require_frozen(root)
            code.write_bytes(original);raw.write_text(json.dumps(dict(row,attempt_id=2))+'\n')
            with self.assertRaisesRegex(ValueError,'Parent results changed'):require_frozen(root)

    def test_mock_wording_probe_records_twenty_local_router_calls_and_raw_choices(self):
        from scripts.run_router_wording_probe import run_probe
        class FakeLocalBackend:
            providers=[]
            def generate(self,spec,messages,**kwargs):
                self.providers.append(spec['provider']);request=json.loads(messages[1]['content'])['request']
                allowed=kwargs['response_schema']['properties']['tool']['enum']
                tool='classify_sign' if '부호를 유지한' in request and 'classify_sign' in allowed else 'divide'
                return Reply(json.dumps({'executor_type':'tool','tool':tool}),{'prompt_tokens':1,'completion_tokens':1})
            def close(self):pass
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            for name in ['cases/router_wording_probe.json','cases/delegation_evaluation_v3.json','config/router_group_d.json']:
                target=root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((ROOT/name).read_bytes())
            (root/'configs').mkdir();cfg=load_config(ROOT/'configs/router_trial.yaml');(root/'configs/router_trial_frozen.yaml').write_text(json.dumps(cfg))
            backend=FakeLocalBackend()
            with patch('scripts.run_router_wording_probe.require_frozen',return_value=cfg),patch('scripts.run_router_wording_probe.validate_local_digest'):
                path=run_probe(root,backend_factory=lambda:backend)
            rows=[json.loads(l) for l in path.read_text().splitlines()]
            self.assertEqual(len(rows),20);self.assertEqual(backend.providers,['ollama']*20)
            self.assertEqual(sum(r['selector_correct'] for r in rows),15)
            self.assertTrue(all(r['model_calls']==1 and len(r['response_trace'])==1 for r in rows))


if __name__=='__main__':unittest.main()
