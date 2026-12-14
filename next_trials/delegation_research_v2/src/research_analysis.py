"""Attempted and scheduled denominators, matched effects and family bootstrap."""
from __future__ import annotations
from collections import Counter,defaultdict
import random
from pathlib import Path
from src.research_protocol import read,rows,row_key,jobs,key,CONFIG,public_hash,save

def percentile(values,q):
    if not values:return None
    ordered=sorted(values);pos=(len(ordered)-1)*q;lo=int(pos);hi=min(lo+1,len(ordered)-1)
    return ordered[lo]+(ordered[hi]-ordered[lo])*(pos-lo)

def cluster_effect(differences,iterations=10000):
    clusters=defaultdict(list)
    for family,value in differences:clusters[family].append(value)
    if not differences:return dict(paired_n=0,delta=None,ci95=None,clusters=0)
    if len(clusters)<4:
        return dict(paired_n=len(differences),delta=sum(v for _,v in differences)/len(differences),ci95=None,clusters=len(clusters),note='Fewer than four independent families: effect is descriptive; CI omitted. Repeats are not independent cases.')
    names=sorted(clusters);rng=random.Random(42);samples=[]
    for _ in range(iterations):
        selected=rng.choices(names,k=len(names));den=sum(len(clusters[n]) for n in selected)
        samples.append(sum(sum(clusters[n]) for n in selected)/den)
    return dict(paired_n=len(differences),delta=sum(v for _,v in differences)/len(differences),ci95=[percentile(samples,.025),percentile(samples,.975)],clusters=len(names),note='Matched units; family-cluster bootstrap, exploratory with few clusters. Repeats are not independent cases.')

def paired_effect(pairs,iterations=10000):
    return cluster_effect([(family,int(right)-int(left)) for family,left,right in pairs],iterations)

