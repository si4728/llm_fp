#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))

from src.analysis import load_jsonl,summarize
from src.backend import SharedBackend
from src.case_loader import load_cases
from src.experiment_loop import ExperimentLoop


CONFIGS={
    'A':'config/gemini_group_a_llm_only.json',
    'B':'config/gemini_group_b_tool_hybrid.json',
    'C':'config/gemini_group_c_multi_llm.json',
    'D':'config/gemini_group_d_adaptive.json',
}


def main():
    parser=argparse.ArgumentParser(description='Run Gemini 3.5 Flash-Lite comparison experiments.')
    parser.add_argument('--groups',nargs='+',choices=list(CONFIGS),default=list(CONFIGS))
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--smoke',action='store_true')
    parser.add_argument('--repeats',type=int)
    parser.add_argument('--run-suffix')
    parser.add_argument('--case-file',help='Override the case file for held-out evaluation.')
    parser.add_argument('--case',dest='case_filter',action='append',help='Run only this case ID; may be repeated.')
    args=parser.parse_args()
    if args.repeats is not None and args.repeats<1:
        parser.error('--repeats must be positive')

    configs={}
    plans=[]
    for group in args.groups:
        config=json.loads((ROOT/CONFIGS[group]).read_text(encoding='utf-8'))
        if args.case_file:
            config['case_file']=args.case_file
            config['run_id']+='-'+Path(args.case_file).stem
        if args.repeats is not None:
            config['repeats']=args.repeats
        if args.smoke:
            config['repeats']=1
            config['run_id']+='-smoke'
        if args.run_suffix:
            config['run_id']+='-'+args.run_suffix
        if args.case_filter:
            config['case_filter']=args.case_filter
        cases=load_cases(ROOT/config['case_file'])
        if args.case_filter:
            cases=[case for case in cases if case['case_id'] in args.case_filter]
        plans.append({
            'group':group,
            'mode':config['execution_mode'],
            'run_id':config['run_id'],
            'profiles':[model['model'] for model in config['models']],
            'cases':len(cases),
            'repeats':config['repeats'],
            'total_runs':len(cases)*config['repeats']*len(config['models']),
        })
        configs[group]=config

    print(json.dumps({'plans':plans},ensure_ascii=False,indent=2))
    if not args.execute:
        print('Dry run only. Set GOOGLE_API_KEY or GEMINI_API_KEY and add --execute.')
        return 0
    if not (os.environ.get('GOOGLE_API_KEY') or os.environ.get('GEMINI_API_KEY')):
        print('BLOCKED: set GOOGLE_API_KEY or GEMINI_API_KEY without placing the key in a config file.')
        return 2

    backend=SharedBackend()
    results={}
    try:
        checked=set()
        for config in configs.values():
            for model in config['models']:
                candidates=[model,model.get('router_model',{}),model.get('executor_model',{}),model.get('validator_model',{})]
                for candidate in candidates:
                    if candidate.get('provider')!='gemini':
                        continue
                    identity=(candidate.get('base_url'),candidate.get('model'))
                    if identity in checked:
                        continue
                    info=backend.check_gemini_model(candidate)
                    print(json.dumps({'gemini_preflight':'ok','model':info.get('id',candidate.get('model'))},ensure_ascii=False))
                    checked.add(identity)
        for group in args.groups:
            config=configs[group]
            runtime=dict(config)
            runtime['case_file']=str(ROOT/config['case_file'])
            runtime['raw_dir']=str(ROOT/config.get('raw_dir','results/raw'))
            saved=ExperimentLoop(backend,runtime).run()
            results[group]=summarize(load_jsonl(saved),config.get('quality_thresholds'))
    finally:
        backend.close()
    print(json.dumps({'results':results},ensure_ascii=False,indent=2))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
