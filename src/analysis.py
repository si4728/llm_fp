import json,collections,statistics,math
from pathlib import Path

def load_jsonl(path):
    records=[]
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        try:records.append(json.loads(line))
        except json.JSONDecodeError:pass
    return records

def percentile(vals,p):
    if not vals:return None
    vals=sorted(vals);return vals[math.ceil((len(vals)-1)*p/100)]

DEFAULT_THRESHOLDS={'oracle_correctness_min':0.85,'validator_accuracy_min':0.85,'validator_false_positive_rate_max':0.10,'error_rate_max':0.05,'consistency_mean_min':0.90,'repeats_per_case_min':5}

def _latest_attempts(records):
    latest={}
    for index,r in enumerate(records):
        key=(r.get('run_id'),r.get('model_id'),r.get('case_id'),r.get('repeat_id'))
        latest[key]=(index,r)
    return [item[1] for item in sorted(latest.values())]

def summarize(records,thresholds=None):
    records=_latest_attempts(records)
    limits={**DEFAULT_THRESHOLDS,**(thresholds or {})}
    out={}
    for model in sorted({r['model_id'] for r in records}):
        rr=[r for r in records if r['model_id']==model]
        groups=collections.defaultdict(list)
        for r in rr:
            if not r.get('error_type') and isinstance(r.get('executor_parsed'),dict):
                val=r['executor_parsed'].get('result')
                groups[r['case_id']].append(json.dumps(val,sort_keys=True,ensure_ascii=False))
        consistency={k:max(collections.Counter(v).values())/len(v) for k,v in groups.items()}
        tp=fp=tn=fn=0
        for r in rr:
            if r.get('validator_decision') not in ('valid','invalid'):continue
            correct=bool(r.get('oracle_correct'))
            approved=r['validator_decision']=='valid'
            if correct and approved:tp+=1
            elif correct:fn+=1
            elif approved:fp+=1
            else:tn+=1
        lat=[float(r['total_latency_ms']) for r in rr if r.get('total_latency_ms') is not None]
        evaluated=tp+fp+tn+fn
        oracle_correctness=sum(r.get('oracle_correct') is True for r in rr)/len(rr)
        validator_accuracy=(tp+tn)/evaluated if evaluated else 0.0
        false_positive_rate=fp/(fp+tn) if fp+tn else 0.0
        error_rate=sum(bool(r.get('error_type')) for r in rr)/len(rr)
        consistency_mean=statistics.mean(consistency.values()) if consistency else 0.0
        case_counts=collections.Counter(r['case_id'] for r in rr)
        repeats_per_case_min=min(case_counts.values()) if case_counts else 0
        logical_calls=[int(r['logical_llm_call_count']) for r in rr if r.get('logical_llm_call_count') is not None]
        provider_requests=[int(r['provider_request_count']) for r in rr if r.get('provider_request_count') is not None]
        prompt_tokens=[int(r['prompt_tokens']) for r in rr if r.get('prompt_tokens') is not None]
        completion_tokens=[int(r['completion_tokens']) for r in rr if r.get('completion_tokens') is not None]
        total_tokens=[int(r['total_tokens']) for r in rr if r.get('total_tokens') is not None]
        routes=[r.get('selected_route') for r in rr if isinstance(r.get('selected_route'),dict)]
        audited_routes=[route for route in routes if isinstance(route.get('route_correct'),bool)]
        audited_tools=[route for route in routes if isinstance(route.get('tool_selection_correct'),bool)]
        tool_routes=sum(route.get('executor_type')=='tool' for route in routes)
        llm_routes=sum(route.get('executor_type')=='llm' for route in routes)
        provider_latency=[];rate_wait=[];retry_wait=[]
        for r in rr:
            for call in r.get('llm_calls') or []:
                usage=call.get('usage') or {}
                provider_latency.append(float(usage.get('_provider_latency_ms') or 0))
                rate_wait.append(float(usage.get('_rate_limit_wait_ms') or 0))
                retry_wait.append(float(usage.get('_retry_wait_ms') or 0))
        metrics={'oracle_correctness':oracle_correctness,'validator_accuracy':validator_accuracy,'validator_false_positive_rate':false_positive_rate,'error_rate':error_rate,'consistency_mean':consistency_mean,'repeats_per_case_min':repeats_per_case_min,
                 'logical_llm_calls_mean':statistics.mean(logical_calls) if logical_calls else None,'provider_requests_mean':statistics.mean(provider_requests) if provider_requests else None,
                 'prompt_tokens_total':sum(prompt_tokens) if prompt_tokens else None,'completion_tokens_total':sum(completion_tokens) if completion_tokens else None,'total_tokens_total':sum(total_tokens) if total_tokens else None,'total_tokens_mean':statistics.mean(total_tokens) if total_tokens else None,
                 'route_accuracy':sum(route['route_correct'] for route in audited_routes)/len(audited_routes) if audited_routes else None,'tool_selection_accuracy':sum(route['tool_selection_correct'] for route in audited_tools)/len(audited_tools) if audited_tools else None,
                 'tool_route_rate':tool_routes/len(routes) if routes and tool_routes+llm_routes else None,'llm_route_rate':llm_routes/len(routes) if routes and tool_routes+llm_routes else None,
                 'provider_latency_total_ms':sum(provider_latency) if provider_latency else None,'rate_limit_wait_total_ms':sum(rate_wait) if rate_wait else None,'retry_wait_total_ms':sum(retry_wait) if retry_wait else None}
        checks={'oracle_correctness':oracle_correctness>=limits['oracle_correctness_min'],'validator_accuracy':validator_accuracy>=limits['validator_accuracy_min'],'validator_false_positive_rate':false_positive_rate<=limits['validator_false_positive_rate_max'],'error_rate':error_rate<=limits['error_rate_max'],'consistency_mean':consistency_mean>=limits['consistency_mean_min'],'repeats_per_case':repeats_per_case_min>=limits['repeats_per_case_min']}
        out[model]={'runs':len(rr),'correct':sum(r.get('oracle_correct') is True for r in rr),**metrics,'validator_approval':sum(r.get('validator_decision')=='valid' for r in rr)/len(rr),'confusion':{'TP':tp,'FP':fp,'FN':fn,'TN':tn},'latency_mean_ms':statistics.mean(lat) if lat else None,'latency_p95_ms':percentile(lat,95),'errors':dict(collections.Counter(r.get('error_type') for r in rr if r.get('error_type'))),'quality_gate':{'passed':all(checks.values()),'checks':checks,'thresholds':limits}}
    return out
