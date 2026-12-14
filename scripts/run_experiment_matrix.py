#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))

from src.analysis import load_jsonl,summarize
from src.backend import SharedBackend
from src.case_loader import load_cases
from src.experiment_loop import ExperimentLoop


CONFIGS={
    'A':'config/group_a_llm_only.json',
    'B':'config/group_b_tool_hybrid.json',
    'C':'config/group_c_multi_llm.json',
    'D':'config/group_d_adaptive.json',
}


def model_roles(config):
    roles=[]
    for profile in config['models']:
        if config['execution_mode'] in ('multi_llm','adaptive'):
            roles.extend([profile['router_model'],profile['executor_model'],profile.get('validator_model',profile['router_model'])])
        else:roles.append(profile)
    return roles


def apply_secondary_model(config,secondary):
    if not secondary:return config
    config=json.loads(json.dumps(config))
    safe=''.join(ch if ch.isalnum() else '-' for ch in secondary).strip('-')
    config['run_id']=config['run_id']+'-'+safe
    mode=config['execution_mode']
    if mode in ('llm_only','hybrid'):
        primary=config['models'][0]
        second={**primary,'model':secondary}
        config['models']=[primary,second]
    else:
        template=config['models'][0]
        primary=template['router_model']['model']
        base=template['router_model']
        secondary_spec={**base,'model':secondary}
        forward={**template,'model':primary+'__to__'+secondary,'executor_model':secondary_spec}
        reverse={**template,'model':secondary+'__to__'+primary,'router_model':secondary_spec,'executor_model':base,'validator_model':secondary_spec}
        config['models']=[forward,reverse]
    return config


def installed_ollama_models(config):
    installed={}
    for role in model_roles(config):
        if role.get('provider','ollama')!='ollama':continue
        base=role.get('base_url','http://127.0.0.1:11434').rstrip('/')
        if base in installed:continue
        try:
            with urlopen(base+'/api/tags',timeout=5) as response:
                installed[base]={m.get('name') for m in json.load(response).get('models',[])}
        except Exception as exc:
            installed[base]=exc
    return installed


def validate(group,config):
    errors=[]
    roles=model_roles(config)
    names=[role['model'] for role in roles]
    if any('REPLACE_WITH' in name for name in names):errors.append('second model ID is not configured')
    if config.get('distinct_models_required'):
        for profile in config['models']:
            if profile['router_model']['model']==profile['executor_model']['model']:
                errors.append('router and executor models must be different')
    cases=load_cases(ROOT/config['case_file'])
    total=len(cases)*int(config['repeats'])*len(config['models'])
    return {'group':group,'mode':config['execution_mode'],'run_id':config['run_id'],'models':names,'cases':len(cases),'repeats':config['repeats'],'total_runs':total,'ready':not errors,'errors':errors}


def main():
    parser=argparse.ArgumentParser(description='Validate or run experimental groups A-D.')
    parser.add_argument('--groups',nargs='+',choices=list(CONFIGS),default=list(CONFIGS))
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--secondary-model',help='Second installed model ID. Applies two balanced model profiles to every group.')
    parser.add_argument('--only-model',help='Use one Ollama model for A/B instead of the configured default.')
    parser.add_argument('--smoke',action='store_true',help='Run one repeat per case with separate smoke run IDs.')
    parser.add_argument('--case-file',help='Override the case file for every selected group.')
    parser.add_argument('--repeats',type=int,help='Override repeats for every selected group.')
    parser.add_argument('--run-suffix',help='Append a suffix to run IDs to keep targeted experiments separate.')
    args=parser.parse_args()
    if args.only_model and any(group in ('C','D') for group in args.groups):
        parser.error('--only-model is supported only for groups A and B')
    configs={g:apply_secondary_model(json.loads((ROOT/CONFIGS[g]).read_text(encoding='utf-8')),args.secondary_model) for g in args.groups}
    for config in configs.values():
        if args.only_model:
            model={**config['models'][0],'model':args.only_model}
            config['models']=[model]
            safe=''.join(ch if ch.isalnum() else '-' for ch in args.only_model).strip('-')
            config['run_id']+='-'+safe
        if args.case_file:config['case_file']=args.case_file
        if args.repeats is not None:
            if args.repeats<1:parser.error('--repeats must be positive')
            config['repeats']=args.repeats
        if args.run_suffix:config['run_id']+='-'+args.run_suffix
    if args.smoke:
        for config in configs.values():
            config['repeats']=1
            config['run_id']+='-smoke'
    plans=[validate(g,configs[g]) for g in args.groups]
    print(json.dumps({'plans':plans},ensure_ascii=False,indent=2))
    blocked=[p for p in plans if not p['ready']]
    if blocked:
        print('BLOCKED_GROUPS='+','.join(p['group'] for p in blocked))
        return 2 if args.execute else 0
    totals={p['total_runs'] for p in plans}
    if len(totals)!=1:
        print('UNBALANCED_GROUP_TOTALS='+','.join(str(x) for x in sorted(totals)))
        return 2 if args.execute else 0
    if not args.execute:
        print('Dry run only. Add --execute to run the selected groups.')
        return 0
    availability_errors=[]
    for group,config in configs.items():
        installed=installed_ollama_models(config)
        for base,names in installed.items():
            if isinstance(names,Exception):availability_errors.append(f'{group}: cannot query {base}: {names}')
            else:
                required={r['model'] for r in model_roles(config) if r.get('provider','ollama')=='ollama' and r.get('base_url','http://127.0.0.1:11434').rstrip('/')==base}
                missing=required-names
                if missing:availability_errors.append(f'{group}: models not installed at {base}: {sorted(missing)}')
    if availability_errors:
        print(json.dumps({'model_availability_errors':availability_errors},ensure_ascii=False,indent=2))
        return 2
    backend=SharedBackend()
    results={}
    try:
        for group in args.groups:
            config=configs[group]
            runtime=dict(config);runtime['case_file']=str(ROOT/config['case_file']);runtime['raw_dir']=str(ROOT/config.get('raw_dir','results/raw'))
            saved=ExperimentLoop(backend,runtime).run()
            results[group]=summarize(load_jsonl(saved),config.get('quality_thresholds'))
    finally:backend.close()
    print(json.dumps({'results':results},ensure_ascii=False,indent=2))
    if args.smoke:
        passed=all(not item.get('errors') for summary in results.values() for item in summary.values())
        print('EXPERIMENT_MATRIX_SMOKE='+('PASS' if passed else 'FAIL'))
    else:
        passed=True
        for summary in results.values():
            passed=passed and all(item.get('quality_gate',{}).get('passed',False) for item in summary.values())
        print('EXPERIMENT_MATRIX_GATE='+('PASS' if passed else 'FAIL'))
    return 0 if passed else 2


if __name__=='__main__':raise SystemExit(main())
