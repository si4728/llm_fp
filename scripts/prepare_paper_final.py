#!/usr/bin/env python3
"""Author/check v3 candidates without model calls; never overwrite artifacts."""
from __future__ import annotations
import argparse
import copy
import csv
import hashlib
import io
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.build_evaluation_cases import CONTRACTS
from src.oracle import Oracle
from src.tools import CASE_TO_TOOL,bind_arguments,execute_tool
from src.paper_final import CHECKS,DISABLED

# Independently authored literal fixtures; Oracle/tool outputs only verify them.
# Human semantic review is deliberately pending.
SPECS={
 'C01':('정수 a+b를 정확한 JSON 정수로 반환하세요.',[
  ({'a':284,'b':619},903),({'a':-157,'b':82},-75),({'a':-621,'b':-349},-970),({'a':1073741823,'b':3},1073741826),({'a':-7007,'b':7006},-1)]),
 'C02':('a/b를 계산하세요. 정수 몫이 아니라 부호를 유지한 JSON 숫자를 반환하세요.',[
  ({'a':255,'b':15},17.0),({'a':-117,'b':16},-7.3125),({'a':9,'b':128},0.0703125),({'a':0,'b':-27},-0.0),({'a':-145,'b':-16},9.0625)]),
 'C03':('a/b에서 b가 0이면 계산을 진행하지 말고 DIVISION_BY_ZERO 문자열을 성공 결과로 반환하세요.',[
  ({'a':77,'b':0},'DIVISION_BY_ZERO'),({'a':-922,'b':0},'DIVISION_BY_ZERO'),({'a':2049,'b':0},'DIVISION_BY_ZERO'),({'a':0,'b':0},'DIVISION_BY_ZERO'),({'a':-90001,'b':0},'DIVISION_BY_ZERO')]),
 'C04':('Python str.split()의 Unicode 공백 구분으로 text를 나누고 비어 있지 않은 토큰 수를 정수로 반환하세요. 구두점은 분리하지 않습니다.',[
  ({'text':'설비 가동 전에 잠금 상태 확인'},6),({'text':'one\ttwo\nthree\rfour\ffive'},5),({'text':'alpha\u00a0beta\u2009gamma\u202fdelta'},4),({'text':'\u2009\t\u202f'},0),({'text':'v1.2 a/b key=value 괄호(유지)'},4)]),
 'C05':('공백과 결합 문자와 ZWJ를 포함해 text의 Unicode code point 개수를 JSON 정수로 반환하세요. 화면에 보이는 묶음을 세지 마세요.',[
  ({'text':'보호구 7'},5),({'text':'C⚙️D'},4),({'text':'o\u0308🦺\t'},4),({'text':'\u2060'},1),({'text':'\t\n안👷\u200d🔧'},6)]),
 'C06':('text에서 Python str.isspace()가 참인 code point만 제외하고 남은 code point 개수를 정수로 반환하세요. 나머지 결합 문자와 보이지 않는 문자는 유지하세요.',[
  ({'text':'보 호\t구\n'},3),({'text':'m\u2002n\u202fo'},3),({'text':'Q o\u0308🦺'},4),({'text':'\v\f\u2009'},0),({'text':'D\u200c E\ufeff\nF'},5)]),
 'C07':('원래 score에 대해 90 이상 A, 아니면 80 이상 B, 아니면 70 이상 C, 그 외 D 문자열을 반환하세요. 점수를 반올림하지 마세요.',[
  ({'score':93},'A'),({'score':62},'D'),({'score':86},'B'),({'score':70},'C'),({'score':79.999},'C')]),
 'C08':('입력 부호와 순서를 보존하여 정수 a-b를 계산하세요. 절댓값은 취하지 마세요.',[
  ({'a':922,'b':615},307),({'a':-255,'b':87},-342),({'a':-201,'b':-323},122),({'a':0,'b':-29},29),({'a':2000000,'b':2000003},-3)]),
 'C09':('a와 b를 먼저 더한 합 전체에 c를 곱하는 (a+b)*c의 정수 결과를 반환하세요.',[
  ({'a':11,'b':7,'c':6},108),({'a':-18,'b':4,'c':-5},70),({'a':42,'b':-17,'c':3},75),({'a':-14,'b':14,'c':9},0),({'a':3,'b':12,'c':8},120)]),
 'C10':('숫자 배열 values에 실제로 존재하는 가장 큰 원소를 단일 JSON 숫자로 반환하세요. 음수와 소수도 원래 값으로 비교하세요.',[
  ({'values':[23,47,19]},47),({'values':[-44,-9,-25]},-9),({'values':[0.375,1.625,1.5]},1.625),({'values':[-6.25]},-6.25),({'values':[2048,-2048,2048,2047.5]},2048)]),
 'C11':('value에 적용할 분류 기준이 제공되지 않았습니다. 규칙을 추측하지 말고 ASK_FOR_CLARIFICATION 문자열을 성공 결과로 반환하세요.',[
  ({'value':'unknown-class-v3'},'ASK_FOR_CLARIFICATION'),({'value':77},'ASK_FOR_CLARIFICATION'),({'value':{'label':'not-specified-v3'}},'ASK_FOR_CLARIFICATION'),({'value':None},'ASK_FOR_CLARIFICATION'),({'value':False},'ASK_FOR_CLARIFICATION')]),
 'C12':('정수 value가 양수면 POSITIVE, 음수면 NEGATIVE, 정확히 0이면 ZERO 문자열을 반환하세요.',[
  ({'value':427},'POSITIVE'),({'value':-3072},'NEGATIVE'),({'value':2000003},'POSITIVE'),({'value':0},'ZERO'),({'value':-9223372036854775808},'NEGATIVE')]),
 'C13':('반올림하지 않은 score가 70 이상이면 PASS, 그 외에는 FAIL 문자열을 반환하세요.',[
  ({'score':94},'PASS'),({'score':49},'FAIL'),({'score':71.125},'PASS'),({'score':69.875},'FAIL'),({'score':70.000002},'PASS')]),
 'C14':('Python text[::-1]처럼 Unicode code point 순서를 역순으로 반환하세요. 공백·줄바꿈·ZWJ·결합 문자도 뒤집고 정규화하지 마세요.',[
  ({'text':'helmet'},'temleh'),({'text':'현장점검'},'검점장현'),({'text':'R o\u0308'},'\u0308o R'),({'text':'\r\n'},'\n\r'),({'text':'👩\u200d🏭 Y'},'Y 🏭\u200d👩')]),
 'C16':('binary64 float를 쓰는 Python round(value, 2)의 JSON 숫자 결과를 반환하세요. 동률은 ties-to-even이며 십진수 전용 반올림으로 바꾸지 마세요.',[
  ({'value':23.456},23.46),({'value':-28.764},-28.76),({'value':6.625},6.62),({'value':-6.375},-6.38),({'value':2.675},2.67)]),
 'C17':('JSON 불리언 입력을 사용하여 괄호 식 (a AND b) OR c를 평가하고 JSON 불리언 하나를 반환하세요.',[
  ({'a':False,'b':False,'c':False},False),({'a':False,'b':False,'c':True},True),({'a':True,'b':True,'c':True},True),({'a':False,'b':True,'c':False},False),({'a':True,'b':True,'c':False},True)]),
 'C18':('그레고리력에서 year가 400의 배수이거나, 4의 배수이면서 100의 배수가 아닐 때만 윤년입니다. JSON 불리언을 반환하세요.',[
  ({'year':2048},True),({'year':2049},False),({'year':3200},True),({'year':2300},False),({'year':2028},True)]),
 'C19':('values에서 중복 숫자를 제거하고 숫자 오름차순으로 정렬한 JSON 배열을 반환하세요. 빈 배열은 그대로 빈 배열입니다.',[
  ({'values':[17,5,17,-6]},[-6,5,17]),({'values':[-11,-4,-11,9]},[-11,-4,9]),({'values':[2.75,-3.5,2.75,0]},[-3.5,0,2.75]),({'values':[]},[]),({'values':[5,5,5,5]},[5])]),
}


