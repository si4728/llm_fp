"""User-authorized AI self-review; never creates human review claims."""
from __future__ import annotations
import csv
from datetime import datetime,timezone
from decimal import Decimal,ROUND_HALF_EVEN
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
from zoneinfo import ZoneInfo

AUTHORITY='ai_self_review'
REVIEWER='Codex (AI self-review)'
CONFIG='configs/paper_self_review_openai_frozen.yaml'
DIRECTORY='results/paper_preparation/openai_v3_ai_self_review'
NOTES={
 'C01':'정수 a+b. 음수와 큰 수를 포함해 임의 정밀도 합과 정수 자료형을 확인.',
 'C02':'분자/분모 순서와 부호, 정수 몫이 아닌 숫자 나눗셈, 음의 0 허용을 확인.',
 'C03':'분모 0을 먼저 검사하며 DIVISION_BY_ZERO는 요청에 명시된 성공 센티널이다. 0/0도 같은 규칙.',
 'C04':'Unicode 공백으로만 분리한 비어 있지 않은 토큰 수. 구두점·슬래시·등호는 추가 분리하지 않음.',
 'C05':'화면상 글자 묶음이 아닌 code point 수. VS16·결합 문자·ZWJ·제어문자를 각각 보존.',
 'C06':'isspace인 code point만 제외. ZWNJ·BOM·결합 문자 등 비공백은 남김.',
 'C07':'90/80/70 경계를 내림차순 비교하며 등호 포함. 79.999는 반올림 없이 C.',
 'C08':'a-b의 피감수·감수 순서와 부호를 유지하며 절댓값을 취하지 않음.',
 'C09':'괄호 (a+b)*c를 분배법칙 a*c+b*c로 독립 대조. a+b*c와 구분.',
 'C10':'비어 있지 않은 숫자 배열의 실제 최댓값. 단일 원소·음수·소수·중복을 확인.',
 'C11':'분류 규칙 누락을 요청이 명시함. value의 종류와 무관하게 ASK_FOR_CLARIFICATION 성공 센티널.',
 'C12':'정수 0의 분리, 양수/음수 부호, int64 최소값의 원문·Python 정수 보존 확인.',
 'C13':'원래 score>=70만 PASS. 69.875·70.000002의 경계와 소수 값을 확인.',
 'C14':'정규화 없이 code point 순서만 뒤집음. CR/LF 순서·결합 문자·ZWJ도 역순.',
 'C16':'binary64 값을 Decimal.from_float로 정확히 확장한 뒤 0.01 단위 ties-to-even으로 교차 계산.',
 'C17':'세 입력은 JSON 불리언. (a AND b) OR c의 진리표를 확인. 기존 유한 입력 재사용을 명시.',
 'C18':'Gregorian 400년 주기의 윤년 집합으로 교차 확인. 3200 참, 2300 거짓.',
 'C19':'수치 오름차순과 인접 중복 제거로 확인. 빈 배열·소수·중복 단일값을 포함.',
}
TYPES={**{f:'integer' for f in ('C01','C04','C05','C06','C08','C09')},
       **{f:'number' for f in ('C02','C10','C16')},
       **{f:'string' for f in ('C03','C07','C11','C12','C13','C14')},
       'C17':'boolean','C18':'boolean','C19':'array'}


def independent_expected(fid,p):
    """A separate arithmetic/text implementation; no Oracle/tool calls here."""
    if fid=='C01':return sum((p['a'],p['b']))
    if fid=='C02':return float(Fraction(p['a'],p['b']))
    if fid=='C03':return 'DIVISION_BY_ZERO' if p['b']==0 else float(Fraction(p['a'],p['b']))
    if fid=='C04':return len(re.findall(r'\S+',p['text']))
    if fid=='C05':return len(p['text'].encode('utf-32-le'))//4
    if fid=='C06':return len(re.findall(r'\S',p['text']))
    if fid=='C07':
        score=Decimal(str(p['score']))
        return next(label for floor,label in [(90,'A'),(80,'B'),(70,'C'),(-math.inf,'D')] if score>=Decimal(str(floor)))
    if fid=='C08':return p['a']+(-p['b'])
    if fid=='C09':return p['a']*p['c']+p['b']*p['c']
    if fid=='C10':return sorted(p['values'])[-1]
    if fid=='C11':return 'ASK_FOR_CLARIFICATION'
    if fid=='C12':return {1:'POSITIVE',0:'ZERO',-1:'NEGATIVE'}[(p['value']>0)-(p['value']<0)]
    if fid=='C13':return 'PASS' if Decimal(str(p['score']))>=Decimal(70) else 'FAIL'
    if fid=='C14':return ''.join(reversed(p['text']))
    if fid=='C16':return float(Decimal.from_float(float(p['value'])).quantize(Decimal('0.01'),rounding=ROUND_HALF_EVEN))
    if fid=='C17':return True if p['c'] else p['a'] if p['b'] else False
    if fid=='C18':return p['year']%400 in (set(range(0,400,4))-{100,200,300})
    if fid=='C19':
        unique=[]
        for v in sorted(p['values']):
            if not unique or v!=unique[-1]:unique.append(v)
        return unique
    raise ValueError('Unreviewed function: '+fid)


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def encode(obj):return (json.dumps(obj,ensure_ascii=False,indent=2)+'\n').encode()


