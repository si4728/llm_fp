"""Frozen, staged exploratory research. All guards run before backend creation."""
from __future__ import annotations
import copy
import fcntl
import hashlib
import json
import random
import re
from contextlib import contextmanager
from pathlib import Path
from src.trial_guard import parent_state,sha
from src.improvement import request_rejected,utc

CONFIG='configs/research_suite.json'
FREEZE='configs/research_freeze.json'

def read(p):return json.loads(Path(p).read_text())
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def public_hash(c):return hashlib.sha256(canonical({'request':c['request'],'payload':c.get('payload')}).encode()).hexdigest()
def save(p,x):p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def rows(path):return [json.loads(l) for l in Path(path).read_text().splitlines()] if Path(path).exists() else []
def code_hashes(root):return {str(p.relative_to(root)):sha(p) for folder in ('src','scripts') for p in sorted((root/folder).glob('*.py'))}

@contextmanager
def suite_lock(root):
    p=Path(root)/'results/research/.execution.lock';p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise RuntimeError('Another research stage is running') from exc
        try:yield
        finally:fcntl.flock(lock,fcntl.LOCK_UN)

def jobs(root,config,experiment):
    cases=read(Path(root)/config['experiments'][experiment]);profiles=read(Path(root)/config['profile_file'])['models']
    groups=[]
    for c in cases:
        for p in profiles:
            for repeat in range(1,config['repeats']+1):
                block=[]
                for policy in config['policies']:
                    profile=copy.deepcopy(p);profile.update(router_catalog_policy=policy,router_common_guidance=config['router_common_guidance'],adaptive_disabled_tools=c.get('disabled_tools',[]))
                    for role in ('router_model','executor_model','validator_model'):profile[role]['semantic_max_attempts']=1
                    block.append(dict(experiment=experiment,case=c,profile=profile,policy=policy,repeat_id=repeat))
                groups.append(block)
    rng=random.Random(config['seed']);rng.shuffle(groups)
    # Rotate the four cells to balance position within each paired block.
    result=[]
    for i,block in enumerate(groups):
        offset=i%len(block);result.extend(block[offset:]+block[:offset])
    return result

def key(job):return (job['experiment'],job['case']['case_id'],job['profile']['router_model']['model'],job['policy'],job['repeat_id'])
def row_key(r):return tuple(r[k] for k in ('experiment','case_id','model_id','policy','repeat_id'))

def validate_cases(root):
    """Recheck literal answers and project-level payload novelty before freezing."""
    from src.oracle import Oracle
    from src.paper_self_review import independent_expected
    from src.tools import CASE_TO_TOOL,bind_arguments,execute_tool
    root=Path(root);config=read(root/CONFIG);oracle=Oracle()
    if config['policies']!=['ablation-none','ablation-schema','ablation-filter','ablation-both'] or config['repeats']!=5:raise ValueError('This protocol fixes four cells and five repeats')
    allcases={name:read(root/file) for name,file in {**config['experiments'],'holdout':'cases/r4_holdout.json','controls':'cases/r4_boolean_controls.json'}.items()}
    if {k:len(v) for k,v in allcases.items()}!={'r1':18,'r2':36,'r3':12,'holdout':34,'controls':2}:raise ValueError('Research case counts differ')
    checked=0
    for name in ('r1','r2','holdout','controls'):
        for c in allcases[name]:
            fid=c['oracle_case_id'];answer=c['expected']
            if c['preferred_tool']!=CASE_TO_TOOL[fid]:raise ValueError('Preferred function differs: '+c['case_id'])
            if not oracle.compare(independent_expected(fid,c['payload']),answer):raise ValueError('Independent answer differs: '+c['case_id'])
            if not oracle.judge(fid,c.get('oracle_payload',c['payload']),dict(result=answer,status='success'),c['contract'])['correct']:raise ValueError('Oracle/type/status differs: '+c['case_id'])
            value=execute_tool(c['preferred_tool'],bind_arguments(c['preferred_tool'],c['payload'],c['request']))
            if not oracle.compare(value,answer) or not oracle.type_matches(value,c['contract']['expected_type']):raise ValueError('Tool differs: '+c['case_id'])
            checked+=1
    manifest=read(root/'cases/research_manifest.json');seen=set()
    for item in manifest['history']:
        if sha(item['path'])!=item['sha256']:raise ValueError('Historical inputs changed since preparation')
        data=read(item['path']);data=data if isinstance(data,list) else data.get('cases',[])
        if not isinstance(data,list):continue
        for c in data:
            if not isinstance(c,dict) or 'request' not in c:continue
            match=re.search(r'C\d{2}',c.get('case_id',''));fid=c.get('oracle_case_id',match.group() if match else c.get('case_id'))
            seen.add((fid,canonical(c.get('payload'))))
    seen.update((c.get('oracle_case_id'),canonical(c.get('payload'))) for name in ('r1','r2','r3') for c in allcases[name])
    reused=[c['case_id'] for c in allcases['holdout'] if (c['oracle_case_id'],canonical(c['payload'])) in seen]
    if reused:raise ValueError('Holdout payload reused: '+','.join(reused))
    profiles=read(root/config['profile_file'])['models']
    if sorted((p['router_model']['provider'],p['router_model']['model']) for p in profiles)!=[('ollama','qwen2.5:3b'),('openai','gpt-6-luna')]:raise ValueError('Router models differ from this protocol')
    for p in profiles:
        if p['executor_model']!=p['validator_model'] or p['executor_model']['provider']!='openai' or p['executor_model']['model']!='gpt-6-luna' or p['adaptive_disabled_tools']:raise ValueError('Fixed execution/validation roles changed')
        for role in ('router_model','executor_model','validator_model'):
            if p[role].get('semantic_max_attempts')!=1 or any(k.lower() in ('api_key','secret','authorization') for k in p[role]):raise ValueError('Attempt/credential settings changed')
    return dict(independent_oracle_tool_checks=checked,holdout_payload_reused=reused,human_reviewed=False)