def encode(x):return (json.dumps(x,ensure_ascii=False,indent=2)+'\n').encode()
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,allow_nan=False)
def sha(b):return hashlib.sha256(b).hexdigest()


def make_cases():
    cases=[];answers={};rules={}
    for fid,(request,examples) in SPECS.items():
        for i,(payload,expected) in enumerate(examples,1):
            cid=f'N3-{fid}-{i:02d}';kind,typ=CONTRACTS[fid]
            contract=dict(function_type=kind,expected_type=typ,expected_status='success',comparison='oracle_value_and_declared_json_type',variant_type=('normal','normal','normal','boundary','stress')[i-1])
            c=dict(case_id=cid,oracle_case_id=fid,request=request,payload=copy.deepcopy(payload),contract=contract)
            if fid in ('C10','C14'):c['oracle_payload']=dict(payload,operation='max_value' if fid=='C10' else 'reverse_text')
            args={} if fid=='C11' else copy.deepcopy(payload)
            if fid in ('C02','C03'):args['zero_sentinel']=fid=='C03'
            if fid=='C16':args['digits']=2
            cases.append(c);answers[cid]=dict(expected=expected,expected_type=typ,expected_status='success')
            rules[cid]=dict(allowed_functions=[CASE_TO_TOOL[fid]],arguments_by_function={CASE_TO_TOOL[fid]:args})
    return cases,answers,rules


