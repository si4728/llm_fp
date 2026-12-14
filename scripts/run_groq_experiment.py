#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))

from src.analysis import load_jsonl,summarize
from src.backend import GroqQuotaExhausted,SharedBackend
from src.case_loader import load_cases
from src.experiment_loop import ExperimentLoop


CONFIGS={
    'A':'config/groq_group_a_llm_only.json',
    'B':'config/groq_group_b_tool_hybrid.json',
    'C':'config/groq_group_c_multi_llm.json',
    'D':'config/groq_group_d_adaptive.json',
}
DEFAULT_MODEL='openai/gpt-oss-120b'


def model_slug(model: str) -> str:
    return re.sub(r'[^a-z0-9]+','-',model.lower()).strip('-')


def apply_model(config: dict,model: str) -> None:
    old_slug=model_slug(DEFAULT_MODEL)
    new_slug=model_slug(model)
    config['run_id']=config['run_id'].replace(old_slug,new_slug)
    for profile in config['models']:
        if profile.get('provider')=='groq':
            profile['model']=model
        for field in ('router_model','executor_model','validator_model'):
            spec=profile.get(field,{})
            if spec.get('provider')=='groq':
                spec['model']=model
        if '__to__' in profile.get('model',''):
            profile['model']=profile['model'].replace('groq-'+old_slug,'groq-'+new_slug)


def main() -> int:
    parser=argparse.ArgumentParser(description='Run isolated Groq comparison experiments.')
    parser.add_argument('--groups',nargs='+',choices=list(CONFIGS),default=list(CONFIGS))
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--smoke',action='store_true')
    parser.add_argument('--repeats',type=int)
    parser.add_argument('--run-suffix')
    parser.add_argument('--case-file',help='Override the case file for held-out evaluation.')
    parser.add_argument('--case',dest='case_filter',action='append',help='Run only this case ID; may be repeated.')
    parser.add_argument('--model',default=os.environ.get('GROQ_MODEL',DEFAULT_MODEL))
    args=parser.parse_args()
    if args.execute:parser.error('Groq is reference-only; active external experiments use OpenAI. See PAPER_FINAL_RUN_GUIDE.md')
    if args.repeats is not None and args.repeats<1:
        parser.error('--repeats must be positive')

    configs={}
    plans=[]
    for group in args.groups:
        config=json.loads((ROOT/CONFIGS[group]).read_text(encoding='utf-8'))
        apply_model(config,args.model)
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
        if args.case_filter:cases=[case for case in cases if case['case_id'] in args.case_filter]
        plans.append({'group':group,'mode':config['execution_mode'],'run_id':config['run_id'],'profiles':[model['model'] for model in config['models']],'cases':len(cases),'repeats':config['repeats'],'total_runs':len(cases)*config['repeats']*len(config['models'])})
        configs[group]=config

    print(json.dumps({'provider':'groq','model':args.model,'plans':plans},ensure_ascii=False,indent=2))
    if not args.execute:
        print('Historical reference plan only. New Groq execution is disabled; use the OpenAI workflow.')
        return 0
    if not os.environ.get('GROQ_API_KEY'):
        print('BLOCKED: set GROQ_API_KEY without placing the key in a config file.',file=sys.stderr)
        return 2

    backend=SharedBackend()
    results={}
    try:
        checked=set()
        for config in configs.values():
            for profile in config['models']:
                for candidate in (profile,profile.get('router_model',{}),profile.get('executor_model',{}),profile.get('validator_model',{})):
                    if candidate.get('provider')!='groq':continue
                    identity=(candidate.get('base_url'),candidate.get('model'))
                    if identity in checked:continue
                    info=backend.check_groq_model(candidate)
                    print(json.dumps({'groq_preflight':'ok','model':info.get('id',candidate.get('model'))},ensure_ascii=False),flush=True)
                    checked.add(identity)
        for group in args.groups:
            config=configs[group]
            runtime=dict(config)
            runtime['case_file']=str(ROOT/config['case_file'])
            runtime['raw_dir']=str(ROOT/config.get('raw_dir','results/raw'))
            saved=ExperimentLoop(backend,runtime).run()
            results[group]=summarize(load_jsonl(saved),config.get('quality_thresholds'))
    except GroqQuotaExhausted as error:
        print(json.dumps({'stopped':'groq_quota_exhausted','error':str(error)},ensure_ascii=False),file=sys.stderr)
        return 3
    finally:
        backend.close()
    print(json.dumps({'results':results},ensure_ascii=False,indent=2))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