def analyze(root):
    root=Path(root);config=read(root/CONFIG);metrics=[];contrasts=[];factorial=[];wording=[];audit=[]
    comparisons=[('ablation-none','ablation-schema'),('ablation-none','ablation-filter'),('ablation-none','ablation-both'),('ablation-schema','ablation-both'),('ablation-filter','ablation-both')]
    for experiment in config['experiments']:
        data=rows(root/'results/research'/experiment/'runs.jsonl');keys=[row_key(r) for r in data]
        if len(set(keys))!=len(keys):raise ValueError('Duplicate rows must be audited before analysis: '+experiment)
        planned=jobs(root,config,experiment);expected={key(j) for j in planned}
        if not set(keys)<=expected:raise ValueError('Unexpected result keys')
        audit.append(dict(experiment=experiment,scheduled=len(planned),saved=len(data),pending=len(planned)-len(data),duplicates=len(keys)-len(set(keys))))
        grouped=defaultdict(list)
        for r in data:grouped[(r['model_id'],r['policy'])].append(r)
        for (model,policy),group in sorted(grouped.items()):
            attempted=[r for r in group if r['attempted']];latencies=[r.get('routing_ms',r['wall_ms']) for r in attempted]
            preferred=sum(r['preferred_hit'] for r in attempted)
            scheduled=sum(j['profile']['router_model']['model']==model and j['policy']==policy for j in planned)
            selected=sum(r.get('decision',{}).get('executor_type')=='tool' for r in attempted)
            tokens=Counter();reported_calls=0
            for r in attempted:
                for call in r.get('response_trace',[]):
                    u=call.get('usage')
                    if isinstance(u,dict):
                        reported_calls+=1
                        for field in ('prompt_tokens','completion_tokens','input_tokens','output_tokens'):
                            if type(u.get(field)) is int:tokens[field]+=u[field]
            metrics.append(dict(experiment=experiment,model=model,policy=policy,scheduled=scheduled,saved=len(group),attempted=len(attempted),provider_skipped=len(group)-len(attempted),preferred_hits=preferred,preferred_hit_rate=preferred/len(attempted) if attempted else None,hits_per_scheduled=preferred/scheduled,tool_selections=selected,incompatible_selections=sum(r.get('compatible_selection') is False for r in attempted),llm_deferrals=sum(bool(r.get('deferred_to_llm')) for r in attempted),failure_types=dict(Counter(r['error_type'] for r in attempted if r.get('error_type'))),mean_ms=sum(latencies)/len(latencies) if latencies else None,p95_ms=percentile(latencies,.95),reported_usage_calls=reported_calls,reported_tokens=dict(tokens)))
        indexed={(r['case_id'],r['model_id'],r['repeat_id'],r['policy']):r for r in data}
        for model in sorted({r['model_id'] for r in data}):
            effects={'schema_main':[],'filter_main':[],'interaction':[]}
            for r in data:
                if r['model_id']!=model or r['policy']!='ablation-none':continue
                cells=[indexed.get((r['case_id'],model,r['repeat_id'],p)) for p in config['policies']]
                if any(c is None or not c['attempted'] for c in cells):continue
                if len({c['public_input_sha256'] for c in cells})!=1:raise ValueError('Mismatched factorial input')
                values={c['policy']:int(c['preferred_hit']) for c in cells};v00=values['ablation-none'];v10=values['ablation-schema'];v01=values['ablation-filter'];v11=values['ablation-both']
                for name,value in [('schema_main',((v10-v00)+(v11-v01))/2),('filter_main',((v01-v00)+(v11-v10))/2),('interaction',v11-v10-v01+v00)]:effects[name].append((r['family_id'],value))
            for name,values in effects.items():factorial.append(dict(experiment=experiment,model=model,effect=name,metric='preferred_hit',**cluster_effect(values)))
            for left,right in comparisons:
                pairs=[]
                for r in data:
                    if r['model_id']!=model or r['policy']!=left or not r['attempted']:continue
                    other=indexed.get((r['case_id'],model,r['repeat_id'],right))
                    if not other or not other['attempted']:continue
                    if r['public_input_sha256']!=other['public_input_sha256']:raise ValueError('Mismatched public inputs')
                    pairs.append((r['family_id'],r['preferred_hit'],other['preferred_hit']))
                contrasts.append(dict(experiment=experiment,model=model,left=left,right=right,metric='preferred_hit',**paired_effect(pairs)))
        if experiment=='r2':
            definitions={c['case_id']:c for c in read(root/config['experiments'][experiment])}
            byword={(r['wording_pair_id'],r['model_id'],r['policy'],r['repeat_id'],r['wording']):r for r in data if r.get('wording_pair_id')}
            for model in sorted({r['model_id'] for r in data}):
                for policy in config['policies']:
                    pairs=[];flips=0
                    for r in data:
                        if (r['model_id'],r['policy'],r.get('wording'))!=(model,policy,'original') or not r.get('wording_pair_id') or not r['attempted']:continue
                        other=byword.get((r['wording_pair_id'],model,policy,r['repeat_id'],'neutral'))
                        if not other or not other['attempted']:continue
                        a=definitions[r['case_id']];b=definitions[other['case_id']]
                        if a['payload']!=b['payload'] or a['expected']!=b['expected'] or a['preferred_tool']!=b['preferred_tool']:raise ValueError('Invalid semantic wording pair')
                        pairs.append((r['family_id'],r['preferred_hit'],other['preferred_hit']));flips+=r.get('decision')!=other.get('decision')
                    wording.append(dict(model=model,policy=policy,decision_flips=flips,contrast='neutral minus original; fixed payload/answer',**paired_effect(pairs)))
    report=dict(audit=audit,router_only_metrics=metrics,component_contrasts=contrasts,factorial_effects=factorial,wording_contrasts=wording,limitations=['Router-only preferred-tool hit is not end-to-end accuracy.','Attempted includes invalid responses and errors; prior provider skips are separate. Scheduled rates on partial runs are progress indicators.','Native tool diagnostics do not execute deferred LLM paths.','Bootstrap resamples function/payload families; small cluster counts limit inference.','No independent human review; known functions and mostly shared request wording.'])
    destination=root/'results/research/analysis';save(destination/'report.json',report)
    lines=['# 추가 실험 분석','', '| 시험 | 모델 | 조건 | 저장/예정 | 시도 | 기대 경로 적중/시도 | 평균 ms | P95 ms |','|---|---|---|---:|---:|---:|---:|---:|']
    for r in metrics:
        fmt=lambda v:'—' if v is None else f'{v:.1f}'
        lines.append(f'| {r["experiment"]} | {r["model"]} | {r["policy"]} | {r["saved"]}/{r["scheduled"]} | {r["attempted"]} | {r["preferred_hits"]}/{r["attempted"]} | {fmt(r["mean_ms"])} | {fmt(r["p95_ms"])} |')
    if not metrics:lines+=['','모델 실험 결과 없음. 계획 건수를 실측 결과로 해석하지 않는다.']
    lines+=['','조건별 차이·95% CI·문구 변경 효과·오류 유형·토큰 집계는 report.json에 저장한다. Router 적중률과 종단 정답률을 구분한다. R4는 별도 analyze-holdout / analyze-controls로 분석한다.','반복을 독립 표본으로 간주하지 않으며 함수·입력군 단위로 bootstrap한다. 현재 문항 수와 AI 자체 검토의 한계를 논문에 명시해야 한다.']
    (destination/'report.md').write_text('\n'.join(lines)+'\n')
    return destination