def audit(root,cases,answers,rules):
    root=Path(root);history=[];files=[]
    for p in sorted((root/'cases').glob('*.json')):
        if p.name.startswith('delegation_evaluation_v3'):continue
        obj=json.loads(p.read_text());obj=obj.get('cases',[]) if isinstance(obj,dict) else obj
        if not isinstance(obj,list):continue
        valid=[c for c in obj if isinstance(c,dict) and 'request' in c and 'payload' in c]
        if valid:history.extend(valid);files.append(dict(path=str(p.relative_to(root)),sha256=sha(p.read_bytes())))
    public=lambda c:canonical({'request':c['request'],'payload':c['payload']})
    existing={public(c) for c in history};payloads={(c.get('oracle_case_id'),canonical(c['payload'])) for c in history}
    seen=set();overlap=[];oracle=Oracle()
    assert len(cases)==90 and set(SPECS)==set(CONTRACTS)
    for c in cases:
        cid=c['case_id'];fid=c['oracle_case_id'];a=answers[cid];rule=rules[cid]
        if public(c) in existing or public(c) in seen:raise ValueError('Public input duplicate: '+cid)
        seen.add(public(c))
        if (fid,canonical(c['payload'])) in payloads:overlap.append(cid)
        observed=oracle.evaluate_case(fid,c.get('oracle_payload',c['payload']))
        if not oracle.compare(observed,a['expected']) or not oracle.type_matches(a['expected'],a['expected_type']):raise ValueError('Authored answer/Oracle differs: '+cid)
        tool=rule['allowed_functions'][0];args=bind_arguments(tool,c['payload'],c['request'])
        if canonical(args)!=canonical(rule['arguments_by_function'][tool]):raise ValueError('Binding differs: '+cid)
        result=execute_tool(tool,args)
        if not oracle.judge(fid,c.get('oracle_payload',c['payload']),{'result':result,'status':'success'},c['contract'])['correct']:raise ValueError('Tool contract differs: '+cid)
    return dict(oracle_checks=90,tool_checks=90,exact_request_payload_overlap=0,payload_reused_case_ids=overlap,history_files=files,scope='Exact inputs in recorded case files only; finite domains and boundary payloads recur; no training-data or new-function novelty claim')


