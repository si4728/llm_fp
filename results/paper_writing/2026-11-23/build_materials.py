#!/usr/bin/env python3
"""Package verified writing inputs. No model/API calls; pending human reviews only."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
SYNTH=ROOT/'results/paper_synthesis/2026-11-22'
TRIAL=ROOT/'next_trials/delegation_research_v2'
SOURCES={}
CHECKED_DATE='2026-11-23'

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path):
    path=Path(path);SOURCES[str(path.relative_to(ROOT))]=sha(path)
    return json.loads(path.read_text())
def save(name,value):(OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
def relative(path):return str(Path(path).relative_to(ROOT))
def public_hash(c):return hashlib.sha256(json.dumps({'request':c['request'],'payload':c.get('payload')},ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def protect_review_edits():
    manifest=OUT/'package_manifest.json';review=OUT/'human_review_template.json'
    if manifest.exists() and review.exists():
        previous=json.loads(manifest.read_text())
        expected=previous.get('outputs_sha256',{}).get(relative(review))
        if expected is None or sha(review)!=expected:
            raise ValueError('Human review template has edits; preserve it and create a new package version instead of overwriting reviews')

def main():
    protect_review_edits()
    provenance=read(SYNTH/'provenance.json')
    for relative_path,item in provenance['sources'].items():
        path=ROOT/relative_path
        if sha(path)!=item['sha256']:raise ValueError('Verified source changed: '+relative_path)
        SOURCES[relative_path]=item['sha256']
    for name,expected in provenance['outputs'].items():
        path=SYNTH/name
        if sha(path)!=expected:raise ValueError('Verified synthesis output changed: '+name)
        SOURCES[relative(path)]=expected
    assert sha(SYNTH/'build_synthesis.py')==provenance['builder_sha256']
    SOURCES[relative(SYNTH/'build_synthesis.py')]=provenance['builder_sha256']
    # Reading hash maps must not bypass verification of frozen execution code.
    for base,freeze_path in [(ROOT,ROOT/'results/paper_preparation/openai_v3_ai_self_review/freeze.json'),(TRIAL,TRIAL/'configs/research_freeze.json')]:
        frozen=read(freeze_path)
        for field in ('source_code_sha256','files_sha256'):
            for name,expected in frozen[field].items():
                if sha(base/name)!=expected:raise ValueError('Frozen artifact changed: '+name)
    t=read(SYNTH/'tables.json');validation=read(SYNTH/'validation.json')
    assert validation['status']=='passed' and sum(r['n'] for r in validation['audits'])==8760
    datasets=[('parent_v3',ROOT/'cases/delegation_evaluation_v3.json','pipeline_by_group'),('r1',TRIAL/'cases/r1_ablation.json','preferred_route_only'),('r2',TRIAL/'cases/r2_semantics.json','preferred_route_only'),('r3',TRIAL/'cases/r3_unavailable.json','preferred_route_only'),('r4',TRIAL/'cases/r4_holdout.json','pipeline_fixed_roles'),('boolean_controls',TRIAL/'cases/r4_boolean_controls.json','known_finite_domain_control')]
    answers=read(ROOT/'cases/delegation_evaluation_v3.answers.json')['cases']
    reviews=[];same=defaultdict(list)
    for dataset,path,scope in datasets:
        cases=read(path)
        for c in cases:
            contract=c.get('contract',{});a=answers[c['case_id']] if dataset=='parent_v3' else {}
            rid=dataset+':'+c['case_id'];digest=public_hash(c);same[digest].append(rid)
            reviews.append(dict(review_id=rid,dataset=dataset,case_id=c['case_id'],oracle_task_type=c.get('oracle_case_id'),metric_scope=scope,source_file=relative(path),public_input_sha256=digest,request=c['request'],payload=c.get('payload'),private_oracle_payload=c.get('oracle_payload'),reference_value_candidate=a.get('expected',c.get('expected')),declared_expected_type=a.get('expected_type',contract.get('expected_type')),declared_expected_status=a.get('expected_status',contract.get('expected_status')),preferred_path_candidate=c.get('preferred_path','tool' if c.get('preferred_tool') else None),preferred_tool_candidate=c.get('preferred_tool'),disabled_tools_for_router=c.get('disabled_tools',[]) if dataset!='parent_v3' else None,routing_context_note='Parent route depends on A/B/C/D profile and disabled tools; no single route gold asserted.' if dataset=='parent_v3' else 'Use the frozen common guidance and case-level disabled tools.',known_finite_domain_control=dataset=='boolean_controls',existing_review_authority='ai_self_review',human_review_status='pending',human_reviewer=None,human_reviewed_at=None,human_decision=None,checks={'request_rule_consistent':None,'reference_value_correct':None,'type_and_status_correct':None,'preferred_route_appropriate':None,'reuse_and_scope_correct':None},review_notes=None))
    for row in reviews:row['same_public_input_review_ids']=[r for r in same[row['public_input_sha256']] if r!=row['review_id']]
    assert len(reviews)==192 and len({r['review_id'] for r in reviews})==192
    assert all(r['human_review_status']=='pending' and r['human_reviewer'] is None and r['human_decision'] is None for r in reviews)
    save('human_review_template.json',dict(prepared_date=CHECKED_DATE,human_review_complete=False,review_instances=len(reviews),distinct_public_request_payload_pairs=len(same),scope_note='Review instances and distinct public-input counts are review bookkeeping, not independent evaluation sample sizes. Reused public inputs and routing contexts must be checked separately. Null contract fields on router-only cases are not assumed final-output contracts.',reviewer_instructions=['Record a genuine reviewer name, review timestamp, decision and notes; never treat generated rows as signed review.','Check request rules, literal expected values, JSON types/status and appropriate routes independently of experiment outputs.','For R3 cases without a final-output contract, review the preferred route; do not invent a measured final-answer metric.','A corrected specification requires a separately recorded analysis; preserve original logs.'],cases=reviews))

    def find(stage,model,policy):return next(r for r in t['router']['conditions'] if (r['stage'],r['model'],r['policy'])==(stage,model,policy))
    qwen=[r for r in t['holdout']['conditions'] if r['model']=='qwen2.5:3b']
    rawpaths={e:relative(TRIAL/'results/research'/e/'runs.jsonl') for e in ('r1','r2','r3')}
    rawpaths['r4']=relative(TRIAL/'results/improvement/delegation-research-v2-holdout-exploratory/runs.jsonl')
    rawpaths['r5']=relative(TRIAL/'results/research/r5_faults/report.json')
    evidence=[
        dict(id='RQ1',question='Separate schema disclosure and input filter effects',data_pointer='tables.json:router.conditions/component_contrasts/factorial_effects',source_files=[rawpaths['r1'],rawpaths['r2']],selected_observations={'qwen_r1_none':find('r1','qwen2.5:3b','ablation-none'),'qwen_r1_both':find('r1','qwen2.5:3b','ablation-both')},claim_limit='Current models, instructions, catalog and development cases; no universal contract benefit.'),
        dict(id='RQ2',question='Wording changes with fixed payload/answer',data_pointer='tables.json:router.wording',source_files=[rawpaths['r2'],relative(TRIAL/'cases/r2_semantics.json')],selected_observations=[r for r in t['router']['wording'] if r['policy']=='ablation-none'],claim_limit='Three payload families; actual valid-decision changes are separate from parsing failures; no internal mechanism proof.'),
        dict(id='RQ3',question='Missing information versus unavailable tool',data_pointer='tables.json:router.missing_input',source_files=[rawpaths['r3'],relative(TRIAL/'cases/r3_unavailable.json')],selected_observations=t['router']['missing_input'],claim_limit='ASK tool choice only; unexecuted LLM may still ask for information; no multi-turn success claim.'),
        dict(id='RQ4',question='Fixed-role system outcomes on fresh project payloads',data_pointer='tables.json:holdout.conditions/paired_effects',source_files=[rawpaths['r4'],relative(TRIAL/'configs/research_holdout.json'),relative(TRIAL/'config/research_group_d.json')],selected_observations=qwen,paired_effects=t['holdout']['paired_effects'],claim_limit='Both fixed within-model effect intervals include zero; external delegation is a system effect, not improved Qwen capability.'),
        dict(id='RQ5',question='Validation false approvals',data_pointer='tables.json:holdout.failures/faults',source_files=[rawpaths['r4'],rawpaths['r5']],selected_observations={'r4_wrong_approved':sum(r['wrong_approved'] for r in t['holdout']['conditions']),'r5':t['faults']['summary']},claim_limit='Actual pipeline validation and synthetic software checks have different populations. No general safety guarantee.'),
    ]
    assert evidence[-1]['selected_observations']['r4_wrong_approved']==17
    save('evidence_map.json',dict(prepared_date=CHECKED_DATE,primary_tables_source=relative(SYNTH/'tables.json'),metric_populations_separate=True,research_questions=evidence))
    save('figure_data.json',dict(prepared_date=CHECKED_DATE,source_tables=relative(SYNTH/'tables.json'),figure_files_created=False,router_policy_points=[{k:r[k] for k in ('stage','model','policy','n','correct','rate_pct','llm_deferrals','incompatible')} for r in t['router']['conditions']],holdout_points=[dict(model=r['model'],policy=r['policy'],n=r['n'],accuracy_pct=r['rate_pct'],desired_tool_hit_pct=100*r['route_hits']/r['n'],llm_path_pct=100*r['llm_paths']/r['n'],mean_seconds=r['mean_ms']/1000,p95_seconds=r['p95_ms']/1000,latency_includes_failures=True) for r in t['holdout']['conditions']],paired_difference_intervals=t['holdout']['paired_effects'],ci_note='Intervals describe treatment differences clustered by task type. They are not per-condition independent-binomial CIs. Router-only and final-answer accuracy must not share a single undifferentiated label.'))
    bibkeys=re.findall(r'@\w+\{([^,]+),',(OUT/'references.bib').read_text());assert len(set(bibkeys))==6
    references=[
        dict(key='patil2025bfcl',url='https://proceedings.mlr.press/v267/patil25a.html',version='ICML 2025, PMLR 267:48371-48392',verification='Official proceedings metadata and abstract'),
        dict(key='lu2024toolsandbox',url='https://arxiv.org/abs/2408.04682',version='v2, revised 2025-04-16; first submitted 2024-08-08',verification='arXiv metadata and abstract'),
        dict(key='yao2024taubench',url='https://arxiv.org/abs/2406.12045',version='v1, submitted 2024-06-17',verification='arXiv metadata and abstract'),
        dict(key='chen2023frugalgpt',url='https://arxiv.org/abs/2305.05176',version='v1, submitted 2023-05-09',verification='arXiv metadata and abstract'),
        dict(key='chen2026attributing',url='https://arxiv.org/abs/2607.02595',version='v2, revised 2026-08-25',verification='arXiv metadata and abstract'),
        dict(key='kovalenko2026careful',url='https://arxiv.org/abs/2611.02978',version='v2, revised 2026-11-03',verification='arXiv metadata and abstract'),
    ]
    assert set(bibkeys)=={r['key'] for r in references}
    documents=[*OUT.glob('*.md'),ROOT/'PAPER_WRITING_MATERIALS.md'];link_count=0;tables_checked=0
    for path in documents:
        text=path.read_text();links=re.findall(r'\[[^\]]+\]\(([^)\n]+)\)',text)
        for target in links:
            if target.startswith(('https://','http://')):continue
            destination=path.parent/target.split('#')[0]
            if destination.name=='package_manifest.json':continue
            if not destination.exists():raise ValueError('Broken local reference: '+str(destination))
            link_count+=1
        width=None
        for line in text.splitlines():
            if line.startswith('|'):
                if width is None:width=line.count('|');tables_checked+=1
                if line.count('|')!=width:raise ValueError('Malformed Markdown table')
            else:width=None
    for path,digest in SOURCES.items():assert sha(ROOT/path)==digest,'Input changed during package creation: '+path
    # No pre-existing artifact is edited; only this folder and the root index are authored.
    save('package_manifest.json',dict(prepared_date=CHECKED_DATE,time_zone='Asia/Seoul',status='verified',new_model_calls=0,previous_synthesis_hashes_match=True,frozen_source_hashes_match=True,stored_evaluation_units=8760,review_instances=len(reviews),unique_public_request_payload_pairs=len(same),human_review_complete=False,reference_metadata_records=references,full_text_systematic_review_complete=False,figure_exports_created=False,local_links_verified=link_count,markdown_tables_checked=tables_checked,sources_sha256=SOURCES,outputs_sha256={relative(p):sha(p) for p in [*OUT.iterdir(),ROOT/'PAPER_WRITING_MATERIALS.md'] if p.is_file() and p.name!='package_manifest.json'}))
    print(json.dumps(dict(output=str(OUT),status='verified',review_instances=len(reviews),unique_public_pairs=len(same),references=len(references),local_links_verified=link_count,tables_checked=tables_checked,new_model_calls=0),ensure_ascii=False,indent=2))

if __name__=='__main__':main()
