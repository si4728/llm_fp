"""Freeze next-trial inputs only after the active parent experiment is complete."""
from __future__ import annotations
import fcntl
import hashlib
import json
from pathlib import Path


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def parent_state(root,config):
    parent=(Path(root)/config['parent_root']).resolve()
    source=json.loads((parent/config['parent_study_config']).read_text())
    directory=parent/source['output_root']/(source['study_id']+'-exploratory')
    lock=directory/'.execution.lock';held=False
    if lock.exists():
        with lock.open('r') as f:
            try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);fcntl.flock(f,fcntl.LOCK_UN)
            except BlockingIOError:held=True
    if held:return {'ready':False,'reason':'Parent experiment is still running; no concurrent next-trial calls','source_file':str(directory/'runs.jsonl')}
    raw=directory/'runs.jsonl'
    if not raw.exists():return {'ready':False,'reason':'Parent results are not present','source_file':str(raw)}
    data=raw.read_bytes();latest={}
    for line in data.decode('utf-8').splitlines():
        row=json.loads(line);latest[tuple(row[k] for k in ('run_id','model_id','case_id','repeat_id'))]=row
    n=len(latest);expected=config['parent_expected_results']
    return {'ready':n==expected,'reason':None if n==expected else 'Parent results incomplete','source_file':str(raw),'saved_unique':n,'expected':expected,'source_sha256':hashlib.sha256(data).hexdigest()}


def prepare(root):
    root=Path(root);candidate='configs/router_trial.yaml';config=json.loads((root/candidate).read_text())
    status=parent_state(root,config)
    if not status['ready']:raise ValueError(status['reason'])
    output=root/'configs/router_trial_frozen.yaml';manifest=root/'configs/router_trial_freeze.json'
    if output.exists() or manifest.exists():raise FileExistsError('Next-trial freeze already exists; use check/run/resume or a new version')
    config['rejection_sources']=[{'path':status['source_file'],'sha256':status['source_sha256']}]
    parent=(root/config['parent_root']).resolve()
    parent_config=json.loads((parent/config['parent_study_config']).read_text())
    environment=(parent/parent_config['environment_file']).read_bytes()
    environment_path=root/config['environment_file'];environment_path.parent.mkdir(parents=True,exist_ok=True)
    environment_path.write_bytes(environment)
    from src.improvement import study_plan
    plan=study_plan(root,config,exploratory=True)
    (root/'configs/router_trial_frozen.yaml').write_text(json.dumps(config,ensure_ascii=False,indent=2)+'\n')
    code={str(p.relative_to(root)):sha(p) for folder in ('src','scripts') for p in (root/folder).glob('*.py')}
    files=[candidate,'configs/router_trial_frozen.yaml',config['case_file'],config['environment_file'],'cases/delegation_evaluation_v1.json','cases/router_wording_probe.json','configs/router_trial_smoke.yaml']+config['condition_configs']
    record={'parent':status,'source_code_sha256':code,'files_sha256':{p:sha(root/p) for p in files},'jobs':len(plan['jobs']),'human_reviewed':False,'evaluation_use':'exploratory'}
    manifest.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n')
    return 'configs/router_trial_frozen.yaml'


def require_frozen(root):
    root=Path(root);candidate=json.loads((root/'configs/router_trial.yaml').read_text())
    status=parent_state(root,candidate)
    if not status['ready']:raise ValueError(status['reason'])
    if not (root/'configs/router_trial_frozen.yaml').exists():raise ValueError('Next trial is not frozen; run prepare after the parent experiment completes')
    config=json.loads((root/'configs/router_trial_frozen.yaml').read_text())
    frozen=json.loads((root/'configs/router_trial_freeze.json').read_text())
    if status['source_sha256']!=frozen['parent']['source_sha256']:raise ValueError('Parent results changed after freeze')
    for path,digest in frozen['files_sha256'].items():
        if sha(root/path)!=digest:raise ValueError('Next-trial artifact changed: '+path)
    code={str(p.relative_to(root)):sha(p) for folder in ('src','scripts') for p in (root/folder).glob('*.py')}
    if code!=frozen['source_code_sha256']:raise ValueError('Next-trial code changed after freeze')
    return config


def validate_next_execution(root,config,smoke=False,exploratory=False):
    if not exploratory:raise ValueError('Router trial is development/exploratory only')
    frozen=require_frozen(root)
    expected=json.loads((Path(root)/'configs/router_trial_smoke.yaml').read_text()) if smoke else frozen
    if config!=expected:raise ValueError('Use the unchanged frozen router-trial configuration')
