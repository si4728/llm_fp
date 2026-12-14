#!/usr/bin/env python3
"""Read-only synthesis of completed local experiments. No model backend is created."""
from __future__ import annotations
from collections import Counter,defaultdict
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import statistics
import sys
from zoneinfo import ZoneInfo

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
TRIAL=ROOT/'next_trials/delegation_research_v2'
sys.path.insert(0,str(TRIAL))
from src.research_protocol import require_frozen,jobs,key,row_key,public_hash
from src.research_runner import score
from src.research_analysis import paired_effect,cluster_effect
from src.evaluation import bootstrap_pairs
from src.oracle import Oracle
from src.paper_self_review import independent_expected
from src.tools import CASE_TO_TOOL

PROVENANCE={}
AUDITS=[]
POLICIES=['ablation-none','ablation-schema','ablation-filter','ablation-both']
LABELS={'ablation-none':'기본','ablation-schema':'명세만','ablation-filter':'필터만','ablation-both':'명세＋필터'}
MODELS=['gpt-6-luna','qwen2.5:3b']

def digest(data):return hashlib.sha256(data).hexdigest()
def read(path,lines=False):
    path=Path(path);raw=path.read_bytes();relative=str(path.relative_to(ROOT))
    previous=PROVENANCE.get(relative)
    if previous and previous['sha256']!=digest(raw):raise ValueError('Source changed while reading: '+relative)
    PROVENANCE[relative]={'sha256':digest(raw),'bytes':len(raw)}
    return [json.loads(l) for l in raw.decode().splitlines()] if lines else json.loads(raw)
def save(path,value):Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
def assert_equal(actual,expected,message):
    if actual!=expected:raise ValueError(f'{message}: {actual!r} != {expected!r}')
def pct(n,d):return 100*n/d if d else None
def p95(values):return sorted(values)[math.ceil((len(values)-1)*.95)] if values else None
def summary(records,correct_field='oracle_correct',latency_field='total_latency_ms'):
    values=[r[latency_field] for r in records if r.get(latency_field) is not None]
    n=len(records);correct=sum(r[correct_field] is True for r in records)
    return dict(n=n,correct=correct,rate_pct=pct(correct,n),errors=sum(bool(r.get('error_type')) for r in records),mean_ms=statistics.mean(values) if values else None,p95_ms=p95(values),first_started=min((r['started_at'] for r in records),default=None),last_ended=max((r['ended_at'] for r in records),default=None))
def pipeline_key(r):return tuple(r[k] for k in ('run_id','model_id','case_id','repeat_id'))
def pipeline(directory,config,expected_count,label):
    manifest=read(directory/'manifest.json');cases=read(directory/'cases.json');data=read(directory/'runs.jsonl',True)
    assert_equal(manifest['configuration'],config,label+' configuration')
    bycase={c['case_id']:c for c in cases};conditions=manifest['expected_conditions']
    expected={(c['run_id'],c['model_id'],case_id,repeat) for c in conditions for case_id in bycase for repeat in range(1,config['repeats']+1)}
    seen=[pipeline_key(r) for r in data]
    assert_equal(len(data),expected_count,label+' row count');assert_equal(len(set(seen)),len(data),label+' duplicates');assert_equal(set(seen),expected,label+' expected keys')
    for r in data:
        c=bycase[r['case_id']]
        assert_equal(r['case_hash'],digest(json.dumps(c,ensure_ascii=False,sort_keys=True).encode()),label+' case hash')
        output=r.get('executor_parsed')
        graded=False if r.get('error_type') else Oracle().judge(c['oracle_case_id'],c.get('oracle_payload',c['payload']),output,c['contract'])['correct']
        assert_equal(graded,r['oracle_correct'],label+' Oracle grade')
        if r.get('not_executed_due_to_provider_rejection'):raise ValueError('Unexpected skipped unit: '+label)
        if any(c.get('provider') not in ('openai','ollama') for c in r['response_trace']):raise ValueError('Unexpected provider/mock call')
    totals=summary(data);totals.update(stage=label,metric='oracle_final_correctness',unique_keys=len(set(seen)),duplicates=0,missing=0,unexecuted=0)
    AUDITS.append(totals)
    return data,bycase,conditions

def parent_tables():
    config=read(ROOT/'configs/paper_self_review_openai_frozen.yaml');freeze=read(ROOT/config['freeze_file'])
    for group in ('source_code_sha256','files_sha256'):
        for relative,expected in freeze[group].items():
            raw=(ROOT/relative).read_bytes()
            assert_equal(digest(raw),expected,'Parent frozen artifact '+relative)
    directory=ROOT/config['output_root']/(config['study_id']+'-exploratory')
    data,cases,conditions=pipeline(directory,config,5400,'parent_v3')
    mapping={(c['run_id'],c['model_id']):c for c in conditions};grouped=defaultdict(list)
    for r in data:grouped[(mapping[(r['run_id'],r['model_id'])]['version'],r['experimental_group'])].append(r)
    rows=[dict(version=version,group=group,**summary(grouped[(version,group)])) for version in ('baseline-no-repair','format-repair-v1') for group in 'ABCD']
    directional=[]
    for group in ('C','D'):
        for model in sorted({r['model_id'] for r in data if r['experimental_group']==group}):
            selected=[r for r in data if r['experimental_group']==group and r['model_id']==model]
            directional.append(dict(group=group,profile=model,**summary(selected)))
    effects=[]
    for group in 'ABCD':
        for model in sorted({r['model_id'] for r in data if r['experimental_group']==group}):
            left=[r for r in data if r['experimental_group']==group and r['model_id']==model and mapping[(r['run_id'],r['model_id'])]['version']=='baseline-no-repair']
            right=[r for r in data if r['experimental_group']==group and r['model_id']==model and mapping[(r['run_id'],r['model_id'])]['version']=='format-repair-v1']
            effects.append(dict(group=group,profile=model,**bootstrap_pairs(left,right,population='same_attempted_units')))
    return dict(conditions=rows,directional=directional,paired_effects=effects,total=summary(data),errors=dict(Counter(r.get('error_message') for r in data if r.get('error_type'))))

