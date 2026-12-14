#!/usr/bin/env python3
"""Separate Groq paper study: default plan; final execution requires signed freeze."""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.backend import SharedBackend
from src.evaluation import load_config,evaluate
from src.improvement import study_plan,run_study,validate_execution
from src.paper_final import freeze

CANDIDATE='configs/paper_final_groq_candidate.yaml'
FROZEN='configs/paper_final_groq_frozen.yaml'
DEVELOPMENT='configs/paper_final_groq_development.yaml'


def preflight(config):
    """Read-only model metadata requests, not inference or final inputs."""
    path=ROOT/config['environment_file']
    if path.exists():raise FileExistsError('Preflight report exists; preserve it and use a new report/protocol for changes')
    backend=SharedBackend()
    try:remote=backend.check_groq_model({'model':'openai/gpt-oss-120b','base_url':'https://api.groq.com/openai/v1'})
    finally:backend.close()
    with urlopen('http://127.0.0.1:11434/api/tags',timeout=10) as response:tags=json.load(response)
    with urlopen('http://127.0.0.1:11434/api/version',timeout=10) as response:version=json.load(response)
    local=next((m for m in tags.get('models',[]) if m.get('name')=='qwen2.5:3b' or m.get('model')=='qwen2.5:3b'),None)
    if remote.get('id')!='openai/gpt-oss-120b' or remote.get('active') is False:raise ValueError('Requested Groq model not available; no fallback')
    if not local or not local.get('digest'):raise ValueError('Install/load the selected qwen2.5:3b model before preflight')
    report=dict(checked_at=datetime.now(timezone.utc).isoformat(),groq_model_id=remote['id'],groq_model_metadata=remote,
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
    parser.add_argument('action',nargs='?',default='plan',choices=['plan','check','preflight','smoke','smoke-resume','freeze','run','resume','status','analyze'])
    parser.add_argument('--max-jobs',type=int)
    args=parser.parse_args()
    if args.max_jobs is not None and args.max_jobs<1:parser.error('--max-jobs must be positive')
    if args.action not in ('plan','check','status','analyze'):
        parser.exit(2,'Groq is reference-only. Use scripts/run_paper_final_openai.sh for the active OpenAI study.\n')
    if args.action in ('plan','check'):
        print(json.dumps(dict(provider='groq',status='reference_only',ready_for_final_execution=False,real_model_calls=0,active_script='scripts/run_paper_final_openai.sh'),indent=2));return
    try:
        path=DEVELOPMENT if args.action in ('smoke','smoke-resume') else FROZEN if (ROOT/FROZEN).exists() else CANDIDATE
        config=load_config(ROOT/path)
        if args.action=='preflight':print('Saved:',preflight(config));return
        if args.action=='freeze':
            subprocess.run([sys.executable,str(ROOT/'scripts/prepare_paper_final.py')],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
            print('Frozen configuration:',freeze(ROOT,CANDIDATE));return
        if args.action in ('check','plan'):
            if args.action=='check':subprocess.run([sys.executable,str(ROOT/'scripts/prepare_paper_final.py')],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
            plan=study_plan(ROOT,config)
            ready=True;reason=None
            try:validate_execution(ROOT,config,plan)
            except (ValueError,FileNotFoundError) as exc:ready=False;reason=str(exc)
            print(json.dumps(dict(study_id=plan['study_id'],cases=len(plan['cases']),jobs=len(plan['jobs']),dataset_status=config['dataset_status'],ready_for_final_execution=ready,credentials_and_live_model_checked=False,readiness_reason=reason,real_model_calls=0,budget=plan['budget']),ensure_ascii=False,indent=2));return
        if args.action in ('run','resume','smoke','smoke-resume'):
            is_smoke=args.action in ('smoke','smoke-resume')
            if not is_smoke and path!=FROZEN:raise ValueError('Final run is blocked: complete genuine human review, preflight and freeze first')
            out,n=run_study(ROOT,config,smoke=is_smoke,resume=args.action in ('resume','smoke-resume'),max_jobs=args.max_jobs)
            print('Saved:',out,'new pipeline outcomes:',n);return
        out=ROOT/config['output_root']/config['study_id']
        if args.action=='status':
            raw=out/'runs.jsonl';rows=[json.loads(l) for l in raw.open()] if raw.exists() else []
            latest={(r['run_id'],r['model_id'],r['case_id'],r['repeat_id']):r for r in rows}
            print(json.dumps(dict(study_id=config['study_id'],saved_rows=len(rows),unique_results=len(latest),skipped=sum(r.get('not_executed_due_to_provider_rejection') is True for r in latest.values()),correct=sum(r['oracle_correct'] is True for r in latest.values()),pending_expected=5400-len(latest)),ensure_ascii=False,indent=2));return
        if args.action=='analyze':
            analysis=load_config(out/'evaluation_config.json')
            # New IDs preserve previous analyses on repeated user invocations.
            analysis['analysis_id']=config['study_id']+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
            print('Saved:',evaluate(ROOT,analysis));return
    except (ValueError,RuntimeError,OSError,subprocess.CalledProcessError) as exc:
        parser.exit(2,f'Cannot proceed: {exc}\n')


if __name__=='__main__':main()