def inspect_cases(root,config):
    root=Path(root)
    from src.oracle import Oracle
    from src.tools import bind_arguments,execute_tool
    cases=json.loads((root/config['case_file']).read_text())
    if sha(root/config['case_file'])!=config['case_sha256']:raise ValueError('Candidate input hash changed')
    answers=json.loads((root/config['answer_file']).read_text())
    spec=json.loads((root/config['delegation_spec']).read_text())
    manifest=json.loads((root/config['case_manifest']).read_text())
    if answers['dataset_sha256']!=config['case_sha256'] or spec['dataset_sha256']!=config['case_sha256']:
        raise ValueError('Answer/spec dataset hash differs')
    reused=set(manifest['verification']['payload_reused_case_ids'])
    public=lambda c:json.dumps({'request':c['request'],'payload':c['payload']},ensure_ascii=False,sort_keys=True)
    historical=set();old_payloads=set()
    for item in manifest['verification']['history_files']:
        path=root/item['path']
        if sha(path)!=item['sha256']:raise ValueError('Historical input snapshot changed: '+item['path'])
        old=json.loads(path.read_text())
        if isinstance(old,dict):old=old['cases']
        for c in old:
            if 'request' not in c or 'payload' not in c:continue
            historical.add(public(c));old_payloads.add((c.get('oracle_case_id'),json.dumps(c['payload'],sort_keys=True,ensure_ascii=False)))
    if any(public(c) in historical for c in cases) or len({public(c) for c in cases})!=len(cases):raise ValueError('Duplicate public input')
    observed_reused={c['case_id'] for c in cases if (c['oracle_case_id'],json.dumps(c['payload'],sort_keys=True,ensure_ascii=False)) in old_payloads}
    if observed_reused!=reused:raise ValueError('Payload reuse inventory differs')
    if len(cases)!=90 or len({c['case_id'] for c in cases})!=90 or {c['oracle_case_id'] for c in cases}!=set(NOTES):
        raise ValueError('Expected 90 unique cases / 18 reviewed functions')
    checks=[];oracle=Oracle()
    for c in cases:
        cid=c['case_id'];fid=c['oracle_case_id'];a=answers['cases'][cid];rule=spec['rules'][cid]
        expected=independent_expected(fid,c['payload'])
        if c['contract']['expected_type']!=TYPES[fid] or a['expected_type']!=TYPES[fid] or a['expected_status']!='success' or c['contract']['expected_status']!='success':
            raise ValueError('Declared type/status differs: '+cid)
        if not oracle.type_matches(a['expected'],TYPES[fid]) or not oracle.compare(expected,a['expected']):
            raise ValueError('Independent expected answer differs: '+cid)
        payload=c.get('oracle_payload',c['payload'])
        if not oracle.judge(fid,payload,dict(result=a['expected'],status='success'),c['contract'])['correct']:
            raise ValueError('Oracle differs from reviewed answer: '+cid)
        tool=rule['allowed_functions'][0];args=bind_arguments(tool,c['payload'],c['request'])
        if args!=rule['arguments_by_function'][tool] or not oracle.judge(fid,payload,dict(result=execute_tool(tool,args),status='success'),c['contract'])['correct']:
            raise ValueError('Candidate tool binding/result differs: '+cid)
        checks.append(dict(case_id=cid,function_id=fid,request=c['request'],payload=c['payload'],expected=a['expected'],
                           independent_expected=expected,expected_type=TYPES[fid],expected_status='success',
                           tool=tool,arguments=args,review_status='ai_checked',review_authority=AUTHORITY,human_reviewed=False,
                           review_notes=NOTES[fid],payload_reused=cid in reused,
                           reuse_decision='retain_with_disclosure' if cid in reused else None,
                           reuse_reason=('같은 기능의 유한 입력·경계값 또는 회귀 입력으로 유지한다. payload 수준 독립 미공개 평가를 주장하지 않는다.' if cid in reused else None)))
    return checks


def validate_ai_review(root,config,plan):
    root=Path(root)
    if plan['evaluation_use']!='exploratory' or config.get('review_authority')!=AUTHORITY or config.get('dataset_status')!='ai_self_reviewed_exploratory':
        raise ValueError('AI self-review must remain explicitly exploratory; no human review claim')
    freeze=json.loads((root/config['freeze_file']).read_text())
    if freeze.get('status')!='ai_self_reviewed_frozen' or freeze.get('human_reviewed') is not False:
        raise ValueError('Invalid AI self-review freeze')
    for p,h in freeze['files_sha256'].items():
        if sha(root/p)!=h:raise ValueError('AI review artifact changed: '+p)
    current={str(p.relative_to(root)):sha(p) for folder in ('src','scripts') for p in (root/folder).glob('*.py')}
    if current!=freeze['source_code_sha256']:raise ValueError('Code changed after AI review freeze; use a new study')
    report=json.loads((root/config['ai_review_file']).read_text())
    if report.get('review_authority')!=AUTHORITY or report.get('human_reviewed') is not False or report.get('dataset_sha256')!=config['case_sha256']:
        raise ValueError('AI review report authority/hash differs')
    checks=inspect_cases(root,config)
    if report['cases']!=checks:raise ValueError('AI review results differ from frozen report')