def router_tables(suite,frozen):
    data_by_stage={};conditions=[];missing_details=[];contrasts=[];wording=[];factorial=[]
    for stage in ('r1','r2','r3'):
        path=TRIAL/'results/research'/stage/'runs.jsonl';data=read(path,True);planned=jobs(TRIAL,suite,stage);bykey={key(j):j for j in planned}
        seen=[row_key(r) for r in data]
        assert_equal(set(seen),set(bykey),stage+' expected keys');assert_equal(len(data),len(set(seen)),stage+' duplicates')
        for r in data:
            c=bykey[row_key(r)]['case']
            assert_equal(r['public_input_sha256'],public_hash(c),stage+' public input hash')
            assert_equal(r['freeze_sha256'],digest((TRIAL/'configs/research_freeze.json').read_bytes()),stage+' freeze hash')
            assert_equal(r['attempted'],True,stage+' attempted')
            if r.get('decision'):
                for field,expected in score(r['decision'],c).items():assert_equal(r.get(field),expected,stage+' score '+field)
            if r.get('error_type'):assert_equal(r['preferred_hit'],False,stage+' invalid response score')
            if stage in ('r1','r2') and r['policy'] in ('ablation-filter','ablation-both'):
                for catalog in r['tool_catalogs']:
                    if c['preferred_tool'] not in catalog['eligible_tools']:raise ValueError('Expected tool was incorrectly excluded')
        AUDITS.append(dict(stage=stage,metric='preferred_route_hit',**summary(data,'preferred_hit','routing_ms'),unique_keys=len(set(seen)),duplicates=0,missing=0,unexecuted=0))
        data_by_stage[stage]=data
        for model in MODELS:
            for policy in POLICIES:
                selected=[r for r in data if r['model_id']==model and r['policy']==policy]
                conditions.append(dict(stage=stage,model=model,policy=policy,**summary(selected,'preferred_hit','routing_ms'),llm_deferrals=sum(r.get('deferred_to_llm') is True for r in selected),incompatible=sum(r.get('compatible_selection') is False for r in selected)))
                if stage=='r3':
                    per_family={}
                    for family in ('missing-input','unavailable-tool'):
                        subset=[r for r in selected if r['family_id']==family]
                        per_family[family]=dict(n=len(subset),hits=sum(r['preferred_hit'] for r in subset),choices=dict(Counter((r.get('decision') or {}).get('tool') or (r.get('decision') or {}).get('executor_type') or 'parse_error' for r in subset)))
                    missing_details.append(dict(model=model,policy=policy,families=per_family))
        indexed={(r['case_id'],r['model_id'],r['repeat_id'],r['policy']):r for r in data}
        for model in MODELS:
            for left,right in [('ablation-none','ablation-schema'),('ablation-none','ablation-filter'),('ablation-none','ablation-both'),('ablation-schema','ablation-both'),('ablation-filter','ablation-both')]:
                pairs=[]
                for r in data:
                    if r['model_id']!=model or r['policy']!=left:continue
                    other=indexed[(r['case_id'],model,r['repeat_id'],right)]
                    assert_equal(r['public_input_sha256'],other['public_input_sha256'],'Matched public input')
                    pairs.append((r['family_id'],r['preferred_hit'],other['preferred_hit']))
                contrasts.append(dict(stage=stage,model=model,left=left,right=right,**paired_effect(pairs)))
            diffs=defaultdict(list)
            for r in data:
                if r['model_id']!=model or r['policy']!='ablation-none':continue
                v=[int(indexed[(r['case_id'],model,r['repeat_id'],p)]['preferred_hit']) for p in POLICIES];v00,v10,v01,v11=v
                for effect,delta in [('schema_main',((v10-v00)+(v11-v01))/2),('filter_main',((v01-v00)+(v11-v10))/2),('interaction',v11-v10-v01+v00)]:diffs[effect].append((r['family_id'],delta))
            for effect,values in diffs.items():factorial.append(dict(stage=stage,model=model,effect=effect,**cluster_effect(values)))
    stage='r2';data=data_by_stage[stage];definitions={c['case_id']:c for c in read(TRIAL/suite['experiments'][stage])};index={(r['wording_pair_id'],r['model_id'],r['policy'],r['repeat_id'],r['wording']):r for r in data if r.get('wording_pair_id')}
    for model in MODELS:
        for policy in POLICIES:
            pairs=[]
            for a in data:
                if a['model_id']!=model or a['policy']!=policy or a.get('wording')!='original' or not a.get('wording_pair_id'):continue
                b=index[(a['wording_pair_id'],model,policy,a['repeat_id'],'neutral')];ca=definitions[a['case_id']];cb=definitions[b['case_id']]
                for field in ('payload','expected','preferred_tool'):assert_equal(ca[field],cb[field],'Wording pair '+field)
                assert_equal(ca['request'].replace('부호를 유지한 ',''),cb['request'],'Wording manipulation')
                pairs.append((a,b))
            valid=[(a,b) for a,b in pairs if a.get('decision') is not None and b.get('decision') is not None]
            wording.append(dict(model=model,policy=policy,paired_n=len(pairs),original_hits=sum(a['preferred_hit'] for a,b in pairs),neutral_hits=sum(b['preferred_hit'] for a,b in pairs),valid_decision_pairs=len(valid),valid_decision_changes=sum(a['decision']!=b['decision'] for a,b in valid),unavailable_decision_pairs=len(pairs)-len(valid),original_choices=dict(Counter((a.get('decision') or {}).get('tool') or (a.get('decision') or {}).get('executor_type') or 'parse_error' for a,b in pairs)),neutral_choices=dict(Counter((b.get('decision') or {}).get('tool') or (b.get('decision') or {}).get('executor_type') or 'parse_error' for a,b in pairs)),independent_payload_families=3,ci95=None))
    cached=read(TRIAL/'results/research/analysis/report.json')
    for actual in conditions:
        cachedrow=next(c for c in cached['router_only_metrics'] if (c['experiment'],c['model'],c['policy'])==(actual['stage'],actual['model'],actual['policy']))
        assert_equal(cachedrow['preferred_hits'],actual['correct'],'Saved analysis preferred hits');assert_equal(cachedrow['attempted'],actual['n'],'Saved analysis denominator')
    return dict(conditions=conditions,wording=wording,missing_input=missing_details,component_contrasts=contrasts,factorial_effects=factorial)

def holdout_tables(name,count):
    config=read(TRIAL/'configs'/f'research_{name}.json');directory=TRIAL/config['output_root']/(config['study_id']+'-exploratory')
    data,cases,manifest_conditions=pipeline(directory,config,count,'r4' if name=='holdout' else 'boolean_controls')
    for c in cases.values():assert_equal(Oracle.compare(independent_expected(c['oracle_case_id'],c['payload']),c['expected']),True,'Independent expected answer')
    conditions=[];effects=[];examples=[]
    for model in MODELS:
        for policy in ('ablation-none','ablation-both'):
            selected=[r for r in data if r['role_model_ids']['planner']==model and r['router_catalog_policy']==policy]
            for r in selected:
                assert_equal(r['role_model_ids']['executor'],'gpt-6-luna','Fixed Executor');assert_equal(r['role_model_ids']['validator'],'gpt-6-luna','Fixed Validator')
            route=lambda r:(r.get('selected_route') or {}).get('executor_type')
            llm=[r for r in selected if route(r)=='llm'];tool=[r for r in selected if route(r)=='tool']
            route_hits=sum(route(r)=='tool' and (r.get('selected_route') or {}).get('tool')==CASE_TO_TOOL[r['function_id']] for r in selected)
            valid=[r for r in selected if r.get('validator_decision') in ('valid','invalid')]
            confusion=Counter(('correct' if r['oracle_correct'] else 'wrong',r['validator_decision']) for r in valid)
            correct_latencies=[r['total_latency_ms'] for r in selected if r['oracle_correct']]
            conditions.append(dict(model=model,policy=policy,**summary(selected),route_hits=route_hits,tool_paths=len(tool),llm_paths=len(llm),unparsed_route=len(selected)-len(tool)-len(llm),llm_path_correct=sum(r['oracle_correct'] for r in llm),wrong_approved=confusion[('wrong','valid')],validator_available=len(valid),validator_missing=len(selected)-len(valid),validator_confusion={f'{k[0]}_{k[1]}':v for k,v in confusion.items()},normal_return_wrong=sum(not r['oracle_correct'] and not r.get('error_type') for r in selected),correct_only_mean_ms=statistics.mean(correct_latencies) if correct_latencies else None,logical_calls=sum(r['logical_llm_call_count'] for r in selected)))
        left=[r for r in data if r['role_model_ids']['planner']==model and r['router_catalog_policy']=='ablation-none']
        right=[r for r in data if r['role_model_ids']['planner']==model and r['router_catalog_policy']=='ablation-both']
        effects.append(dict(model=model,left='ablation-none',right='ablation-both',**bootstrap_pairs(left,right,population='same_attempted_units')))
    for line,r in enumerate(data,1):
        if r['oracle_correct']:continue
        examples.append(dict(source_file=str((directory/'runs.jsonl').relative_to(ROOT)),source_line=line,case_id=r['case_id'],model=r['role_model_ids']['planner'],policy=r['router_catalog_policy'],function_id=r['function_id'],error_type=r.get('error_type'),error_message=r.get('error_message'),output=r.get('executor_parsed'),validator_decision=r.get('validator_decision'),route=r.get('selected_route')))
    return dict(conditions=conditions,paired_effects=effects,total=summary(data),failures=examples,error_classes=dict(Counter('argument_binding' if r.get('error_message')=='PAYLOAD_MISSING_value' else 'output_incomplete' if r.get('error_type') and 'max_output_tokens' in (r.get('error_message') or '') else 'json_parse' if r.get('error_type') and 'JSON_PARSE_ERROR' in (r.get('error_message') or '') else 'other' for r in data if r.get('error_type'))))