def prepare(root):
    root=Path(root)
    with suite_lock(root):
        if (root/FREEZE).exists():raise FileExistsError('Already frozen; preserve the protocol')
        config=read(root/CONFIG);status=parent_state(root,config)
        if not status['ready']:raise ValueError(status['reason'])
        checks=validate_cases(root)
        parent=(root/config['parent_root']).resolve();pcfg=read(parent/config['parent_study_config'])
        parent_cases=read(parent/pcfg['case_file']);byid={c['case_id']:c for c in parent_cases};blocked=set()
        for row in rows(status['source_file']):
            if not request_rejected(row):continue
            c=byid.get(row['case_id'])
            if c is None or hashlib.sha256(json.dumps(c,ensure_ascii=False,sort_keys=True).encode()).hexdigest()!=row.get('case_hash'):raise ValueError('Parent rejected case hash differs')
            blocked.add(public_hash(c))
        env=root/config['environment_file'];env.parent.mkdir(parents=True,exist_ok=True);env.write_bytes((parent/pcfg['environment_file']).read_bytes())
        files=set(config['experiments'].values())|{CONFIG,config['profile_file'],config['environment_file'],'cases/research_manifest.json','cases/r4_holdout.json','cases/r4_boolean_controls.json','configs/research_holdout.json','configs/research_controls.json'}
        manifest=read(root/'cases/research_manifest.json')
        for item in manifest['history']:
            if sha(item['path'])!=item['sha256']:raise ValueError('Historical inputs changed since preparation')
        record=dict(protocol='delegation-research-v2',created_at=utc(),human_reviewed=False,review_authority='ai_self_review',case_checks=checks,parent=status,parent_case_file=str(parent/pcfg['case_file']),parent_case_sha256=sha(parent/pcfg['case_file']),blocked_public_hashes=sorted(blocked),files_sha256={p:sha(root/p) for p in sorted(files)},source_code_sha256=code_hashes(root),planned_router_rows={e:len(jobs(root,config,e)) for e in config['experiments']})
        save(root/FREEZE,record)
        return record

def require_frozen(root):
    root=Path(root);config=read(root/CONFIG)
    if not (root/FREEZE).exists():raise ValueError('Not frozen: run freeze after parent completion')
    frozen=read(root/FREEZE);status=parent_state(root,config)
    if not status['ready']:raise ValueError(status['reason'])
    if status['source_sha256']!=frozen['parent']['source_sha256']:raise ValueError('Parent results changed after freeze')
    if sha(frozen['parent_case_file'])!=frozen['parent_case_sha256']:raise ValueError('Parent input snapshot changed')
    if code_hashes(root)!=frozen['source_code_sha256']:raise ValueError('Research code changed after freeze; use a new version')
    for p,digest in frozen['files_sha256'].items():
        if sha(root/p)!=digest:raise ValueError('Frozen artifact changed: '+p)
    return config,frozen

def validate_holdout(root,config,exploratory):
    root=Path(root);suite,frozen=require_frozen(root)
    if not exploratory:raise ValueError('AI self-reviewed experiments must be exploratory')
    if config not in [read(root/'configs/research_holdout.json'),read(root/'configs/research_controls.json')]:raise ValueError('Use the unchanged holdout or separate control configuration')
    snapshots={}
    for e in suite['experiments']:
        path=root/'results/research'/e/'runs.jsonl';data=rows(path);expected={key(j) for j in jobs(root,suite,e)}
        actual=[row_key(r) for r in data]
        if set(actual)!=expected or len(actual)!=len(expected):raise ValueError('Complete R1-R3 once before holdout: '+e)
        if any(r.get('freeze_sha256')!=sha(root/FREEZE) for r in data):raise ValueError('Stage protocol identity differs: '+e)
        snapshots[e]=sha(path)
    path=root/'results/research/holdout_access.json'
    if path.exists():
        if read(path)['stage_sha256']!=snapshots:raise ValueError('Development results changed after holdout access')
    else:save(path,dict(accessed_at=utc(),stage_sha256=snapshots,arms_fixed_in_advance=['ablation-none','ablation-both'],human_reviewed=False))

def plan(root):
    root=Path(root);config=read(root/CONFIG)
    counts={e:dict(cases=len(read(root/p)),router_only_outcomes=len(jobs(root,config,e))) for e,p in config['experiments'].items()}
    return dict(protocol='delegation-research-v2',stages=counts,router_only_total=sum(v['router_only_outcomes'] for v in counts.values()),holdout_pipeline_outcomes=680,boolean_control_pipeline_outcomes=40,offline_faults_model_calls=0,primary_budget=dict(router_only_openai_calls=1320,router_only_local_calls=1320,holdout_max_openai_logical_calls=1700,holdout_local_router_calls=340,primary_max_logical_calls=4680,primary_max_openai_http_requests_including_retries=18120),router_models=[p['router_model']['model'] for p in read(root/config['profile_file'])['models']],fixed_executor_validator='gpt-6-luna',parent=parent_state(root,config),frozen=(root/FREEZE).exists(),human_reviewed=False,new_model_calls_made_by_plan=0,budget_note='Outcome counts differ from API calls. Tool path uses one router call; fallback uses router+executor+validator. Max 5 transport retries per external call. Boolean controls excluded from primary budget. No monetary estimate assumed.')
