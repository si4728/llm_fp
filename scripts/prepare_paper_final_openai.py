#!/usr/bin/env python3
"""Prepare the active OpenAI protocol; preserve v3 inputs and Groq references."""
import argparse
import copy
import csv
import io
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.prepare_paper_final import artifacts as reference_artifacts,encode


def artifacts(root):
    root=Path(root);reference,audit=reference_artifacts(root)
    # Shared data/review fixtures are never regenerated on disk by this command.
    files={p:b for p,b in reference.items() if p.startswith('cases/') or p=='configs/delegation_spec_v3.json'}
    paths=[]
    modes={'a':'llm_only','b':'tool_hybrid','c':'multi_llm','d':'adaptive'}
    for group,mode in modes.items():
        cfg=json.loads((root/f'config/openai_structured_group_{group}_{mode}.json').read_text())
        cfg['experiment_id']='PAPER-FINAL-OPENAI-'+group.upper()
        # Each study generates run IDs and selects v3 input independently.
        for key in ('run_id','case_file','raw_dir'):cfg.pop(key,None)
        for profile in cfg['models']:
            specs=[profile] if profile.get('provider') else [profile['router_model'],profile['executor_model'],profile['validator_model']]
            for spec in specs:
                if spec.get('provider')=='ollama':spec.update(num_ctx=4096,seed=42,top_p=1)
        path=f'config/paper_final_openai_group_{group}.json';paths.append(path);files[path]=encode(cfg)
    cfg=json.loads(reference['configs/paper_final_groq_candidate.yaml'])
    decision_path='results/paper_preparation/openai_prior_rejection_decisions_v3.csv'
    cfg.update(study_id='paper-final-openai-gpt-6-luna-v3-structured-v1',protocol_version='paper-final-openai-v1',external_provider='openai',condition_configs=paths,freeze_file='cases/delegation_evaluation_v3.openai.freeze.json',environment_file='results/paper_preparation/openai-preflight-v3.json',rejection_decisions_csv=decision_path)
    files['configs/paper_final_openai_candidate.yaml']=encode(cfg)
    development=json.loads(reference['configs/paper_final_groq_development.yaml'])
    development.update({k:copy.deepcopy(cfg[k]) for k in ('protocol_version','external_provider','condition_configs','freeze_file','environment_file','rejection_decisions_csv')})
    development['study_id']='paper-final-openai-gpt-6-luna-development-v1'
    files['configs/paper_final_openai_development.yaml']=encode(development)
    original=root/'results/paper_preparation/2026-11-22/prior_rejection_decisions.csv'
    with original.open(encoding='utf-8-sig') as f:previous=list(csv.DictReader(f))
    rows=[dict(case_id=r['case_id'],source_provider='openai',affected_historical_rows=r['affected_rows'],first_structured_raw_line=r['first_raw_line'],current_treatment='preserve historical skip; distinct new v3 inputs only',openai_review_decision='pending_separate_review',reason='',reviewed_by='',reviewed_at_kst='') for r in previous]
    table=io.StringIO(newline='');writer=csv.DictWriter(table,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    files[decision_path]=table.getvalue().encode('utf-8-sig')
    return files,audit


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--write',action='store_true');args=parser.parse_args()
    files,audit=artifacts(ROOT)
    for path,data in files.items():
        target=ROOT/path;editable=path.endswith('.csv')
        if target.exists():
            if not editable and target.read_bytes()!=data:raise ValueError('Prepared artifact differs; use a new version: '+path)
        elif args.write:
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as f:f.write(data)
        else:raise FileNotFoundError(path)
    print(json.dumps(dict(provider='openai',model='gpt-6-luna',groq='reference_only',cases=90,model_calls=0,human_reviewed=False,**audit),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
