#!/usr/bin/env python3
"""Default plan is offline; only run-* actions create model requests."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.research_protocol import plan,prepare,require_frozen,read,rows,jobs,CONFIG

def main():
    actions=['plan','freeze','check','status','run-r1','run-r2','run-r3','run-holdout','run-controls','faults','analyze','analyze-holdout','analyze-controls']
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',nargs='?',default='plan',choices=actions)
    args=parser.parse_args()
    try:
        if args.action=='plan':print(json.dumps(plan(ROOT),ensure_ascii=False,indent=2));return
        if args.action=='freeze':print(json.dumps(prepare(ROOT),ensure_ascii=False,indent=2));return
        if args.action=='check':
            require_frozen(ROOT);print('Frozen code, inputs, parent results verified; no model calls');return
        if args.action=='status':
            cfg=read(ROOT/CONFIG);status={e:dict(saved=len(rows(ROOT/'results/research'/e/'runs.jsonl')),planned=len(jobs(ROOT,cfg,e))) for e in cfg['experiments']}
            for name in ('holdout','controls'):
                c=read(ROOT/'configs'/f'research_{name}.json');data=rows(ROOT/c['output_root']/(c['study_id']+'-exploratory')/'runs.jsonl')
                status[name]=dict(saved=len(data),planned=40 if name=='controls' else 680)
            print(json.dumps(status,ensure_ascii=False,indent=2));return
        if args.action.startswith('run-r'):
            from src.research_runner import run
            out,n=run(ROOT,args.action.removeprefix('run-'));print('Saved:',out,'new outcomes:',n);return
        if args.action in ('run-holdout','run-controls'):
            from src.improvement import run_study
            name=args.action.removeprefix('run-');cfg=read(ROOT/'configs'/f'research_{name}.json')
            out,n=run_study(ROOT,cfg,resume=True,exploratory=True);print('Saved:',out,'new outcomes:',n);return
        if args.action=='faults':
            from src.research_faults import run_faults
            report=run_faults(ROOT);print(json.dumps({'model_calls':0,'summary':report['summary'],'output':'results/research/r5_faults/report.md'},ensure_ascii=False,indent=2));return
        if args.action=='analyze':
            from src.research_analysis import analyze
            print('Saved:',analyze(ROOT));return
        from src.evaluation import evaluate
        name=args.action.removeprefix('analyze-');cfg=read(ROOT/'configs'/f'research_{name}.json');out=ROOT/cfg['output_root']/(cfg['study_id']+'-exploratory')
        analysis=read(out/'evaluation_config.json');analysis['analysis_id']=out.name+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        print('Saved:',evaluate(ROOT,analysis))
    except (ValueError,RuntimeError,OSError) as error:parser.exit(2,str(error)+'\n')

if __name__=='__main__':main()
