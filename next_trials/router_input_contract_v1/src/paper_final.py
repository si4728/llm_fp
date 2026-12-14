"""Review gates and balanced ordering for the active OpenAI paper protocol."""
from __future__ import annotations

import csv
import hashlib
import json
import random
from datetime import datetime,timezone
from pathlib import Path

CHECKS=('rule_review','value_review','type_review','status_review','functions_review')
DISABLED=['count_unicode','count_non_space','sorted_unique']


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_plan(root,config,cases,smoke=False,exploratory=False):
    if config.get('external_provider')!='openai':raise ValueError('Paper protocol uses OpenAI; Groq is reference-only')
    if config.get('review_authority')=='ai_self_review' and config.get('data_use')!='ai_self_reviewed_exploratory':
        raise ValueError('AI self-review cannot be relabeled as human-reviewed data')
    if config.get('data_use')=='heldout_candidate':
        if smoke or exploratory:raise ValueError('Held-out candidates cannot be used for smoke/exploratory calls; use the separate development configuration')
        if len(cases)!=90 or len({c['oracle_case_id'] for c in cases})!=18:
            raise ValueError('Paper protocol requires all 90 cases / 18 functions')
    elif config.get('data_use')=='ai_self_reviewed_exploratory':
        if smoke or not exploratory:raise ValueError('AI self-reviewed inputs require exploratory mode; not human-reviewed confirmatory data')
        if config.get('review_authority')!='ai_self_review' or config.get('dataset_status')!='ai_self_reviewed_exploratory':
            raise ValueError('AI review authority/status must be explicit')
        if len(cases)!=90 or len({c['oracle_case_id'] for c in cases})!=18:raise ValueError('AI study requires 90 cases / 18 functions')
    elif config.get('data_use')=='development_smoke':
        if not smoke:raise ValueError('Development configuration is smoke-only')
        historical=Path(root)/'cases/delegation_evaluation_v1.json'
        if sha(historical)!=config['case_sha256']:raise ValueError('Smoke must use the historical development dataset')
    else:raise ValueError('Unknown paper data use')
    if config.get('repeats')!=5:raise ValueError('Paper protocol requires five repeats')
    if config.get('versions')!=[{'id':'baseline-no-repair','semantic_max_attempts':1},{'id':'format-repair-v1','semantic_max_attempts':2}]:
        raise ValueError('Paper versions must differ only in the format attempt budget')
    if config.get('job_order')!='paired-balanced-v1':raise ValueError('Balanced paired job order required')
    groups=[]
    for path in config['condition_configs']:
        cfg=json.loads((Path(root)/path).read_text());g=cfg['experimental_group'];groups.append(g)
        if len(cfg['models'])!=(2 if g in ('C','D') else 1):raise ValueError('Unexpected model profile count')
        for p in cfg['models']:
            specs=[p] if p.get('provider') else [p['router_model'],p['executor_model'],p['validator_model']]
            if g=='D' and p.get('adaptive_disabled_tools')!=DISABLED:raise ValueError('D tool availability changed')
            for spec in specs:
                if not spec.get('structured_outputs'):raise ValueError('All paper roles require structured contracts')
                if spec['provider']=='openai':
                    if spec['model']!='gpt-6-luna' or spec['base_url']!='https://api.openai.com/v1' or spec.get('api')!='responses':
                        raise ValueError('OpenAI model/endpoint differs from paper protocol')
                    if not spec.get('strict_schema') or not spec.get('use_response_format'):
                        raise ValueError('OpenAI strict JSON Schema required')
                    if spec.get('openai_request_delay_seconds')!=0 or spec.get('reasoning_effort')!='none' or spec.get('temperature')!=0 or spec.get('send_temperature') is not True:
                        raise ValueError('OpenAI temperature/reasoning settings changed')
                elif spec['provider']!='ollama' or spec['model']!='qwen2.5:3b':
                    raise ValueError('Unexpected local model/provider')
    if sorted(groups)!=['A','B','C','D']:raise ValueError('Exactly groups A-D required')


def balanced_jobs(jobs,config):
    pairs={}
    for j in jobs:
        key=(j['condition']['group'],j['profile']['model'],j['case']['case_id'],j['repeat_id'])
        pairs.setdefault(key,[]).append(j)
    keys=sorted(pairs);random.Random(config.get('shuffle_seed',42)).shuffle(keys)
    ordered=[]
    for i,key in enumerate(keys):
        pair=sorted(pairs[key],key=lambda j:j['condition']['version'])
        if len(pair)!=2:raise ValueError('Expected two versions for each paired unit')
        ordered.extend(pair if i%2==0 else pair[::-1])
    return ordered


def reviewed_rows(root,config):
    root=Path(root)
    with (root/config['review_csv']).open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    cases=json.loads((root/config['case_file']).read_text())
    answers=json.loads((root/config['answer_file']).read_text())['cases']
    spec=json.loads((root/config['delegation_spec']).read_text())
    reused=set(json.loads((root/config['case_manifest']).read_text())['verification']['payload_reused_case_ids'])
    index={r['case_id']:r for r in rows}
    if len(rows)!=len(index) or set(index)!={c['case_id'] for c in cases}:raise ValueError('Review CSV must cover each case exactly once')
    for c in cases:
        r=index[c['case_id']];a=answers[c['case_id']];rule=spec['rules'][c['case_id']]
        if r['dataset_sha256']!=config['case_sha256'] or r['request']!=c['request'] or json.loads(r['payload'])!=c['payload']:
            raise ValueError('Review input/hash differs: '+c['case_id'])
        if json.dumps(json.loads(r['expected']),sort_keys=True)!=json.dumps(a['expected'],sort_keys=True) or r['expected_type']!=a['expected_type'] or r['expected_status']!=a['expected_status']:
            raise ValueError('Review answer differs: '+c['case_id'])
        if json.loads(r['allowed_functions'])!=rule['allowed_functions'] or json.loads(r['arguments_by_function'])!=rule['arguments_by_function']:
            raise ValueError('Reviewed function mapping differs: '+c['case_id'])
        if r.get('prior_payload_reused')!=str(c['case_id'] in reused):raise ValueError('Payload reuse label differs: '+c['case_id'])
        if r['review_status']!='approved' or not r['reviewed_by'].strip() or not r['reviewed_at_kst'].strip() or any(r[k]!='approved' for k in CHECKS):
            raise ValueError('Human review is pending: '+c['case_id'])
        if c['case_id'] in reused and (r.get('reuse_decision')!='retain_with_disclosure' or not r['review_notes'].strip()):
            raise ValueError('Explicit payload reuse review is required: '+c['case_id'])
    return rows


