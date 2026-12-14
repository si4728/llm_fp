#!/usr/bin/env python3
"""Opt-in development probe, invoked only after the parent study has completed."""
import json
from pathlib import Path
import time

from src.adaptive_runner import AdaptiveRunner
from src.backend import SharedBackend
from src.tool_catalog import prepare_catalog
from src.trial_guard import require_frozen
from src.improvement import TraceBackend
from src.logging_store import JSONLLogger
from src.paper_final import validate_local_digest


def run_probe(root,backend_factory=SharedBackend):
    root=Path(root);ready=require_frozen(root);validate_local_digest(root,ready)
    data=json.loads((root/'cases/router_wording_probe.json').read_text())
    cfg=json.loads((root/'config/router_group_d.json').read_text())
    profile=next(p for p in cfg['models'] if p['router_model']['provider']=='ollama')
    frozen=json.loads((root/'configs/router_trial_frozen.yaml').read_text())
    from src.improvement import inherited_rejections
    cases=json.loads((root/frozen['case_file']).read_text());blocked=inherited_rejections(root,frozen,cases)
    output=root/'results/probes/router-wording-v1.jsonl';output.parent.mkdir(parents=True,exist_ok=True)
    events=output.with_name('router-wording-v1.events.jsonl')
    if output.exists() or events.exists():raise FileExistsError('Wording probe already exists; preserve this run')
    backend=backend_factory();event_logger=JSONLLogger(events)
    try:
        with output.open('x') as stream:
            for pair in data['pairs']:
                for wording in data['wordings']:
                    for policy in data['policies']:
                        for repeat in range(1,data['repeats']+1):
                            request=pair[wording];payload=pair['payload'];p=dict(profile,router_catalog_policy=policy)
                            for key in ('router_model','executor_model','validator_model'):p[key]=dict(profile[key],semantic_max_attempts=1)
                            row={'pair_id':pair['pair_id'],'wording':wording,'router_catalog_policy':policy,'repeat':repeat,'request':request,'payload':payload,'evaluation_use':'development_probe','human_reviewed':False}
                            if pair['pair_id'] in blocked:row.update(error_type='PriorRejectedInputNotResent',model_calls=0)
                            else:
                                identity={'run_id':'router-wording-v1-'+wording+'-'+policy,'model_id':'qwen2.5:3b','case_id':pair['pair_id'],'repeat_id':repeat,'attempt_id':1}
                                trace=TraceBackend(backend,event_logger,identity)
                                started=time.perf_counter()
                                try:
                                    decision,raw,latency,usage,attempts=AdaptiveRunner(trace,p)._route(request,payload)
                                    row.update(decision=decision,raw=raw,usage=usage,attempts=attempts,selector_correct=decision['executor_type']=='tool' and decision['tool']=='divide',target_tool_for_posthoc_scoring='divide',model_calls=len(attempts))
                                except ValueError as error:row.update(error_type=type(error).__name__,error=str(error))
                                row.update(response_trace=trace.calls,model_calls=len(trace.calls),tool_catalogs=trace.tool_catalogs)
                                row['wall_ms']=(time.perf_counter()-started)*1000
                            row['catalog']=prepare_catalog(request,payload,profile.get('adaptive_disabled_tools',[]),policy)[1]
                            stream.write(json.dumps(row,ensure_ascii=False)+'\n');stream.flush()
    finally:backend.close()
    return output
