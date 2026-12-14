#!/usr/bin/env python3
"""OpenAI paper study; Groq is retained for reference only: default plan; final execution requires signed freeze."""
from __future__ import annotations
import argparse
import os
from urllib.error import HTTPError
from datetime import datetime,timezone
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from urllib.request import Request,urlopen
from urllib.parse import quote

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.openai_backend import http_error
from src.evaluation import load_config,evaluate
from src.improvement import study_plan,run_study,validate_execution
from src.paper_final import freeze

CANDIDATE='configs/paper_final_openai_candidate.yaml'
FROZEN='configs/paper_final_openai_frozen.yaml'
DEVELOPMENT='configs/paper_final_openai_development.yaml'
SELF_REVIEW='configs/paper_self_review_openai_frozen.yaml'


def preflight(config):
    """Read-only model metadata requests, not inference or final inputs."""
    path=ROOT/config['environment_file']
    if path.exists():raise FileExistsError('Preflight report exists; preserve it and use a new report/protocol for changes')
    key=os.environ.get('OPENAI_API_KEY','').strip()
    if not key:raise ValueError('OPENAI_API_KEY is required in the launching terminal')
    request=Request('https://api.openai.com/v1/models/'+quote('gpt-6-luna',safe=''),headers={'Authorization':'Bearer '+key,'Accept':'application/json'},method='GET')
    try:
        with urlopen(request,timeout=30) as response:remote=json.load(response)
    except HTTPError as error:raise http_error(error) from None
    with urlopen('http://127.0.0.1:11434/api/tags',timeout=10) as response:tags=json.load(response)
    with urlopen('http://127.0.0.1:11434/api/version',timeout=10) as response:version=json.load(response)
    local=next((m for m in tags.get('models',[]) if m.get('name')=='qwen2.5:3b' or m.get('model')=='qwen2.5:3b'),None)
    if remote.get('id')!='gpt-6-luna' or remote.get('active') is False:raise ValueError('Requested OpenAI model not available; no fallback')
    if not local or not local.get('digest'):raise ValueError('Install/load the selected qwen2.5:3b model before preflight')
    report=dict(checked_at=datetime.now(timezone.utc).isoformat(),openai_model_id=remote['id'],openai_model_metadata=remote,
                ollama_model_digest=local['digest'],ollama_model_metadata=local,ollama_version=version,
                host=dict(python=platform.python_version(),platform=platform.platform(),processor=platform.processor()),
                note='Metadata GETs only; no completion requests. Actual hardware/memory/context/concurrency must be documented in the operator log.')
    memory=Path('/proc/meminfo');cpu=Path('/proc/cpuinfo')
    report['host']['memory_summary']=[line for line in memory.read_text().splitlines() if line.startswith(('MemTotal:','MemAvailable:','SwapTotal:','SwapFree:'))] if memory.exists() else None
    report['host']['cpu_models']=sorted({line.split(':',1)[1].strip() for line in cpu.read_text().splitlines() if line.startswith('model name')}) if cpu.exists() else None
    gpu=shutil.which('nvidia-smi')
    report['host']['gpu_metadata']=None
    if gpu:
        result=subprocess.run([gpu,'--query-gpu=name,memory.total,driver_version','--format=csv,noheader'],capture_output=True,text=True,timeout=10)
        if result.returncode==0:report['host']['gpu_metadata']=result.stdout.strip()
    report['execution_controls']=dict(client_pipeline_concurrency=1,ollama_requested_num_ctx=4096,ollama_requested_seed=42,other_workloads_observed=None,server_parallelism_observed=None)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x') as f:json.dump(report,f,ensure_ascii=False,indent=2);f.write('\n')
    return str(path.relative_to(ROOT))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',nargs='?',default='plan',choices=['plan','check','preflight','smoke','smoke-resume','self-review','freeze','run','resume','status','analyze'])
    parser.add_argument('--max-jobs',type=int)
    args=parser.parse_args()
    if args.max_jobs is not None and args.max_jobs<1:parser.error('--max-jobs must be positive')
    try:
        if args.action=='self-review':
            from src.paper_self_review import prepare
            print('AI self-review configuration:',prepare(ROOT));return
        path=DEVELOPMENT if args.action in ('smoke','smoke-resume') else SELF_REVIEW if (ROOT/SELF_REVIEW).exists() else FROZEN if (ROOT/FROZEN).exists() else CANDIDATE
        config=load_config(ROOT/path)
        exploratory=config.get('data_use')=='ai_self_reviewed_exploratory'
        if args.action=='preflight':print('Saved:',preflight(config));return
        if args.action=='freeze':
            if exploratory:
                plan=study_plan(ROOT,config,exploratory=True)
                validate_execution(ROOT,config,plan,exploratory=True)
                print('Verified AI self-review freeze:',config['freeze_file'],'mode=exploratory; human_reviewed=False');return
            subprocess.run([sys.executable,str(ROOT/'scripts/prepare_paper_final_openai.py')],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
            print('Frozen configuration:',freeze(ROOT,CANDIDATE));return
        if args.action in ('check','plan'):
            if args.action=='check':subprocess.run([sys.executable,str(ROOT/'scripts/prepare_paper_final_openai.py')],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
            plan=study_plan(ROOT,config,exploratory=exploratory)
            ready=True;reason=None
            try:validate_execution(ROOT,config,plan,exploratory=exploratory)
            except (ValueError,FileNotFoundError) as exc:ready=False;reason=str(exc)
            print(json.dumps(dict(study_id=plan['study_id'],cases=len(plan['cases']),jobs=len(plan['jobs']),dataset_status=config['dataset_status'],evaluation_use=plan['evaluation_use'],review_authority=config.get('review_authority'),human_reviewed=config.get('dataset_status')=='reviewed_frozen_unseen',ready_for_final_execution=ready,credentials_and_live_model_checked=False,readiness_reason=reason,real_model_calls=0,budget=plan['budget']),ensure_ascii=False,indent=2));return
        if args.action in ('run','resume','smoke','smoke-resume'):
            is_smoke=args.action in ('smoke','smoke-resume')
            if not is_smoke and path not in (FROZEN,SELF_REVIEW):raise ValueError('Run is blocked: complete human review/freeze, or explicitly request self-review for an AI-reviewed exploratory study')
            out,n=run_study(ROOT,config,smoke=is_smoke,resume=args.action in ('resume','smoke-resume'),max_jobs=args.max_jobs,exploratory=exploratory)
            print('Saved:',out,'new pipeline outcomes:',n);return
        study_id=study_plan(ROOT,config,exploratory=exploratory)['study_id']
        out=ROOT/config['output_root']/study_id
        if args.action=='status':
            raw=out/'runs.jsonl';rows=[json.loads(l) for l in raw.open()] if raw.exists() else []
            latest={(r['run_id'],r['model_id'],r['case_id'],r['repeat_id']):r for r in rows}
            print(json.dumps(dict(study_id=study_id,evaluation_use='exploratory' if exploratory else 'confirmatory',saved_rows=len(rows),unique_results=len(latest),skipped=sum(r.get('not_executed_due_to_provider_rejection') is True for r in latest.values()),correct=sum(r['oracle_correct'] is True for r in latest.values()),pending_expected=5400-len(latest)),ensure_ascii=False,indent=2));return
        if args.action=='analyze':
            analysis=load_config(out/'evaluation_config.json')
            # New IDs preserve previous analyses on repeated user invocations.
            analysis['analysis_id']=study_id+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
            print('Saved:',evaluate(ROOT,analysis));return
    except (ValueError,RuntimeError,OSError,subprocess.CalledProcessError) as exc:
        parser.exit(2,f'Cannot proceed: {exc}\n')


if __name__=='__main__':main()