def validate_local_digest(root,config):
    """Check the frozen local model tag before any final paid model calls."""
    from urllib.request import urlopen
    expected=json.loads((Path(root)/config['environment_file']).read_text())['ollama_model_digest']
    with urlopen('http://127.0.0.1:11434/api/tags',timeout=10) as response:data=json.load(response)
    model=next((m for m in data.get('models',[]) if m.get('name')=='qwen2.5:3b' or m.get('model')=='qwen2.5:3b'),None)
    if not model or model.get('digest')!=expected:raise ValueError('Local model digest differs from frozen environment; no final calls made')


def validate_review(root,config,plan,smoke=False,exploratory=False):
    validate_plan(root,config,plan['cases'],smoke,exploratory)
    if config['data_use']=='development_smoke':return
    if config['data_use']=='ai_self_reviewed_exploratory':
        from src.paper_self_review import validate_ai_review
        validate_ai_review(root,config,plan)
        return
    root=Path(root)
    if config.get('dataset_status')!='reviewed_frozen_unseen' or not config.get('reviewed_by'):
        raise ValueError('Human review/freeze pending; use the review worksheet and freeze command')
    freeze=json.loads((root/config['freeze_file']).read_text())
    if freeze.get('status')!='human_reviewed_frozen':raise ValueError('Final freeze is not approved')
    for path,expected in freeze['files_sha256'].items():
        if sha(root/path)!=expected:raise ValueError('Frozen paper artifact changed: '+path)
    current={str(p.relative_to(root)):sha(p) for folder in ('src','scripts') for p in sorted((root/folder).glob('*.py'))}
    if current!=freeze['source_code_sha256']:raise ValueError('Code changed after paper freeze; use a new protocol/freeze')
    reviewed_rows(root,config)


def freeze(root,config_path):
    """Import actual signed worksheet decisions; never manufacture approvals."""
    root=Path(root);config=json.loads((root/config_path).read_text())
    from src.improvement import study_plan
    study_plan(root,config)  # local validation, no calls
    rows=reviewed_rows(root,config)
    with (root/config['rejection_decisions_csv']).open(encoding='utf-8-sig') as f:decisions=list(csv.DictReader(f))
    expected={'N2-C04-05','N2-C06-04','N2-C06-05','N2-C08-02','N2-C09-04','N2-C09-05','N2-C10-05'}
    if len(decisions)!=7 or {r['case_id'] for r in decisions}!=expected:raise ValueError('Seven prior rejection decisions required')
    if any(r['openai_review_decision'] not in ('historical_only','exclude_previous_input_in_openai') or not all(r[k].strip() for k in ('reason','reviewed_by','reviewed_at_kst')) for r in decisions):
        raise ValueError('Prior rejection decisions require a signed reason; no automatic resend')
    environment=json.loads((root/config['environment_file']).read_text())
    if environment.get('openai_model_id')!='gpt-6-luna' or not environment.get('ollama_model_digest') or not environment.get('checked_at'):
        raise ValueError('Run development preflight to record actual model availability/digest')
    frozen_path=Path('configs/paper_final_openai_frozen.yaml')
    spec_path=Path('configs/delegation_spec_v3.openai.reviewed.json')
    freeze_path=Path(config['freeze_file'])
    if any((root/p).exists() for p in (frozen_path,spec_path,freeze_path)):raise FileExistsError('Freeze exists; use a new protocol version instead of overwriting')
    spec=json.loads((root/config['delegation_spec']).read_text())
    reviewers=sorted({r['reviewed_by'].strip() for r in rows})
    spec.update(reviewed=True,reviewed_by=', '.join(reviewers))
    config.update(dataset_status='reviewed_frozen_unseen',reviewed_by=', '.join(reviewers),delegation_spec=str(spec_path))
    encode=lambda x:(json.dumps(x,ensure_ascii=False,indent=2)+'\n').encode()
    payloads={str(spec_path):encode(spec),str(frozen_path):encode(config)}
    paths=[config_path,config['case_file'],config['case_manifest'],config['answer_file'],config['review_csv'],config['environment_file'],config['rejection_decisions_csv']]+config['condition_configs']
    hashes={p:sha(root/p) for p in paths};hashes.update({p:hashlib.sha256(b).hexdigest() for p,b in payloads.items()})
    record=dict(status='human_reviewed_frozen',frozen_at=datetime.now(timezone.utc).isoformat(),reviewed_by=reviewers,dataset_sha256=config['case_sha256'],files_sha256=hashes,
                source_code_sha256={str(p.relative_to(root)):sha(p) for folder in ('src','scripts') for p in sorted((root/folder).glob('*.py'))})
    for p,b in payloads.items():(root/p).write_bytes(b)
    (root/freeze_path).write_bytes(encode(record))
    return frozen_path
