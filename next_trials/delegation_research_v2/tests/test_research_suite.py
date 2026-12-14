import contextlib
import copy
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from src.adaptive_runner import AdaptiveRunner
from src.backend import Reply
from src.improvement import run_study,study_plan
from src.research_protocol import CONFIG,FREEZE,canonical,code_hashes,jobs,key,plan,prepare,public_hash,read,require_frozen,rows,save,sha,validate_holdout,validate_cases
from src.research_runner import run,score
from src.research_analysis import analyze,paired_effect
from src.research_faults import run_faults,bounded_call
from src.tool_catalog import prepare_catalog

ROOT=Path(__file__).resolve().parents[1]

class FakeBackend:
    calls=0
    messages=[]
    response={'executor_type':'tool','tool':'add'}
    error=None
    def generate(self,spec,messages,**kwargs):
        type(self).calls+=1;type(self).messages.append(copy.deepcopy(messages))
        if self.error:raise self.error
        return Reply(json.dumps(self.response),{'prompt_tokens':2,'completion_tokens':1})
    def close(self):pass

@contextlib.contextmanager
def fixture(blocked=False,pair=False):
    with tempfile.TemporaryDirectory() as td:
        trial=Path(td)/'trial';trial.mkdir();parent=Path(td)/'parent';parent.mkdir()
        for folder in ('src','scripts','config','configs','cases'):shutil.copytree(ROOT/folder,trial/folder,ignore=shutil.ignore_patterns('__pycache__'))
        cfg=read(trial/CONFIG);cfg.update(parent_root=str(parent),parent_study_config='parent.json',parent_expected_results=1,repeats=1)
        save(trial/CONFIG,cfg)
        parentcase=read(trial/'cases/r1_ablation.json')[0]
        save(parent/'cases.json',[parentcase]);save(parent/'env.json',{'ollama_model_digest':'fixture-digest'})
        save(parent/'parent.json',dict(study_id='parent',output_root='results',case_file='cases.json',environment_file='env.json'))
        record=dict(run_id='parent',model_id='fixture',case_id=parentcase['case_id'],repeat_id=1,case_hash=hashlib.sha256(json.dumps(parentcase,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),request_rejected=blocked)
        directory=parent/'results/parent-exploratory';directory.mkdir(parents=True);(directory/'runs.jsonl').write_text(json.dumps(record)+'\n')
        manifest=read(trial/'cases/research_manifest.json');manifest['history']=[];save(trial/'cases/research_manifest.json',manifest)
        for e,file in cfg['experiments'].items():
            data=read(trial/file)
            if e=='r2' and pair:
                c=next(c for c in data if c.get('wording_pair_id'));data=[x for x in data if x.get('wording_pair_id')==c['wording_pair_id']]
            else:data=data[:1]
            save(trial/file,data)
        # A small but otherwise identical holdout for mocked pipeline execution.
        holdout=read(trial/'cases/r4_holdout.json')[:1];save(trial/'cases/r4_holdout.json',holdout)
        h=read(trial/'configs/research_holdout.json');h['case_sha256']=sha(trial/h['case_file']);save(trial/'configs/research_holdout.json',h)
        FakeBackend.calls=0;FakeBackend.messages=[];FakeBackend.error=None
        # Test state transitions on tiny fixtures; full fixture validation is tested below.
        with patch('src.research_protocol.validate_cases',return_value={'mock_fixture':True}):yield trial,parent

def complete_development(root):
    config=read(root/CONFIG)
    for e in config['experiments']:
        path=root/'results/research'/e/'runs.jsonl';path.parent.mkdir(parents=True,exist_ok=True)
        data=[dict(experiment=e,case_id=j['case']['case_id'],model_id=j['profile']['router_model']['model'],policy=j['policy'],repeat_id=j['repeat_id'],freeze_sha256=sha(root/FREEZE)) for j in jobs(root,config,e)]
        path.write_text(''.join(json.dumps(r)+'\n' for r in data))

class ResearchSuiteTests(unittest.TestCase):
    def test_all_literal_answers_and_holdout_novelty_are_rechecked(self):
        checks=validate_cases(ROOT)
        self.assertEqual(checks['independent_oracle_tool_checks'],90)
        self.assertEqual(checks['holdout_payload_reused'],[]);self.assertFalse(checks['human_reviewed'])

    def test_factorial_cells_separate_disclosure_and_filter(self):
        for policy,disclose,filtered in [('ablation-none',False,False),('ablation-schema',True,False),('ablation-filter',False,True),('ablation-both',True,True)]:
            catalog,report=prepare_catalog('a/b',{'a':19,'b':4},policy=policy)
            self.assertEqual('input_schema' in catalog[0],disclose)
            self.assertEqual('classify_sign' not in report['eligible_tools'],filtered)
            self.assertTrue({'add','subtract','divide'}<=set(report['eligible_tools']))

    def test_instruction_is_identical_across_ablation_cells_and_no_gold_leaks(self):
        cfg=read(ROOT/CONFIG);example=[j for j in jobs(ROOT,cfg,'r1') if j['case']['oracle_case_id']=='C01'][:4];prompts=[]
        for j in example:
            backend=FakeBackend();AdaptiveRunner(backend,j['profile'])._route(j['case']['request'],j['case']['payload'])
            messages=FakeBackend.messages[-1];prompts.append(messages[0]['content'])
            public=json.loads(messages[1]['content'])
            self.assertEqual(set(public),{'request','payload','allowed_tools'})
            self.assertNotIn('expected',public);self.assertNotIn('preferred_tool',public);self.assertNotIn('case_id',public)
        self.assertEqual(len(set(prompts)),1)

    def test_plan_counts_and_balanced_pairs(self):
        cfg=read(ROOT/CONFIG)
        for e,n in [('r1',720),('r2',1440),('r3',480)]:
            planned=jobs(ROOT,cfg,e);self.assertEqual(len(planned),n);self.assertEqual(len({key(j) for j in planned}),n)
            for i in range(0,n,4):
                block=planned[i:i+4];self.assertEqual(len({(j['case']['case_id'],j['repeat_id'],j['profile']['model']) for j in block}),1)
                self.assertEqual({j['policy'] for j in block},set(cfg['policies']))

    def test_semantic_confusables_survive_filter_with_compatible_distractor(self):
        cases=read(ROOT/'cases/r2_semantics.json');c=next(c for c in cases if c['oracle_case_id']=='C02' and 'value' in c['payload'])
        _,report=prepare_catalog(c['request'],c['payload'],policy='ablation-both')
        self.assertTrue({'add','subtract','divide','classify_sign'}<=set(report['eligible_tools']))
        scored=score({'executor_type':'tool','tool':'classify_sign'},c)
        self.assertTrue(scored['compatible_selection']);self.assertFalse(scored['preferred_hit']);self.assertFalse(scored['native_result_correct'])

    def test_wording_pairs_change_only_sign_modifier(self):
        cases=read(ROOT/'cases/r2_semantics.json');originals=[c for c in cases if c.get('wording_pair_id') and c['wording']=='original'];self.assertEqual(len(originals),6)
        for c in originals:
            neutral=next(n for n in cases if n.get('wording_pair_id')==c['wording_pair_id'] and n['wording']=='neutral')
            self.assertEqual(neutral['request'],c['request'].replace('부호를 유지한 ',''));self.assertEqual(c['payload'],neutral['payload']);self.assertEqual(c['expected'],neutral['expected'])

    def test_missing_input_and_unavailable_function_are_distinct_targets(self):
        data=read(ROOT/'cases/r3_unavailable.json')
        self.assertEqual(sum(c.get('preferred_tool')=='ask_for_clarification' for c in data),8)
        self.assertEqual(sum(c.get('preferred_path')=='llm' for c in data),4)
        self.assertIsNone(score({'executor_type':'llm','tool':None},data[0])['native_result_correct'])
        c=data[-1];catalog,_=prepare_catalog(c['request'],c['payload'],c['disabled_tools'],'ablation-both');self.assertEqual(catalog,[])

    def test_holdout_roles_and_finite_domain_separation(self):
        h=read(ROOT/'configs/research_holdout.json');p=study_plan(ROOT,h,exploratory=True);self.assertEqual(len(p['jobs']),680)
        self.assertEqual(len(read(ROOT/'cases/r4_holdout.json')),34);self.assertNotIn('C17',{c['oracle_case_id'] for c in p['cases']})
        self.assertEqual(len(study_plan(ROOT,read(ROOT/'configs/research_controls.json'),exploratory=True)['jobs']),40)
        for j in p['jobs']:
            profile=j['profile'];self.assertEqual(profile['executor_model'],profile['validator_model']);self.assertEqual(profile['executor_model']['model'],'gpt-6-luna');self.assertEqual(profile['adaptive_disabled_tools'],[])
            self.assertEqual(profile['router_model']['semantic_max_attempts'],1)
        manifest=read(ROOT/'cases/research_manifest.json');self.assertEqual(manifest['primary_holdout_payload_reused'],[]);self.assertFalse(manifest['human_reviewed'])

    def test_freeze_detects_code_parent_and_config_changes(self):
        with fixture() as (root,parent):
            prepare(root);require_frozen(root)
            file=root/'src/research_runner.py';original=file.read_bytes();file.write_bytes(original+b'\n')
            with self.assertRaisesRegex(ValueError,'code changed'):require_frozen(root)
            file.write_bytes(original);config=root/CONFIG;original=config.read_bytes();config.write_bytes(original+b'\n')
            with self.assertRaisesRegex(ValueError,'artifact changed'):require_frozen(root)
            config.write_bytes(original);source=parent/'results/parent-exploratory/runs.jsonl';source.write_text(source.read_text()+'\n')
            # A blank line is invalid JSON, so a valid row mutation is used instead.
            source.write_text(source.read_text().rstrip()+' '+ '\n')
            with self.assertRaisesRegex(ValueError,'Parent results changed'):require_frozen(root)

    def test_incomplete_parent_blocks_before_any_backend(self):
        with fixture() as (root,parent):
            source=parent/'results/parent-exploratory/runs.jsonl';source.write_text('')
            with self.assertRaisesRegex(ValueError,'incomplete'):prepare(root)
            with self.assertRaises(ValueError):run(root,'r1',FakeBackend,check_environment=False)
            self.assertEqual(FakeBackend.calls,0)

    def test_router_resume_keeps_failures_as_outcomes_and_records_raw_trace(self):
        with fixture() as (root,parent),contextlib.redirect_stdout(StringIO()):
            prepare(root);FakeBackend.error=ValueError('injected malformed output')
            out,n=run(root,'r1',FakeBackend,max_jobs=1,check_environment=False);self.assertEqual(n,1)
            FakeBackend.error=None;run(root,'r1',FakeBackend,check_environment=False)
            data=rows(out/'runs.jsonl');self.assertEqual(len(data),8);self.assertEqual(sum(bool(r.get('error_type')) for r in data),1)
            self.assertEqual(FakeBackend.calls,8);self.assertEqual(len(data[0]['response_trace']),1)
            self.assertFalse(data[0]['preferred_hit']);self.assertTrue(data[0]['attempted'])
            _,n=run(root,'r1',FakeBackend,check_environment=False);self.assertEqual(n,0);self.assertEqual(FakeBackend.calls,8)

    def test_inherited_rejection_matches_public_input_despite_new_case_id(self):
        with fixture(blocked=True) as (root,parent),contextlib.redirect_stdout(StringIO()):
            prepare(root);out,_=run(root,'r1',FakeBackend,check_environment=False)
            self.assertEqual(FakeBackend.calls,0);self.assertTrue(all(not r['attempted'] for r in rows(out/'runs.jsonl')))

    def test_new_rejection_blocks_both_wordings_across_models(self):
        class Rejection(ValueError):request_rejected=True
        with fixture(pair=True) as (root,parent),contextlib.redirect_stdout(StringIO()):
            prepare(root);FakeBackend.error=Rejection('explicit fixture provider refusal')
            out,n=run(root,'r2',FakeBackend,check_environment=False);self.assertEqual(n,16)
            self.assertEqual(FakeBackend.calls,1);self.assertEqual(sum(r['attempted'] for r in rows(out/'runs.jsonl')),1)

    def test_environment_check_precedes_backend_creation(self):
        with fixture() as (root,parent):
            prepare(root)
            with patch('src.research_runner.validate_local_digest',side_effect=ValueError('digest differs')):
                with self.assertRaisesRegex(ValueError,'digest differs'):run(root,'r1',FakeBackend)
            self.assertEqual(FakeBackend.calls,0)

    def test_hard_interruption_journal_prevents_blind_resend(self):
        with fixture() as (root,parent),contextlib.redirect_stdout(StringIO()):
            prepare(root);out,_=run(root,'r1',FakeBackend,max_jobs=1,check_environment=False)
            (out/'runs.jsonl').write_text('')
            with self.assertRaisesRegex(ValueError,'Uncertain interrupted request'):run(root,'r1',FakeBackend,check_environment=False)
            self.assertEqual(FakeBackend.calls,1)

    def test_holdout_gate_and_development_snapshot(self):
        with fixture() as (root,parent):
            prepare(root);cfg=read(root/'configs/research_holdout.json')
            with self.assertRaisesRegex(ValueError,'Complete R1-R3'):validate_holdout(root,cfg,True)
            complete_development(root);validate_holdout(root,cfg,True)
            with self.assertRaisesRegex(ValueError,'development stages are closed'):run(root,'r1',FakeBackend,check_environment=False)
            path=root/'results/research/r1/runs.jsonl';path.write_text(path.read_text().rstrip()+' \n')
            with self.assertRaisesRegex(ValueError,'Development results changed'):validate_holdout(root,cfg,True)

    def test_generic_pipeline_enforces_holdout_guard(self):
        cfg=read(ROOT/'configs/research_holdout.json')
        with patch('src.research_protocol.validate_holdout',side_effect=ValueError('stage pending')):
            with self.assertRaisesRegex(ValueError,'stage pending'):run_study(ROOT,cfg,exploratory=True,backend_factory=FakeBackend)

    def test_mock_full_pipeline_and_resume_use_fixed_roles(self):
        with fixture() as (root,parent),patch.dict(os.environ,{'OPENAI_API_KEY':'fixture-only-not-live'}),patch('src.paper_final.validate_local_digest'),contextlib.redirect_stdout(StringIO()):
            prepare(root);complete_development(root);cfg=read(root/'configs/research_holdout.json')
            out,n=run_study(root,cfg,exploratory=True,resume=True,backend_factory=FakeBackend)
            self.assertEqual(n,20);data=rows(out/'runs.jsonl');self.assertTrue(all(r['oracle_correct'] for r in data))
            self.assertEqual(FakeBackend.calls,20)
            _,n=run_study(root,cfg,exploratory=True,resume=True,backend_factory=FakeBackend);self.assertEqual(n,0)
            analysis=read(out/'evaluation_config.json');self.assertEqual(analysis['paired_population'],'same_attempted_units');self.assertEqual(analysis['comparison_versions'],['ablation-none','ablation-both'])

    def test_fault_injection_reports_semantic_and_type_false_approvals(self):
        with tempfile.TemporaryDirectory() as td:
            r=run_faults(td);self.assertEqual(r['model_calls'],0);self.assertEqual(len(r['guard_scenarios']),11)
            cases={c['scenario']:c for c in r['guard_scenarios']}
            self.assertTrue(cases['wrong_consistent_tool']['guards']['typed_replay']['false_approval'])
            self.assertTrue(cases['integer_as_float']['guards']['typed_replay']['false_approval'])
            self.assertFalse(cases['boolean_numeric_input']['guards']['typed_replay']['accepted'])
            self.assertEqual(r['bounded_invocations']['permanent_timeout']['attempts'],2);self.assertEqual(r['bounded_invocations']['deterministic_exception']['attempts'],1);self.assertEqual(r['bounded_invocations']['timeout_once']['state'],'recovered')

    def test_analysis_matches_denominators_and_rejects_duplicate_rows(self):
        with fixture() as (root,parent),contextlib.redirect_stdout(StringIO()):
            prepare(root);run(root,'r1',FakeBackend,check_environment=False);out=analyze(root);report=read(out/'report.json')
            self.assertEqual(report['audit'][0]['saved'],8);self.assertTrue(all(c['paired_n']==1 for c in report['component_contrasts'] if c['experiment']=='r1'))
            path=root/'results/research/r1/runs.jsonl';path.write_text(path.read_text()+path.read_text().splitlines()[0]+'\n')
            with self.assertRaisesRegex(ValueError,'Duplicate'):analyze(root)

    def test_cluster_bootstrap_keeps_repeats_in_family(self):
        effect=paired_effect([('family-a',False,True)]*5+[('family-b',True,False)]*5,iterations=100)
        self.assertEqual(effect['clusters'],2);self.assertEqual(effect['paired_n'],10);self.assertEqual(effect['delta'],0)
        self.assertIsNone(effect['ci95'])

if __name__=='__main__':unittest.main()