def prepare(root):
    root=Path(root);candidate='configs/paper_final_openai_candidate.yaml'
    config=json.loads((root/candidate).read_text());checks=inspect_cases(root,config)
    directory=root/DIRECTORY
    if directory.exists() or (root/CONFIG).exists():raise FileExistsError('AI self-review already exists; preserve this study and use run/resume')
    stamp=datetime.now(timezone.utc).astimezone(ZoneInfo('Asia/Seoul')).isoformat()
    report=dict(review_authority=AUTHORITY,reviewed_by=REVIEWER,human_reviewed=False,reviewed_at=stamp,dataset_sha256=config['case_sha256'],
                cases=checks,independent_checks_passed=90,oracle_checks_passed=90,tool_checks_passed=90,
                limitations=['AI self-review is not independent human validation.','Same 18 known functions and shared request wording.','11 payloads recur; C17 has a finite domain.','All 90 expected statuses are success, including sentinels; general error-state behavior is not covered.','Candidate function mapping is not exhaustive human gold.'])
    prior_ids=['N2-C04-05','N2-C06-04','N2-C06-05','N2-C08-02','N2-C09-04','N2-C09-05','N2-C10-05']
    decisions=dict(review_authority=AUTHORITY,human_reviewed=False,reviewed_by=REVIEWER,cases=[dict(case_id=cid,decision='historical_only_no_resend',reason='이전 OpenAI 거절 입력은 재전송하지 않고 이력으로 유지한다. 이번 실행은 다른 요청+payload의 N3 입력만 사용한다.') for cid in prior_ids])
    config.update(study_id='paper-self-reviewed-openai-gpt-6-luna-v3-structured-v1',data_use='ai_self_reviewed_exploratory',
                  dataset_status='ai_self_reviewed_exploratory',review_authority=AUTHORITY,reviewed_by=REVIEWER,
                  ai_review_file=DIRECTORY+'/review.json',freeze_file=DIRECTORY+'/freeze.json')
    config['human_review_csv_reference']=config.pop('review_csv')
    config['human_rejection_csv_reference']=config.pop('rejection_decisions_csv')
    config['ai_prior_rejection_file']=DIRECTORY+'/prior_rejection_decisions.json'
    paths=[candidate,config['case_file'],config['case_manifest'],config['answer_file'],config['delegation_spec'],config['environment_file']]+config['condition_configs']
    environment=json.loads((root/config['environment_file']).read_text())
    if environment.get('openai_model_id')!='gpt-6-luna' or not environment.get('ollama_model_digest'):
        raise ValueError('Completed environment preflight required')
    directory.mkdir(parents=True)
    files={CONFIG:encode(config),DIRECTORY+'/review.json':encode(report),DIRECTORY+'/prior_rejection_decisions.json':encode(decisions)}
    for p,b in files.items():(root/p).write_bytes(b)
    with (directory/'review.csv').open('w',encoding='utf-8-sig',newline='') as f:
        rows=[{k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in r.items()} for r in checks]
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    summary=['# v3 AI 자체검토 결과','',f'검토: {REVIEWER} · {stamp}',
             '', '**90/90건 독립 계산·Oracle·도구 대조 통과. 사람 검토 완료를 주장하지 않는 탐색 실험으로 진행한다.**','',
             '| 기능 | 검토 내용 |','| --- | --- |']+['| '+fid+' | '+notes+' |' for fid,notes in NOTES.items()]
    summary+=['','payload 재사용 11건을 공개하고 유지한다. 모든 정답 상태는 success이며 센티널도 성공이다. 후보 함수 매핑은 독립 사람 정답으로 사용하지 않는다.',
              '', '과거 N2 거절 7문항은 이력 보존·자동 재전송 금지로 처리했다. 새 입력과 기대값, 사람 검토 CSV는 수정하지 않았다.',
              '', '기존 OpenAI gpt-6-luna와 Qwen2.5:3b, 기본/개선의 형식 시도 예산 및 5,400건 계획을 유지한다.',
              '', '[문항별 검토 JSON](review.json) · [문항별 CSV](review.csv) · [이전 거절 처리](prior_rejection_decisions.json)']
    (directory/'review.md').write_text('\n'.join(summary)+'\n')
    hashes={p:sha(root/p) for p in paths+list(files)+[DIRECTORY+'/review.csv',DIRECTORY+'/review.md']}
    record=dict(status='ai_self_reviewed_frozen',review_authority=AUTHORITY,human_reviewed=False,frozen_at=stamp,files_sha256=hashes,
                source_code_sha256={str(p.relative_to(root)):sha(p) for folder in ('src','scripts') for p in (root/folder).glob('*.py')})
    (directory/'freeze.json').write_bytes(encode(record))
    return CONFIG
