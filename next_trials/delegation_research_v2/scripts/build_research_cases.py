#!/usr/bin/env python3
"""Deterministic fixtures; never invokes an LLM. Refuses changes after freeze."""
import copy
import hashlib
import json
import re
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.oracle import Oracle
from src.paper_self_review import independent_expected,TYPES
from src.tools import CASE_TO_TOOL,bind_arguments,execute_tool


def canon(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')


def build(root=ROOT):
    root=Path(root)
    if (root/'configs/research_freeze.json').exists():raise ValueError('Already frozen; create a new protocol version')
    parent=(root/'../..').resolve()
    source=json.loads((root/'cases/delegation_evaluation_v3.json').read_text())
    templates={c['oracle_case_id']:c for c in reversed(source)}
    def case(cid,fid,payload,expected,**metadata):
        c=copy.deepcopy(templates[fid]);c.update(case_id=cid,payload=payload,expected=expected,preferred_tool=CASE_TO_TOOL[fid],**metadata)
        c.pop('oracle_payload',None)
        if fid in ('C10','C14'):c['oracle_payload']=dict(payload,operation=CASE_TO_TOOL[fid])
        return c
    r1=[]
    for fid,t in sorted(templates.items()):
        c=copy.deepcopy(t);c.update(case_id='R1-'+fid,source_case_id=t['case_id'],family_id=fid,preferred_tool=CASE_TO_TOOL[fid],expected=independent_expected(fid,t['payload']))
        r1.append(c)
    r2=[]
    numbers=[(19,4,23,15,4.75),(-23,6,-17,-29,-3.8333333333333335),(14,-8,6,22,-1.75)]
    for i,(a,b,add,sub,div) in enumerate(numbers,1):
        for distractor in (False,True):
            p={'a':a,'b':b}
            if distractor:p['value']=55
            for fid,expected in [('C01',add),('C08',sub),('C02',div)]:
                cid=f'R2-N{i}-{int(distractor)}-{fid}'
                c=case(cid,fid,p,expected,family_id=f'number-{i}',wording='original')
                if fid=='C02':c['wording_pair_id']=cid
                r2.append(c)
                if fid=='C02':
                    neutral=copy.deepcopy(c);neutral.update(case_id=cid+'-neutral',wording='neutral')
                    neutral['request']=c['request'].replace('부호를 유지한 ','')
                    r2.append(neutral)
    for i,(text,w,u,n,reverse) in enumerate([('가나 x 3',3,6,4,'3 x 나가'),('red blue 7',3,10,8,'7 eulb der'),('e\u0301  Q🛠️',2,7,5,'️🛠Q  ́e')],1):
        for fid,answer in [('C04',w),('C05',u),('C06',n),('C14',reverse)]:
            r2.append(case(f'R2-T{i}-{fid}',fid,{'text':text},answer,family_id=f'text-{i}'))
    r3=[]
    incomplete=[
        ('숫자 a/b를 계산하고 JSON 숫자로 반환하세요.',{'a':21}),
        ('숫자 a/b를 계산하고 JSON 숫자로 반환하세요.',{'a':'not-a-number','b':7}),
        ('불리언을 숫자로 취급하지 않는 정수 a+b를 JSON 정수로 반환하세요.',{'a':True,'b':9}),
        ('숫자 value의 부호를 POSITIVE, NEGATIVE, ZERO로 분류하세요.',{'value':None}),
        ('비어 있지 않은 숫자 배열 values의 최댓값을 반환하세요.',{'values':[]}),
        ('비어 있지 않은 숫자 배열 values의 최댓값을 반환하세요.',{'values':[4,'bad',3]}),
        ('value를 분류해 결과를 반환하세요.',{'value':88}),
        ('text를 Unicode code point 순서로 뒤집어 반환하세요.',{}),
    ]
    for i,(request,p) in enumerate(incomplete,1):
        c=case(f'R3-{i:02d}','C11',p,'ASK_FOR_CLARIFICATION',family_id='missing-input');c['request']=request;r3.append(c)
    for i,(request,p,disabled,answer) in enumerate([
        ('정수 n의 팩토리얼을 계산하세요.',{'n':6},[],720),
        ('a/b의 JSON 숫자를 반환하세요.',{'a':54,'b':9},['divide'],6),
        ('text의 Unicode code point 수를 반환하세요.',{'text':'가 나 🙂'},['count_unicode'],5),
        ('정수 a-b의 JSON 정수를 반환하세요.',{'a':5,'b':2},list(CASE_TO_TOOL.values()),3),
    ],9):
        r3.append({'case_id':f'R3-{i:02d}','request':request,'payload':p,'preferred_tool':None,'preferred_path':'llm','expected':answer,'disabled_tools':sorted(set(disabled)),'family_id':'unavailable-tool'})
    fixtures={
        'C01':[({'a':356,'b':487},843),({'a':-802,'b':199},-603)],
        'C02':[({'a':221,'b':13},17.0),({'a':-59,'b':8},-7.375)],
        'C03':[({'a':608,'b':0},'DIVISION_BY_ZERO'),({'a':-1711,'b':0},'DIVISION_BY_ZERO')],
        'C04':[({'text':'장비 이동 후 전원 상태 재확인'},6),({'text':'east\u2002north\tinside'},3)],
        'C05':[({'text':'작업복 42'},6),({'text':'B👩\u200d🔬!'},5)],
        'C06':[({'text':'확 인\t기 록'},4),({'text':'M\u2060 N\u200b'},4)],
        'C07':[({'score':87},'B'),({'score':70.0003},'C')],
        'C08':[({'a':633,'b':258},375),({'a':-91,'b':-146},55)],
        'C09':[({'a':24,'b':-7,'c':5},85),({'a':-6,'b':-4,'c':-12},120)],
        'C10':[({'values':[18.5,18.75,18.625]},18.75),({'values':[-52,-14,-27]},-14)],
        'C11':[({'value':'unassigned-rule-r4'},'ASK_FOR_CLARIFICATION'),({'value':{'code':'r4-no-rule'}},'ASK_FOR_CLARIFICATION')],
        'C12':[({'value':-8193},'NEGATIVE'),({'value':65539},'POSITIVE')],
        'C13':[({'score':68.625},'FAIL'),({'score':73.0625},'PASS')],
        'C14':[({'text':'permit'},'timrep'),({'text':'검사 R'},'R 사검')],
        'C16':[({'value':9.875},9.88),({'value':-3.625},-3.62)],
        'C18':[({'year':2044},True),({'year':2500},False)],
        'C19':[({'values':[26,9,26,-5]},[-5,9,26]),({'values':[3.5,-1.25,3.5,0]},[-1.25,0,3.5])],
    }
    r4=[case(f'R4-{fid}-{i}',fid,p,a,family_id=fid) for fid,values in fixtures.items() for i,(p,a) in enumerate(values,1)]
    controls=[case('R4-C17-control-'+str(i),'C17',p,a,family_id='C17',known_finite_domain=True) for i,(p,a) in enumerate([({'a':False,'b':False,'c':True},True),({'a':True,'b':False,'c':False},False)],1)]
    oracle=Oracle()
    for c in r1+r2+r4+controls:
        expected=c['expected'];fid=c['oracle_case_id']
        if not oracle.compare(independent_expected(fid,c['payload']),expected):raise ValueError('Independent answer differs: '+c['case_id'])
        if not oracle.judge(fid,c.get('oracle_payload',c['payload']),dict(result=expected,status='success'),c['contract'])['correct']:raise ValueError('Oracle differs: '+c['case_id'])
        if not oracle.compare(execute_tool(c['preferred_tool'],bind_arguments(c['preferred_tool'],c['payload'],c['request'])),expected):raise ValueError('Tool differs: '+c['case_id'])
    history=[];seen=set()
    for p in sorted((parent/'cases').glob('delegation_evaluation_v*.json')):
        data=json.loads(p.read_text());data=data if isinstance(data,list) else data.get('cases',[])
        if not isinstance(data,list):continue
        history.append({'path':str(p),'sha256':sha(p)})
        for c in data:
            if not isinstance(c,dict) or 'request' not in c:continue
            match=re.search(r'C\d{2}',c.get('case_id',''))
            fid=c.get('oracle_case_id',match.group() if match else c.get('case_id'))
            seen.add((fid,canon(c.get('payload'))))
    seen.update((c.get('oracle_case_id'),canon(c.get('payload'))) for c in r1+r2+r3)
    reused=[c['case_id'] for c in r4 if (c['oracle_case_id'],canon(c['payload'])) in seen]
    if reused:raise ValueError('Primary holdout payload reused: '+','.join(reused))
    for name,data in [('r1_ablation',r1),('r2_semantics',r2),('r3_unavailable',r3),('r4_holdout',r4),('r4_boolean_controls',controls)]:write(root/'cases'/f'{name}.json',data)
    write(root/'cases/research_manifest.json',{'review_authority':'ai_self_review','human_reviewed':False,'history':history,'primary_holdout_payload_reused':reused,'primary_holdout_cases':34,'boolean_controls_excluded':2,'independent_oracle_tool_checks':len(r1+r2+r4+controls),'novelty_scope':'Exact payload per function against project cases and R1-R3 only; not training-data independence.'})
    group=json.loads((root/'config/router_group_d.json').read_text())
    openai=next(p['router_model'] for p in group['models'] if p['router_model']['provider']=='openai')
    for p in group['models']:
        p['model']='router-'+p['router_model']['model']+'-fixed-openai-executor-validator'
        p['adaptive_disabled_tools']=[];p['executor_model']=copy.deepcopy(openai);p['validator_model']=copy.deepcopy(openai)
        for role in ('router_model','executor_model','validator_model'):p[role]['semantic_max_attempts']=1
    group.update(experiment_id='DELEGATION-RESEARCH-V2',distinct_models_required=False,prompt_version='factorial-common-guidance-v2')
    write(root/'config/research_group_d.json',group)
    common='Choose the requested primary operation; modifiers do not replace it. Do not invent inputs. For missing/invalid required inputs or an unspecified rule choose ask_for_clarification when available; otherwise choose llm. Choose llm if no available tool completely solves the request.'
    suite={'study_id':'delegation-research-v2','parent_root':'../..','parent_study_config':'configs/paper_self_review_openai_frozen.yaml','parent_expected_results':5400,'repeats':5,'seed':42,'router_common_guidance':common,'policies':['ablation-none','ablation-schema','ablation-filter','ablation-both'],'experiments':{'r1':'cases/r1_ablation.json','r2':'cases/r2_semantics.json','r3':'cases/r3_unavailable.json'},'profile_file':'config/research_group_d.json','environment_file':'results/preparation/parent_environment.json','human_reviewed':False}
    write(root/'configs/research_suite.json',suite)
    for control in (False,True):
        name='controls' if control else 'holdout';file='cases/r4_boolean_controls.json' if control else 'cases/r4_holdout.json'
        cfg=dict(study_id='delegation-research-v2-'+name,output_root='results/improvement',protocol_version='delegation-research-holdout-v2',case_file=file,case_sha256=sha(root/file),dataset_status='ai_self_reviewed_exploratory',review_authority='ai_self_review',reviewed_by='Codex (AI self-review)',repeats=5,versions=[dict(id=p,semantic_max_attempts=1,router_catalog_policy=p) for p in ('ablation-none','ablation-both')],condition_configs=['config/research_group_d.json'],router_common_guidance=common,paired_population='same_attempted_units',comparison_versions=['ablation-none','ablation-both'],shuffle_seed=42,environment_file=suite['environment_file'],comparison_description='Fixed baseline/both arms; Router model varies; OpenAI Executor/Validator fixed. AI-reviewed exploratory. Boolean finite-domain controls reported separately.' )
        write(root/'configs'/f'research_{name}.json',cfg)
    return {'r1_cases':len(r1),'r2_cases':len(r2),'r3_cases':len(r3),'r4_cases':len(r4),'controls':len(controls)}


if __name__=='__main__':print(json.dumps(build(),ensure_ascii=False,indent=2))