def link(path,label):return f'[{label}]({os.path.relpath(ROOT/path,OUT)})'
def table(headers,records):
    return '\n'.join(['| '+' | '.join(headers)+' |','|'+'|'.join('---' for _ in headers)+'|']+['| '+' | '.join(str(v) for v in row)+' |' for row in records])
def ratio(row):return f'{row["correct"]}/{row["n"]} ({row["rate_pct"]:.2f}%)'
def find(tables,stage,model,policy):return next(r for r in tables['router']['conditions'] if (r['stage'],r['model'],r['policy'])==(stage,model,policy))
def short(model):return 'OpenAI' if model=='gpt-6-luna' else 'Qwen2.5-3B'
def ci(effect,scaled=False):
    if scaled:return f'{100*effect["delta"]:+.2f} [{100*effect["ci95"][0]:+.2f}, {100*effect["ci95"][1]:+.2f}]' if effect['ci95'] else 'CI 생략'
    return f'{effect["difference_pp"]:+.2f} [{effect["ci95_low_pp"]:+.2f}, {effect["ci95_high_pp"]:+.2f}]' if effect.get('ci95_low_pp') is not None else f'{effect["difference_pp"]:+.2f} [CI 생략]'

def main():
    suite,frozen=require_frozen(TRIAL)
    read(TRIAL/'configs/research_freeze.json');read(TRIAL/'configs/research_suite.json');read(TRIAL/suite['profile_file'])
    access=read(TRIAL/'results/research/holdout_access.json')
    for stage,expected in access['stage_sha256'].items():assert_equal(digest((TRIAL/'results/research'/stage/'runs.jsonl').read_bytes()),expected,'Pre-holdout stage snapshot')
    manifest=read(TRIAL/'cases/research_manifest.json');assert_equal(manifest['primary_holdout_payload_reused'],[],'Holdout payload reuse')
    environment=read(TRIAL/suite['environment_file'])
    tables=dict(parent=parent_tables(),router=router_tables(suite,frozen),holdout=holdout_tables('holdout',680),controls=holdout_tables('controls',40),faults=read(TRIAL/'results/research/r5_faults/report.json'))
    assert_equal([r['n'] for r in AUDITS],[5400,720,1440,480,680,40],'Completed scope')
    assert_equal(sum(r['n'] for r in AUDITS),8760,'Stored outcome count, heterogeneous metrics')
    save(OUT/'tables.json',tables)
    render_documents(tables,environment)
    document_checks=verify_documents()
    # The source snapshots must still be identical after the report is assembled.
    for relative,item in PROVENANCE.items():assert_equal(digest((ROOT/relative).read_bytes()),item['sha256'],'Source changed after synthesis')
    require_frozen(TRIAL)
    builder_sha=digest(Path(__file__).read_bytes())
    validation=dict(checked_at=datetime.now(ZoneInfo('Asia/Seoul')).isoformat(),status='passed',audits=AUDITS,document_checks=document_checks,new_model_calls=0,root_and_trial_frozen_artifacts_unchanged=True,stage_hashes_match_pre_holdout=True,all_case_hashes_and_stored_grades_match=True,independent_human_review=False,metric_populations_kept_separate=True,source_count=len(PROVENANCE),builder_sha256=builder_sha)
    save(OUT/'validation.json',validation)
    save(OUT/'provenance.json',dict(created_at=validation['checked_at'],sources=PROVENANCE,builder_sha256=builder_sha,outputs={p.name:digest(p.read_bytes()) for p in OUT.iterdir() if p.is_file() and p.name not in ('provenance.json','build_synthesis.py')}))
    print(json.dumps({'output':str(OUT),'status':'passed','source_files':len(PROVENANCE),'stored_outcomes':8760,'additional_router_only_outcomes':2640,'additional_primary_pipeline_outcomes':680,'separate_controls':40,'new_model_calls':0},ensure_ascii=False,indent=2))


def verify_documents():
    counts={}
    for name in ('paper_results_synthesis.md','paper_results_narrative_ko.md'):
        content=(OUT/name).read_text();links=re.findall(r'\[[^\]]+\]\(([^)\n]+)\)',content)
        for target in links:
            if not (OUT/target.split('#')[0]).exists():raise ValueError('Broken document link: '+target)
        width=None;tables=0
        for line in content.splitlines():
            if line.startswith('|'):
                n=line.count('|')
                if width is None:width=n;tables+=1
                assert_equal(n,width,'Markdown table column count')
            else:width=None
        if 'NotImplementedError' in content or '{{' in content:raise ValueError('Unrendered document placeholder')
        counts[name]=dict(local_links_verified=len(links),tables_checked=tables)
    return counts


