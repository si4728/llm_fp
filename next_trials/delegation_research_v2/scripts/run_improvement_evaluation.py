#!/usr/bin/env python3
"""Explicitly opt in to local/OpenAI format-repair studies; default is dry-run."""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.evaluation import load_config
from src.improvement import study_plan,run_study,validate_execution


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',default='configs/improvement.yaml')
    parser.add_argument('--dry-run',action='store_true')
    parser.add_argument('--smoke',action='store_true',help='ONE development case per condition; real calls only with --execute or --resume')
    parser.add_argument('--exploratory',action='store_true',help='Allow a full exploratory run without asserting human review; separate study/run IDs')
    action=parser.add_mutually_exclusive_group()
    action.add_argument('--execute',action='store_true')
    action.add_argument('--resume',action='store_true')
    parser.add_argument('--max-jobs',type=int,help='Bound real execution for one invocation')
    args=parser.parse_args()
    if args.dry_run and (args.execute or args.resume):parser.error('dry-run cannot execute')
    if args.max_jobs is not None and args.max_jobs<1:parser.error('max-jobs must be positive')
    try:
        config=load_config(ROOT/args.config)
        plan=study_plan(ROOT,config,args.smoke,args.exploratory)
        if args.execute or args.resume:
            validate_execution(ROOT,config,plan,args.smoke,args.exploratory)
    except (ValueError,FileNotFoundError) as exc:
        parser.exit(2,f'Cannot start: {exc}\n')
    print(json.dumps({k:v for k,v in plan.items() if k not in ('jobs','cases')},ensure_ascii=False,indent=2))
    if args.dry_run or not(args.execute or args.resume):
        print('Dry run: no model calls. Real smoke requires --smoke --execute. Full exploratory run uses --exploratory --execute; confirmatory run requires reviewed unseen data.')
        return
    try:
        out,count=run_study(ROOT,config,args.smoke,args.resume,args.max_jobs,exploratory=args.exploratory)
    except (ValueError,FileExistsError,RuntimeError) as exc:
        parser.exit(2,f'Cannot start or continue: {exc}\n')
    print('Saved:',out,'new attempts:',count)


if __name__=='__main__':main()
