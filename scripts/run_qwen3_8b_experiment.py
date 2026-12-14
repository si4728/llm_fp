#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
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
    'A':'config/qwen3_8b_group_a_llm_only.json',
    'B':'config/qwen3_8b_group_b_tool_hybrid.json',
    'C':'config/qwen3_8b_group_c_multi_llm.json',
    'D':'config/qwen3_8b_group_d_adaptive.json',
}


def model_specs(model):
    yield model
    for key in ('router_model','executor_model','validator_model'):
        value=model.get(key)
        if isinstance(value,dict):
            yield value


def main():
    parser=argparse.ArgumentParser(description='Run Qwen3-8B Q4_K_M GGUF experiments.')
    parser.add_argument('--groups',nargs='+',choices=list(CONFIGS),default=list(CONFIGS))
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--smoke',action='store_true')
    parser.add_argument('--repeats',type=int)
    parser.add_argument('--run-suffix')
    parser.add_argument('--case-file',help='Override the case file for held-out evaluation.')
    parser.add_argument('--case',dest='case_filter',action='append')
    args=parser.parse_args()
    if args.repeats is not None and args.repeats<1:
        parser.error('--repeats must be positive')

    configs={};plans=[]
    for group in args.groups:
        config=json.loads((ROOT/CONFIGS[group]).read_text(encoding='utf-8'))
        if args.case_file:
            config['case_file']=args.case_file
            config['run_id']+='-'+Path(args.case_file).stem
        if args.repeats is not None:config['repeats']=args.repeats
        if args.smoke:
            config['repeats']=1
            config['run_id']+='-smoke'
        if args.run_suffix:config['run_id']+='-'+args.run_suffix
        if args.case_filter:config['case_filter']=args.case_filter
        cases=load_cases(ROOT/config['case_file'])
        if args.case_filter:cases=[c for c in cases if c['case_id'] in args.case_filter]
        for model in config['models']:
            for spec in model_specs(model):
                if spec.get('provider')=='llama_cpp':
                    path=Path(spec['model_path'])
                    if not path.is_file():
                        raise FileNotFoundError(f'GGUF model not found: {path}')
        plans.append({'group':group,'mode':config['execution_mode'],'run_id':config['run_id'],'profiles':[m['model'] for m in config['models']],'cases':len(cases),'repeats':config['repeats'],'total_runs':len(cases)*config['repeats']*len(config['models'])})
        configs[group]=config

    print(json.dumps({'plans':plans},ensure_ascii=False,indent=2))
    if not args.execute:
        print('Dry run only. Add --execute to load the 5GB GGUF and run.')
        return 0

    backend=SharedBackend();results={}
    try:
        for group in args.groups:
            config=configs[group];runtime=dict(config)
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