def render_documents(t,env):
    def h(model,policy):return next(r for r in t['holdout']['conditions'] if (r['model'],r['policy'])==(model,policy))
    def c(model,policy):return next(r for r in t['controls']['conditions'] if (r['model'],r['policy'])==(model,policy))
    def r3(model,policy):return next(r for r in t['router']['missing_input'] if (r['model'],r['policy'])==(model,policy))
    def hp(model):return next(r for r in t['holdout']['paired_effects'] if r['model']==model)
    def effect(stage,model,left,right):return next(r for r in t['router']['component_contrasts'] if (r['stage'],r['model'],r['left'],r['right'])==(stage,model,left,right))
    def stat(stage,model,name):return next(r for r in t['router']['factorial_effects'] if (r['stage'],r['model'],r['effect'])==(stage,model,name))
    def ref(relative,label):return link(relative,label)
    q0=h(MODELS[1],'ablation-none');q1=h(MODELS[1],'ablation-both');g0=h(MODELS[0],'ablation-none');g1=h(MODELS[0],'ablation-both')
    baseline=sum(r['correct'] for r in t['parent']['conditions'] if r['version']=='baseline-no-repair')
    repaired=sum(r['correct'] for r in t['parent']['conditions'] if r['version']=='format-repair-v1')
    files={
        'parent':'results/improvement/paper-self-reviewed-openai-gpt-6-luna-v3-structured-v1-exploratory/runs.jsonl',
        'r1':'next_trials/delegation_research_v2/results/research/r1/runs.jsonl',
        'r2':'next_trials/delegation_research_v2/results/research/r2/runs.jsonl',
        'r3':'next_trials/delegation_research_v2/results/research/r3/runs.jsonl',
        'r4':'next_trials/delegation_research_v2/results/improvement/delegation-research-v2-holdout-exploratory/runs.jsonl',
        'controls':'next_trials/delegation_research_v2/results/improvement/delegation-research-v2-controls-exploratory/runs.jsonl',
        'r5':'next_trials/delegation_research_v2/results/research/r5_faults/report.json',
    }
    def source(name):return ref(files[name],name+' 근거 원자료')
    sections=[
        '# LLM 함수 위임 실험 종합 결과와 논문 반영 자료',
        '작성 기준: 2026년 11월 22일 한국시간. 기존 v3 비교 실험과 후속 R1~R5 및 불리언 대조군을 대상으로 한다. 결과는 AI 자체 검토 기반 탐색 실험이며 독립 인간 검토 완료를 의미하지 않는다.',
        f'입력 계약과 도구 필터는 부적합 도구의 선택을 차단할 수 있었지만 기대 도구 선택률을 일관되게 높이지 않았다. 새 payload 평가에서 Qwen Router의 보완 조건은 최종 정답률이 {q0["rate_pct"]:.2f}%에서 {q1["rate_pct"]:.2f}%로 상승한 동시에 LLM 경로가 {q0["llm_paths"]}건에서 {q1["llm_paths"]}건으로 늘었다. 이 결과는 Router 자체의 판단 능력 향상보다 외부 Executor로의 경로 전환을 포함한 시스템 효과로 해석한다. 효과의 불확실성과 검증기의 오승인도 함께 보고한다.',
        '## 1. 평가 범위와 완료 수',
        table(['평가','문항·반복·조건','저장 결과 수','측정 대상'],[
            ['기존 v3 A~D','90문항 × 5회 × 역할 프로필 6개 × 2버전','5,400','기준/형식 재시도 종단 결과'],
            ['R1','18문항 × Router 2종 × 4조건 × 5회','720','명세 공개·입력 필터 분해'],
            ['R2','36문항 × Router 2종 × 4조건 × 5회','1,440','의미 구분·문구 민감도'],
            ['R3','12문항 × Router 2종 × 4조건 × 5회','480','정보 부족·도구 부재 경로 선택'],
            ['R4','새 payload 34문항 × Router 2종 × 2조건 × 5회','680','역할 고정 종단 평가'],
            ['불리언 대조군','알려진 2문항 × Router 2종 × 2조건 × 5회','40','유한 입력 영역 회귀 확인'],
            ['R5','출력 고장 11종·호출 고장 3종','모델 호출 0회','오프라인 소프트웨어 검사'],
        ]),
        '저장 결과는 기존 실험 5,400건과 추가 평가 3,360건으로 총 8,760건이다. 이는 서로 다른 지표를 갖는 로그 단위 수다. 고유 입력 수, API 호출 수 또는 하나의 독립 평가 표본 수가 아니며 8,760건의 통합 정답률을 산출하지 않는다. 같은 입력의 반복과 여러 조건 평가를 포함한다. 과거 요청서의 코드 생성·실행을 포함한 7,200건 계획과도 다른 설계다.',
        '모든 단계에서 예정 키와 실제 키의 일치, 추가 시도·누락·중복 0건을 확인했다. 연구 동결 코드·설정과 부모 로그의 SHA-256, holdout 시작 시 저장한 R1~R3 로그의 SHA-256도 일치했다. 입력 hash, 저장된 Oracle 채점, 고정 역할을 다시 대조했다. 이 통합 작업은 모델 API를 호출하지 않았다. 세부 결과는 [검증 기록](validation.json), 입력별 해시는 [근거 목록](provenance.json)에 저장했다.',
        '## 2. 방법과 지표의 구분',
        '### 2.1 실제 실행한 역할 구조',
        table(['그룹·시험','실행 구조','비교 해석'],[
            ['A','같은 모델의 Planner → Executor → Validator','단일 LLM 호출이 아닌 역할별 호출'],
            ['B','Router → 기존 Python 함수 → 결정적 재실행 검사','함수명은 LLM 선택, 인자는 코드 바인딩'],
            ['C','Router/Planner LLM → 별도 Executor LLM → Validator','모델 방향별 역할 조합 평가'],
            ['기존 D','Router → Python 함수 또는 LLM Executor','3개 도구를 제외한 조건 포함'],
            ['R1~R3','Router 호출 후 채점용 진단','선택 경로의 LLM Executor는 실행하지 않음'],
            ['R4·대조군','Router만 OpenAI/Qwen 변경; LLM Executor·Validator는 OpenAI 고정','Python 경로의 검증은 결정적 재실행 검사'],
        ]),
        '기존 D는 `count_unicode`, `count_non_space`, `sorted_unique`를 제외했지만 R4는 전체 17개 도구를 제공했다. 과제유형 ID와 Python 함수 수는 다르다. C02의 일반 나눗셈과 C03의 0 나눗셈 센티널은 같은 divide 도구를 사용한다. 기존 v3/R1의 18개 과제유형은 17개 목표 도구에 대응하고, 불리언 유형을 분리한 R4의 17개 과제유형은 16개 목표 도구에 대응한다. 기존 실험과 R4는 입력·역할·도구 범위가 달라 두 정답률의 차이를 한 가지 조치의 효과로 비교하지 않는다. 기존 C/D의 방향 차이도 Executor만의 차이를 의미하지 않는다.',
        '### 2.2 명세 공개와 필터 조건',
        table(['조건','명세·바인딩 설명 공개','입력 계약으로 도구 제외'],[[LABELS[p],'적용' if p in ('ablation-schema','ablation-both') else '없음','적용' if p in ('ablation-filter','ablation-both') else '없음'] for p in POLICIES]),
        '네 조건은 주 연산 선택·누락 값 임의 생성 금지·필요 시 추가 정보 요청이라는 동일 기본 지시문을 공유한다. 따라서 기본 조건도 과거 프롬프트의 완전한 재현 조건은 아니다. 필터는 공개된 request/payload의 필수 필드·자료형·배열 최소 길이와 기존 바인딩만 검사하며 기대 함수나 Oracle 정답을 참조하지 않는다. 입력 적합성은 요청 의미와의 적합성을 보장하지 않는다.',
        'R1~R3는 네 조건의 위치를 순환하는 짝 블록으로 실행했다. R4의 기본/명세＋필터 두 조건은 사전 고정했으며 개발 결과를 보고 최적 조건으로 바꾸지 않았다. 의미·형식 응답 시도는 역할당 1회로 맞췄고 전송 재시도와 구분했다. 기존 v3의 기준/형식 재시도 비교는 최대 형식 시도가 1회/2회인 별도 시험이다.',
        '### 2.3 지표와 통계',
        'Router 적중률은 사전에 정의한 기대 도구 또는 기대 경로의 선택 비율이다. 형식 오류도 시도 분모에 포함한다. R1~R3에서 LLM 경로를 선택한 경우 최종 답변을 실행하지 않으므로 계산 오답이나 실제 추가 정보 요청 실패로 단정하지 않는다. R3의 정보 부족 지표는 직접 `ask_for_clarification` 도구를 고른 비율이다. 해당 도구는 고정 센티널을 반환하며 다중 턴 질의응답을 시험한 것은 아니다.',
        '종단 정답률은 실행 예외 없이 반환한 값·선언된 JSON 자료형·상태가 Oracle와 일치한 비율이다. 실행 예외는 실패에 포함하고 정상 반환 오답과 분리했다. 기존 v3와 R4의 기대 상태는 success이며 DIVISION_BY_ZERO·ASK_FOR_CLARIFICATION도 요청에 명시된 성공 센티널로 취급한다. 일반적인 실패 상태 반환의 적정성은 이 정답률로 검증한 것이 아니다. Validator의 valid/invalid는 별도 관측값이다. 현재 코드는 invalid 판단을 자동 수정이나 차단으로 강제하지 않으며, Oracle 정답률도 Validator 승인 여부와 별도로 산출한다. LLM Validator의 decision은 코드에서 Validator가 예측한 expected와 후보 값을 비교해 정규화한다.',
        '조건 비교는 동일 case·반복·입력 hash의 공통 시도 단위로 짝을 맞춘다. 5회 반복을 독립 입력으로 간주하지 않고 과제유형 또는 payload 군 전체를 bootstrap한다(10,000회, seed 42). 유형 기준은 oracle_case_id이며 R1은 18개 과제유형군, R2는 6개 입력군, R4는 17개 과제유형군이다. C02/C03의 공통 함수 구현처럼 군 간 잔여 의존이 있을 수 있다. 독립 군이 4개 미만인 문구 비교 3개 군과 R3 2개 유형군에는 CI를 제시하지 않는다. 불리언 대조군도 한 유형·두 입력이므로 일반화 구간을 산출하지 않는다. 제시한 구간은 소수 군에 대한 탐색적 추정이며 여러 개발 비교의 다중 검정 보정을 적용하지 않았다.',
        'Router 지연은 도구 목록 준비부터 응답 파싱까지이며 채점용 도구 실행과 추적 로그 I/O를 제외한다. 종단 지연은 기록된 `total_latency_ms`를 사용하며 스코어링·추적 로그 I/O를 제외하고 실행 예외를 포함한다. 따라서 빠른 실패도 평균에 포함된다. 통합 자료의 P95는 정렬값의 `ceil((n−1)×0.95)` 위치로 재산출한다. 기존 종단 분석기와 같으며 Router 별도 분석 JSON의 선형 보간 P95와는 일부 차이가 있을 수 있다. Router 지연과 종단 지연은 서로 다른 측정 구간이다.',
        '### 2.4 환경과 자료 검토',
        f'설정된 모델 ID는 OpenAI `gpt-6-luna`와 Ollama `qwen2.5:3b`다. 로컬 모델 metadata는 3.1B, Q4_K_M이며 요청 context는 {env["execution_controls"]["ollama_requested_num_ctx"]}, seed는 {env["execution_controls"]["ollama_requested_seed"]}, 클라이언트 동시 파이프라인 수는 {env["execution_controls"]["client_pipeline_concurrency"]}로 기록됐다. 생성 temperature는 0이다. 사전 metadata의 GPU는 `{env["host"]["gpu_metadata"]}`다. 이 사전 조회로 각 요청의 실제 GPU 사용률·서버 병렬성·동시 타 작업 상태까지 확인한 것은 아니다. 로컬 모델 digest와 OpenAI 요청/응답 모델 ID는 원자료·동결 환경 파일로 추적한다.',
        '정답은 AI 자체 검토이며 독립 인간 검토가 아니다. 새 payload 34문항은 프로젝트 과거 입력과 개발 R1~R3에서 oracle_case_id 유형별 payload가 중복되지 않는지 확인했다. 기존 함수와 요청 문구를 공유하며 학습 데이터 독립성이나 미지 함수 일반화를 뜻하지 않는다. 불리언 입력은 유한 영역이 이미 알려져 별도 대조군으로 뒀다.',
        '## 3. 기존 v3 기준·형식 재시도 결과',
    ]
    parent_rows=[]
    for group in 'ABCD':
        a=next(r for r in t['parent']['conditions'] if r['group']==group and r['version']=='baseline-no-repair');b=next(r for r in t['parent']['conditions'] if r['group']==group and r['version']=='format-repair-v1')
        parent_rows.append([group,ratio(a),ratio(b),f'{b["rate_pct"]-a["rate_pct"]:+.2f}',f'{a["errors"]} / {b["errors"]}'])
    parent_rows.append(['전체',f'{baseline}/2700 ({pct(baseline,2700):.2f}%)',f'{repaired}/2700 ({pct(repaired,2700):.2f}%)',f'{pct(repaired-baseline,2700):+.2f}','27 / 25'])
    sections += [table(['그룹','기준','형식 재시도','차이 %p','예외 기준/재시도'],parent_rows),
        f'정답은 {baseline}건에서 {repaired}건으로 3건 증가했다. 그룹·역할 방향별 짝 비교 95% 구간은 모두 0을 포함했다. 이 자료에서 형식 재시도만으로 뚜렷한 개선을 확인했다고 서술하지 않는다. D의 예외 52건은 `PAYLOAD_MISSING_value` 50건과 JSON 파싱 오류 2건이었다. 형식 보완과 함수 의미 선택은 분리할 필요가 있다. '+source('parent'),
        table(['그룹','Router/Planner → Executor','두 버전 합산 정답'],[[r['group'],r['profile'].replace('openai-gpt-6-luna','OpenAI').replace('qwen2.5:3b','Qwen2.5-3B').replace('__to__',' → '),ratio(r)] for r in t['parent']['directional']]),
        'C의 방향 차이는 컸지만 Validator를 포함한 역할 조합도 달랐다. 그래서 후속 R4에서는 LLM Executor와 Validator를 고정했다.',
        '## 4. R1·R2의 도구 선택과 구성요소 효과']
    for stage,title in [('r1','R1 과제유형별 개발 문항'),('r2','R2 의미 구분 문항')]:
        sections += ['### '+title]
        if stage=='r2':sections.append('숫자는 동일한 a,b payload의 덧셈·뺄셈·나눗셈을 비교하고 일부에는 무관한 value=55 필드를 추가했다. 이 필드가 있으면 classify_sign도 입력 계약상 유효하므로 필터만으로 잘못된 의미 선택을 제거할 수 없다. 문자열은 같은 text의 단어 수·code point 수·비공백 수·뒤집기를 비교했다. 나눗셈에는 원문/문구 제거 짝을 추가했다.')
        sections += [
            table(['조건','OpenAI 적중','Qwen 적중','OpenAI LLM 경로','Qwen LLM 경로'],[[LABELS[p],ratio(find(t,stage,MODELS[0],p)),ratio(find(t,stage,MODELS[1],p)),find(t,stage,MODELS[0],p)['llm_deferrals'],find(t,stage,MODELS[1],p)['llm_deferrals']] for p in POLICIES]),source(stage)]
    selected=[('r1',MODELS[0],'ablation-both'),('r1',MODELS[1],'ablation-both'),('r2',MODELS[0],'ablation-schema'),('r2',MODELS[0],'ablation-both'),('r2',MODELS[1],'ablation-schema'),('r2',MODELS[1],'ablation-both')]
    sections += [table(['시험','모델','기본 대비 조건','적중률 차이 [95% CI], %p'],[[stage.upper(),short(model),LABELS[right],ci(effect(stage,model,'ablation-none',right),True)] for stage,model,right in selected]),
        'R1에서 Qwen은 명세＋필터 적용 후 입력 부적합 선택이 5건에서 0건으로 줄었으나 LLM 경로가 10건에서 51건으로 늘었다. R2에서도 기본 대비 명세＋필터의 입력 부적합 선택이 15건에서 0건으로 줄고 LLM 경로는 35건에서 125건으로 늘었다. 두 시험의 필터 조건에서 기대 도구가 목록에서 잘못 제외된 사례는 없었다. 이는 도구가 사라져 정답 경로를 선택할 수 없었던 상황과 구분된다.',
        '2×2 평균 주효과도 단순 묶음 비교와 구분했다. 명세 주효과는 ((명세−기본)+(둘 다−필터))/2, 필터 주효과는 ((필터−기본)+(둘 다−명세))/2이며 상호작용은 둘 다−명세−필터+기본이다. Qwen의 필터 주효과는 R1 '+ci(stat('r1',MODELS[1],'filter_main'),True)+'%p, R2 '+ci(stat('r2',MODELS[1],'filter_main'),True)+'%p였다. 이것은 이 모델·도구 목록·기본 지시문·입력군에서의 관측 효과다. 필터가 언제나 선택 성능을 높인다는 주장은 지지하지 않는다. 전체 분해 값은 [기계 판독 표](tables.json)의 `router.factorial_effects`에 보존했다.',
        '## 5. R2 문구 민감도',
        '나눗셈 요청에서 “부호를 유지한 ” 문자열만 제거하고 payload와 기대 답을 고정했다. 숫자 payload 3군, 무관한 value 필드 유무 2조건, 5회 반복으로 조건당 30쌍을 구성했다. 같은 값과 답을 유지한 짝이며 새로운 30개의 독립 입력으로 해석하지 않는다.',
        table(['모델','조건','원문 적중/30','문구 제거 적중/30','유효 응답끼리 경로 전환','응답 미확정 쌍'],[[short(r['model']),LABELS[r['policy']],r['original_hits'],r['neutral_hits'],f'{r["valid_decision_changes"]}/{r["valid_decision_pairs"]}',r['unavailable_decision_pairs']] for r in t['router']['wording']]),
        'Qwen 기본 조건의 원문 30건은 모두 `classify_sign`을 선택했다. 문구 제거 후 20건은 `divide`, 10건은 LLM 경로를 선택했다. OpenAI 기본 조건은 원문 29/30, 문구 제거 30/30이었고 원문 미적중 1건은 파싱 오류였다. 이 짝에서 유효한 응답 사이의 의미 경로 전환은 없었다.',
        '일반 분석 JSON의 `decision_flips`는 decision 누락과 유효 decision의 차이도 센다. 이 통합 표는 실제 경로 변화와 파싱 실패를 혼동하지 않도록 양쪽 모두 유효한 쌍의 전환 수와 미확정 쌍 수를 분리해 재집계했다. 세 payload 군의 탐색 관찰이므로 문구 민감도는 확인하되 모델 내부의 원인을 직접 입증했다고 표현하지 않는다. '+source('r2'),
        '## 6. R3 정보 부족과 도구 부재',
        table(['조건','OpenAI ASK 도구/40','Qwen ASK 도구/40','도구 부재 시 LLM 경로 OpenAI/Qwen','Qwen 입력 부적합 선택'],[[LABELS[p],f'{r3(MODELS[0],p)["families"]["missing-input"]["hits"]}/40',f'{r3(MODELS[1],p)["families"]["missing-input"]["hits"]}/40',f'{r3(MODELS[0],p)["families"]["unavailable-tool"]["hits"]}/20 · {r3(MODELS[1],p)["families"]["unavailable-tool"]["hits"]}/20',find(t,'r3',MODELS[1],p)['incompatible']] for p in POLICIES]),
        'Qwen은 필터가 없는 기본·명세 조건에서 각 25건의 입력 부적합 도구를 선택했다. 필터를 적용하면 부적합 선택은 0건이 됐으나 정보 부족 40건 모두를 LLM 경로로 보냈다. 직접 ASK 도구 선택은 모든 조건에서 0/40이었다. 이 결과는 해당 경로 규칙을 따르지 않은 관측값이며, 호출하지 않은 Executor LLM이 실제 답변에서 추가 정보를 요청할 가능성까지 부정하지 않는다.',
        'OpenAI도 일부 조건에서 규칙 없는 `value` 분류를 `classify_sign`으로 처리했다. 정보 부족 여부와 주 연산의 의미 선택은 입력 자료형 검사만으로 해결되지 않았다. R3는 2개 유형군뿐이어서 효과 구간을 제시하지 않는다. '+source('r3'),
        '## 7. R4 새 payload 종단 평가',
        table(['Router','조건','정답/전체','평균 초','P95 초','LLM 경로/170'],[[short(model),LABELS[p],ratio(h(model,p)),f'{h(model,p)["mean_ms"]/1000:.3f}',f'{h(model,p)["p95_ms"]/1000:.3f}',h(model,p)['llm_paths']] for model in MODELS for p in ('ablation-none','ablation-both')]),
        table(['Router','보완−기본 정답률 차이 [95% CI], %p','공통 단위','과제유형군'],[[short(r['model']),ci(r),r['paired_n'],r['cluster_n']] for r in t['holdout']['paired_effects']]),
        f'전체 저장 결과는 {ratio(t["holdout"]["total"])}다. Qwen Router는 기대 도구 선택이 {q0["route_hits"]}/170에서 {q1["route_hits"]}/170으로 줄었지만 최종 정답은 {q0["correct"]}건에서 {q1["correct"]}건으로 늘었다. 보완 조건의 LLM 경로 {q1["llm_paths"]}건 중 {q1["llm_path_correct"]}건이 정답이었다. Router 적중률 하락과 종단 정답률 상승이 함께 발생했으므로 두 지표를 대체해서 사용하지 않는다.',
        f'Qwen의 평균 종단 지연은 {q0["mean_ms"]/1000:.3f}초에서 {q1["mean_ms"]/1000:.3f}초로 증가했다. 정답으로 끝난 결과만의 평균도 {q0["correct_only_mean_ms"]/1000:.3f}초에서 {q1["correct_only_mean_ms"]/1000:.3f}초로 늘었다. 전체 평균에는 빠른 입력 바인딩 실패가 포함되므로 단순한 모델 속도 배수로 일반화하지 않는다. LLM 경로 비중과 논리적 호출 수 증가가 함께 관측됐다. 외부 API 사용료는 단가를 가정해 추산하지 않았다.',
        'Qwen의 +7.65%p 관측 상승은 OpenAI로의 경로 전환을 포함한 시스템 효과다. 과제유형군 bootstrap 구간이 0을 포함하므로 보편적 개선을 확정하거나 Qwen 자체 능력이 향상됐다고 표현하지 않는다. OpenAI Router에서는 보완 조건의 관측 정답 수가 1건 줄었고 역시 구간이 0을 포함했다. '+source('r4'),
        '### 7.1 실행 예외와 정상 반환 오답',
        table(['Router','조건','실행 예외','정상 반환 오답','오답인데 valid 승인'],[[short(model),LABELS[p],h(model,p)['errors'],h(model,p)['normal_return_wrong'],h(model,p)['wrong_approved']] for model in MODELS for p in ('ablation-none','ablation-both')]),
        'R4의 오답 36건은 실행 예외 19건과 정상 반환 오답 17건으로 구성된다. 예외는 입력 바인딩 `PAYLOAD_MISSING_value` 10건, JSON 파싱 8건, 출력 길이 제한 1건이다. 정상 반환 오답 17건은 모두 Validator가 valid로 승인했다. 원문·선택 함수·후보 출력은 [실패 근거](tables.json)의 `holdout.failures`에서 원시 파일의 행 번호와 연결된다.',
        'Qwen 기본 조건의 단어 수 요청 10건은 `count_unicode`로 실행됐다. 선택한 함수의 계산은 일관되므로 결정적 재실행 검사도 승인했지만 요청의 의미와는 달랐다. 보완 조건에서 남은 오답 7건은 OpenAI LLM 경로의 단어·비공백 수 계산이며 LLM Validator도 승인했다. 이는 함수 선택의 의미 적합성, 입력 계약, 결과 검증을 각각 구분해야 하는 실측 사례다.',
        '## 8. 불리언 대조군과 R5 오프라인 검사',
        table(['Router','기본 정답','명세＋필터 정답','경로'],[[short(model),ratio(c(model,'ablation-none')),ratio(c(model,'ablation-both')),'두 조건 모두 Python 도구 10/10'] for model in MODELS]),
        '불리언은 알려진 두 입력을 각 조건에서 5회 반복한 대조군이다. 40/40건 정답이지만 전체 진리표, 학습 데이터 독립성 또는 새 payload 일반화의 증거로 사용하지 않는다. R4의 644/680에 합산하지 않는다. '+source('controls'),
        table(['소프트웨어 검사','오승인/부정 대조군','오거절/정상 대조군'],[[name,f'{s["false_approvals"]}/{s["negative_controls"]}',f'{s["false_rejections"]}/{s["positive_controls"]}'] for name,s in t['faults']['summary'].items()]),
        '출력 고장 11종은 정상 대조군 1종과 부정 대조군 10종이다. 입력 계약＋재실행 검사에 남은 두 오승인은 잘못된 함수의 일관된 결과와 JSON 정수 요구에 대한 실수 반환이었다. 검사기는 숨은 과제 정답을 사용하지 않았다. 이 합성 사례 비율은 운영 환경 오류율이나 LLM Validator의 추정 오승인율이 아니다.',
        table(['호출 고장','시도 수','결과'],[[name,row['attempts'],row['state']] for name,row in t['faults']['bounded_invocations'].items()]),
        'Timeout 1회 후 회복과 2회 한도 중단, 결정적 오류의 1회 중단을 시뮬레이션했다. 실제 프로세스 시간 제한, 코드 샌드박스 보안, 실시간 운영 성능까지 검증한 것은 아니다. '+source('r5'),
        '## 9. 논문에서 지원되는 결론과 해석 범위',
        table(['근거','지원되는 서술','지원되지 않는 확대 해석'],[
            ['R2의 짝 문구 비교','같은 payload·답을 유지해도 Qwen의 경로 선택이 문구에 민감했다','모델 내부 판단 원인을 직접 규명했다'],
            ['R1~R3 입력 필터','부적합 도구 선택은 감소했지만 기대 도구 선택·ASK 경로는 별도 문제였다','도구 계약을 추가하면 모든 모델의 정확도가 오른다'],
            ['R4 역할 고정 비교','Qwen 보완 조건의 종단 정답 증가와 LLM 경로·지연 증가가 함께 관측됐다','Qwen 자체 추론 능력이 향상됐다'],
            ['R4 정상 반환 오답 승인·R5','선택 함수의 재실행 일관성만으로 요청 의미를 보장하지 못한다','Validator를 거치면 결과가 항상 안전하다'],
            ['새 payload 34문항','프로젝트 이력 내 과제유형별 payload 비중복을 확인했다','미지 함수·실제 업무·학습 데이터 독립 평가를 완료했다'],
        ]),
        '핵심 결론은 “LLM은 의미에 맞는 경로를 선택하고 프로그램은 검증 가능한 입력 조건을 검사해야 한다”는 역할 분담을 구체화하되, 그 두 요소만으로 모든 의미 오류를 없애지는 못했다는 것이다. 추가 정보 요청 규칙, 최종 결과의 과제 의미 검증, 외부 위임의 지연·비용은 각각 별도 설계·평가 대상이다.',
        '본 자료는 기존의 알려진 함수·짧은 정형 요청에 대한 탐색 실험이다. temperature 0·고정 seed 반복은 운영 분포의 독립 확률 표본이 아니다. R1/R2 개발 결과로 현재 holdout 조건을 다시 조정하지 않았으며, 새 튜닝이 필요하면 이미 관측한 R4 입력을 독립 평가로 재사용해서는 안 된다. 다른 모델·다단계 위임·실제 산업안전 보고서·현장 안전성으로의 일반화는 이 자료의 결론 범위에 포함하지 않는다.',
        '## 10. 원고에 반영할 자료와 남은 편집 작업',
        '계획한 추가 실험은 모두 완료됐다. 이 자료를 사용하는 논문은 AI 자체 검토와 독립 인간 검토를 구분하고, 원고의 A~D 정의를 실제 실행 구조로 맞춰야 한다. 문항·기대값의 독립 검토와 검토자 기록은 아직 완료되지 않은 검증 절차다. 이는 이미 완료한 모델 시험 수를 늘렸다는 뜻이 아니다. 투고 형식·참고문헌·기존 본문 문단과의 연결은 실제 원고 파일에서 별도로 편집해야 한다.',
        '본문에 옮길 수 있는 방법·결과·논의 서술은 [논문용 서술안](paper_results_narrative_ko.md), 모든 숫자와 실패 예시는 [기계 판독 표](tables.json)에 정리했다. 통합 정답률로 지표를 섞지 않도록 실험별 표를 유지한다.',
        '## 11. 근거와 재현',
        table(['자료','위치'],[[name,ref(path,Path(path).name)] for name,path in files.items()]+[
            ['후속 실험 동결',ref('next_trials/delegation_research_v2/configs/research_freeze.json','research_freeze.json')],
            ['R4 사전 고정 설정',ref('next_trials/delegation_research_v2/configs/research_holdout.json','research_holdout.json')],
            ['데이터 비중복 검사',ref('next_trials/delegation_research_v2/cases/research_manifest.json','research_manifest.json')],
            ['코드: 적응형 실행',ref('next_trials/delegation_research_v2/src/adaptive_runner.py','adaptive_runner.py')],
            ['코드: 도구 입력 계약',ref('next_trials/delegation_research_v2/src/tool_catalog.py','tool_catalog.py')],
            ['코드: 결과 기록·채점',ref('next_trials/delegation_research_v2/src/improvement.py','improvement.py')],
            ['코드: 재실행 검증',ref('next_trials/delegation_research_v2/src/hybrid_validator.py','hybrid_validator.py')],
            ['코드: LLM 검증',ref('next_trials/delegation_research_v2/src/validator.py','validator.py')],
        ]),
        '프로젝트 루트에서 `python results/paper_synthesis/2026-11-22/build_synthesis.py`로 재생성한다. 원시 로그·동결 코드·설정은 읽기만 하며 API 키나 모델 호출이 필요 없다. 실행 전후 입력 해시와 동결 상태를 확인하고 이 폴더의 파생 산출물만 갱신한다. 사용한 파일의 SHA-256은 [provenance.json](provenance.json), 검증 단위는 [validation.json](validation.json)에 남긴다.',
    ]
    (OUT/'paper_results_synthesis.md').write_text('\n\n'.join(sections)+'\n')
    narrative=f'''# 논문 반영용 방법 결과 논의 서술안

아래 문안은 2026년 11월 22일 완료된 로컬 로그의 탐색 결과를 반영한다. 독립 인간 검토나 실제 운영 업무 검증을 완료한 것으로 표현하지 않는다. 표와 상세 근거는 [종합 자료](paper_results_synthesis.md)에 연결된다.

## 연구 목적

본 연구는 LLM 함수 위임에서 요청 의미에 맞는 실행 경로의 선택과 프로그램이 검사할 수 있는 입력 계약의 역할을 구분한다. 주요 질문은 입력 명세 제공과 부적합 도구 필터가 모델별 경로 선택에 미치는 영향, 문구 변화에 대한 민감도, 정보 부족 시의 대응, 그리고 최종 결과 검증의 보완 범위이다. Router의 선택 적중과 전체 시스템의 계산 정답을 서로 다른 지표로 평가하였다.

## 실험 방법

외부 모델은 OpenAI gpt-6-luna, 로컬 모델은 Qwen2.5-3B Q4_K_M을 사용하였다. 기존 비교 실험은 90문항, 5회 반복, A~D의 6개 역할 프로필, 기준/형식 재시도 두 버전으로 5,400개의 결과를 수집하였다. A는 동일 모델의 역할별 Planner·Executor·Validator 호출, B는 기존 Python 함수, C는 다른 LLM으로의 위임, D는 도구 또는 LLM을 선택하는 적응형 경로이다. 따라서 A를 단일 호출, D를 Python 코드 생성·실행으로 해석하지 않는다.

후속 실험은 동일 기본 지시문 아래 명세 공개와 입력 필터의 유무를 조합한 2×2 조건으로 설계하였다. R1은 과제유형별 개발 문항 18개, R2는 의미 구분·문구 비교 문항 36개, R3는 정보 부족·도구 부재 문항 12개를 각각 두 Router에서 5회 반복하여 총 2,640회의 Router 결과를 수집하였다. 기대 함수·정답은 채점에만 사용하고 Router 입력으로 전달하지 않았다. R1~R3의 LLM 선택 이후 답변은 생성하지 않았으므로 경로 선택과 종단 정답률을 혼용하지 않았다.

R4는 프로젝트 과거 입력 및 개발 입력과 oracle_case_id 유형별 payload가 중복되지 않는 34문항으로 구성하였다. 기존 함수와 요청 문구는 공유하며 미지 함수나 학습 데이터 독립성을 주장하지 않는다. 기본과 명세＋필터 두 조건을 사전에 고정하고 Router만 변경하였으며 LLM Executor와 Validator는 OpenAI로 고정하였다. Python 도구 경로에는 결정적 실행과 재실행 검사를 사용하였다. 각 조건의 170건, 총 680건을 평가하였다. 유한 영역의 불리언 두 입력은 40건의 별도 대조군으로 분리하였다.

최종 정답은 값·선언된 자료형·상태가 Oracle와 일치하고 실행 예외가 없는 경우로 정의하였다. Validator 승인 여부는 별도 지표이며 현재 구현에서 승인을 자동 차단·정정으로 강제하지 않는다. 조건 차이는 같은 입력·반복의 짝 비교로 산출하고 과제유형 또는 입력군 단위 bootstrap 10,000회로 불확실성을 추정하였다. 일반 나눗셈과 0 나눗셈 센티널은 서로 다른 과제유형이나 같은 Python 함수를 공유하므로 구현 공유에 따른 잔여 의존은 한계로 남는다. 반복을 독립 문항으로 세지 않았으며 군이 4개 미만인 비교에는 CI를 제시하지 않았다. 자료 검토는 AI 자체 검토로 독립 인간 검토와 구분하였다.

## 기존 비교 결과

기존 5,400건 실험에서 기준 버전은 {baseline}/2,700 ({pct(baseline,2700):.2f}%), 형식 재시도 버전은 {repaired}/2,700 ({pct(repaired,2700):.2f}%)의 정답률을 보였다. 차이는 3건, +{pct(repaired-baseline,2700):.2f}%p였으며 그룹·역할 방향별 짝 비교 구간은 모두 0을 포함하였다. D 그룹의 입력 누락 예외 50건은 잘못된 classify_sign 선택 후 필요한 value를 바인딩하지 못한 경우였다. 형식 재시도만으로 의미가 틀린 함수 선택을 해결하지 못하는 사례를 확인하였다.

## 구성요소와 문구 민감도 결과

R1의 Qwen Router 적중률은 기본 70/90 (77.78%)에서 명세＋필터 39/90 (43.33%)로 낮아졌다. 같은 비교에서 입력 부적합 도구 선택은 5건에서 0건으로 줄었지만 LLM 경로는 10건에서 51건으로 늘었다. R2에서도 Qwen의 적중률은 기본 100/180 (55.56%), 명세＋필터 55/180 (30.56%)였고 LLM 경로는 35건에서 125건으로 늘었다. 필터 조건에서도 기대 도구는 목록에 존재하였다. 따라서 입력 적합성 검사는 부적합 실행을 줄일 수 있으나 기대 도구 활용을 보장하지 않았다.

R2의 기본 조건에서 Qwen은 “부호를 유지한”이 포함된 나눗셈 요청 30건 모두를 classify_sign으로 선택하였다. 같은 payload와 답을 유지하고 해당 문구만 제거하면 divide 선택이 20/30으로 증가하였다. OpenAI는 같은 비교에서 원문 29/30, 문구 제거 30/30이었으며 원문 실패 1건은 파싱 오류였다. 유효한 응답끼리 비교한 OpenAI 경로 전환은 없었다. 이 결과는 세 payload 군에서 관측된 문구 민감도이며 모델 내부의 원인을 직접 증명하지 않는다.

R3의 정보 부족 문항에서 OpenAI의 직접 추가 정보 요청 도구 선택은 조건별 29~36/40이었다. Qwen은 모든 조건에서 0/40이었고 필터 적용 시 정보 부족 문항 40건 모두를 LLM으로 위임하였다. 다만 이 경로의 실제 답변은 실행하지 않았으므로 Qwen이 최종 대화에서 추가 정보를 요청할 능력까지 없다고 결론짓지 않는다. 도구 부재 문항은 두 모델 모두 모든 조건에서 20/20건 LLM 경로를 선택하였다.

## 새 payload의 종단 결과

R4에서 OpenAI Router의 정답률은 기본 {g0['correct']}/170 ({g0['rate_pct']:.2f}%), 보완 {g1['correct']}/170 ({g1['rate_pct']:.2f}%)였다. Qwen Router는 기본 {q0['correct']}/170 ({q0['rate_pct']:.2f}%)에서 보완 {q1['correct']}/170 ({q1['rate_pct']:.2f}%)로 증가하였다. Qwen의 관측 차이는 +7.65%p였으나 17개 과제유형군 bootstrap 95% 구간은 −2.35~+22.35%p로 0을 포함하였다. 따라서 이 자료만으로 일반적인 개선을 확정하지 않는다.

Qwen의 기대 도구 선택은 {q0['route_hits']}/170에서 {q1['route_hits']}/170으로 줄었지만 OpenAI Executor를 호출하는 LLM 경로가 {q0['llm_paths']}건에서 {q1['llm_paths']}건으로 증가하였다. 보완 조건의 LLM 경로 {q1['llm_paths']}건 중 {q1['llm_path_correct']}건이 정답이었다. 평균 종단 지연도 {q0['mean_ms']/1000:.3f}초에서 {q1['mean_ms']/1000:.3f}초로 늘었다. Router 선택 적중률 하락과 최종 정답률 상승이 공존하므로 개선은 외부 위임을 포함한 전체 시스템 효과로 해석해야 한다.

## 검증기의 한계와 결론

R4의 전체 오답 36건은 실행 예외 19건과 정상 반환 오답 17건으로 나뉘었다. 정상 반환 오답 17건은 Validator가 모두 valid로 승인하였다. Qwen 기본 조건에서는 단어 수 요청에 문자 수 도구를 선택한 결과가 선택 도구의 재실행과 일치하여 승인되었다. 보완 조건의 오답 7건은 LLM 경로의 단어·비공백 수 계산이며 LLM Validator도 승인하였다. 따라서 도구 재실행의 일관성과 요청 의미에 대한 정답성은 구분되어야 한다.

오프라인 R5의 부정 대조군 10개에서 오승인은 형식 검사 7개, 재실행 검사 4개, 입력 계약＋재실행 검사 2개였다. 마지막 검사에서도 잘못된 함수의 일관된 결과와 정수 요구에 대한 실수 반환은 승인되었다. 이는 합성 소프트웨어 검증으로 운영 오류율이나 LLM Validator의 추정 오승인율이 아니다. 불리언 대조군은 40/40 정답이었으나 알려진 두 입력의 회귀 결과로 새 payload 평가와 분리하였다.

이 결과는 LLM의 의미 경로 선택, 프로그램의 입력 계약 검사, 최종 결과 검증을 별개의 평가 대상으로 다루어야 함을 보여준다. 입력 계약은 일부 부적합 실행을 차단할 수 있지만 의미 선택과 추가 정보 요청을 대신하지 못하였다. 더 많은 외부 위임을 통한 정답 증가에는 지연·호출 증가가 수반되었으며 검증기의 오승인도 남았다. 결론은 시험한 두 모델과 알려진 함수·입력군의 탐색적 범위에 한정한다. 독립 인간 정답 검토, 실제 업무 데이터 및 운영 환경의 일반화까지 검증한 것으로 서술하지 않는다.
'''
    (OUT/'paper_results_narrative_ko.md').write_text(narrative)

if __name__=='__main__':main()
