#!/usr/bin/env python3
"""D-only next trial; default is a dry-run and never touches the parent code."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.evaluation import evaluate,load_config
from src.improvement import study_plan,run_study
from src.trial_guard import parent_state,prepare,require_frozen


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',nargs='?',default='plan',choices=['plan','prepare','check','run','resume','smoke','status','analyze','probe-plan','probe'])
    args=parser.parse_args();candidate=load_config(ROOT/'configs/router_trial.yaml')
    try:
        if args.action=='prepare':print('Frozen:',prepare(ROOT));return
        if args.action in ('plan','check'):
            config=require_frozen(ROOT) if (ROOT/'configs/router_trial_frozen.yaml').exists() else candidate
            plan=study_plan(ROOT,config,exploratory=True)
            print(json.dumps({'study_id':plan['study_id'],'pipeline_results':len(plan['jobs']),'groups':['D'],'versions':config['versions'],'parent':parent_state(ROOT,candidate),'ready_for_model_calls':(ROOT/'configs/router_trial_frozen.yaml').exists(),'model_calls_made':0},ensure_ascii=False,indent=2));return
        if args.action=='probe-plan':
            data=load_config(ROOT/'cases/router_wording_probe.json')
            print(json.dumps({'scope':'local Qwen Router only','planned_calls':len(data['pairs'])*len(data['policies'])*len(data['wordings'])*data['repeats'],'model_calls_made':0,'parent':parent_state(ROOT,candidate)},ensure_ascii=False,indent=2));return
        if args.action in ('run','resume','smoke','probe'):
            config=require_frozen(ROOT)
            if args.action=='probe':
                from scripts.run_router_wording_probe import run_probe
                print('Saved:',run_probe(ROOT));return
            smoke=args.action=='smoke'
            if smoke:config=load_config(ROOT/'configs/router_trial_smoke.yaml')
            out,n=run_study(ROOT,config,smoke=smoke,resume=args.action=='resume',exploratory=True)
            print('Saved:',out,'new outcomes:',n);return
        out=ROOT/candidate['output_root']/(candidate['study_id']+'-exploratory')
        if args.action=='status':
            raw=out/'runs.jsonl';rows=[json.loads(l) for l in raw.read_text().splitlines()] if raw.exists() else []
            keys={tuple(r[k] for k in ('run_id','model_id','case_id','repeat_id')) for r in rows}
            print(json.dumps({'stored_rows':len(rows),'unique_keys':len(keys),'expected':1800},ensure_ascii=False));return
        analysis=load_config(out/'evaluation_config.json');analysis['analysis_id']=out.name+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        print('Saved:',evaluate(ROOT,analysis))
    except (ValueError,RuntimeError,OSError) as error:parser.exit(2,str(error)+'\n')


if __name__=='__main__':main()