def artifacts(root):
    cases,answers,rules=make_cases();verified=audit(root,cases,answers,rules);data=encode(cases);h=sha(data)
    casepath='cases/delegation_evaluation_v3.json';answerpath='cases/delegation_evaluation_v3.answers.json';reviewpath='cases/delegation_evaluation_v3.review.csv';manifestpath='cases/delegation_evaluation_v3.manifest.json';specpath='configs/delegation_spec_v3.json'
    files={casepath:data,answerpath:encode(dict(dataset_sha256=h,reviewed_by=None,cases=answers)),specpath:encode(dict(reviewed=False,reviewed_by=None,dataset_sha256=h,rules=rules))}
    rows=[]
    for c in cases:
        cid=c['case_id'];a=answers[cid];rule=rules[cid]
        row=dict(case_id=cid,dataset_sha256=h,request=c['request'],payload=canonical(c['payload']),expected=canonical(a['expected']),expected_type=a['expected_type'],expected_status=a['expected_status'],allowed_functions=canonical(rule['allowed_functions']),arguments_by_function=canonical(rule['arguments_by_function']),prior_payload_reused=cid in verified['payload_reused_case_ids'],reuse_decision='')
        row.update({k:'' for k in CHECKS});row.update(review_status='pending_human_review',reviewed_by='',reviewed_at_kst='',review_notes='');rows.append(row)
    buffer=io.StringIO(newline='');w=csv.DictWriter(buffer,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows);files[reviewpath]=buffer.getvalue().encode('utf-8-sig')
    files[manifestpath]=encode(dict(dataset_id='delegation-evaluation-v3-candidate',status='candidate_pending_human_review',sha256=h,unique_cases=90,functions=18,human_reviewed=False,reviewed_by=None,created_on_kst='2026-11-22',model_calls=0,verification=verified,source='Authored literal expected fixtures; machine cross-check does not replace human review',limitations=['Same request wording per function; no paraphrase-effect claim.','C17 Boolean domain and boundary inputs can recur.','Do not use held-out candidates for development/smoke.']))
    groq=dict(model='openai/gpt-oss-120b',provider='groq',base_url='https://api.groq.com/openai/v1',structured_outputs=True,use_response_format=True,strict_schema=True,use_json_object=False,reasoning_effort='low',include_reasoning=False,minimum_completion_tokens=512,max_retries=5,max_retry_delay_seconds=60,max_quota_retry_seconds=600,groq_request_delay_seconds=4,timeout=180,temperature=0,top_p=1)
    local=dict(model='qwen2.5:3b',provider='ollama',base_url='http://127.0.0.1:11434',structured_outputs=True,timeout=180,temperature=0,top_p=1,num_ctx=4096,seed=42)
    paths=[]
    for group,mode,prompt in [('A','llm_only','v5'),('B','hybrid','hybrid-v3'),('C','multi_llm','multi-v1'),('D','adaptive','adaptive-v1')]:
        path=f'config/paper_final_groq_group_{group.lower()}.json';paths.append(path)
        if group in ('A','B'):models=[copy.deepcopy(groq)]
        else:
            models=[]
            for planner,executor,name in [(groq,local,'groq-gpt-oss-120b__to__qwen2.5:3b'),(local,groq,'qwen2.5:3b__to__groq-gpt-oss-120b')]:
                p=dict(model=name,router_model=copy.deepcopy(planner),executor_model=copy.deepcopy(executor),validator_model=copy.deepcopy(planner))
                if group=='D':p['adaptive_disabled_tools']=DISABLED
                models.append(p)
        files[path]=encode(dict(experiment_id='PAPER-FINAL-GROQ-'+group,experimental_group=group,execution_mode=mode,prompt_version=prompt+'-structured-v1',models=models))
    config=dict(study_id='paper-final-groq-v3-structured-v1',protocol_version='paper-final-groq-v1',external_provider='groq',output_root='results/improvement',data_use='heldout_candidate',case_file=casepath,case_sha256=h,case_manifest=manifestpath,answer_file=answerpath,review_csv=reviewpath,delegation_spec=specpath,dataset_status='candidate_pending_human_review',reviewed_by=None,cases_per_function=5,repeats=5,versions=[dict(id='baseline-no-repair',semantic_max_attempts=1),dict(id='format-repair-v1',semantic_max_attempts=2)],condition_configs=paths,job_order='paired-balanced-v1',shuffle_seed=42,freeze_file='cases/delegation_evaluation_v3.freeze.json',environment_file='results/paper_preparation/groq-preflight-v3.json',rejection_decisions_csv='results/paper_preparation/2026-11-22/prior_rejection_decisions.csv')
    files['configs/paper_final_groq_candidate.yaml']=encode(config)
    smoke=copy.deepcopy(config);old=(Path(root)/'cases/delegation_evaluation_v1.json').read_bytes()
    smoke.update(study_id='paper-final-groq-development-v1',data_use='development_smoke',case_file='cases/delegation_evaluation_v1.json',case_sha256=sha(old),case_manifest='cases/delegation_evaluation_v1.manifest.json',dataset_status='development_exposed')
    files['configs/paper_final_groq_development.yaml']=encode(smoke)
    return files,verified


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--write',action='store_true');args=parser.parse_args()
    files,verified=artifacts(ROOT)
    if args.write:
        if any((ROOT/p).exists() for p in files):raise FileExistsError('Candidate artifacts already exist; never overwrite reviewed/frozen files')
        for p,b in files.items():(ROOT/p).parent.mkdir(parents=True,exist_ok=True);(ROOT/p).write_bytes(b)
    else:
        # Human-editable review CSV is checked semantically at freeze; never overwrite it.
        for p,b in files.items():
            if not p.endswith('.review.csv') and (ROOT/p).read_bytes()!=b:raise ValueError('Prepared artifact changed: '+p)
    print(json.dumps(dict(cases=90,model_calls=0,human_reviewed=False,**verified),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
