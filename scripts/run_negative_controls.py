#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))

from src.hybrid_validator import perturb_value,validate_tool_result


def main():
    parser=argparse.ArgumentParser(description='Generate and validate deliberately incorrect candidate outputs.')
    parser.add_argument('--input',default='results/raw/hybrid-main-001.jsonl')
    parser.add_argument('--output',default='results/raw/hybrid-main-001-negative-controls.jsonl')
    args=parser.parse_args()
    input_path=ROOT/args.input if not Path(args.input).is_absolute() else Path(args.input)
    output_path=ROOT/args.output if not Path(args.output).is_absolute() else Path(args.output)
    records=[json.loads(line) for line in input_path.read_text(encoding='utf-8').splitlines() if line.strip()]
    controls=[]
    for record in records:
        route=record['planner_parsed']
        original=record['executor_parsed']['result']
        candidate={'result':perturb_value(original),'status':'success'}
        validation=validate_tool_result(route,candidate)
        controls.append({
            'source_run_id':record['run_id'],'run_id':record['run_id']+'-negative-controls',
            'model_id':record['model_id'],'case_id':record['case_id'],'repeat_id':record['repeat_id'],
            'control_type':'perturbed_candidate','original_result':original,'candidate_result':candidate['result'],
            'validator_expected':validation['expected'],'validator_decision':validation['decision'],
            'validator_reason':validation['reason'],'oracle_correct':False,
        })
    output_path.parent.mkdir(parents=True,exist_ok=True)
    output_path.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in controls),encoding='utf-8')
    rejected=sum(r['validator_decision']=='invalid' for r in controls)
    report={'controls':len(controls),'rejected':rejected,'false_approvals':len(controls)-rejected,'rejection_rate':rejected/len(controls) if controls else 0.0,'passed':bool(controls) and rejected==len(controls),'output':str(output_path)}
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['passed'] else 2


if __name__=='__main__':raise SystemExit(main())
