"""Router-only experiments: scoring metadata never enters the prompt."""
from __future__ import annotations
import time
from pathlib import Path
from urllib.error import URLError
from src.adaptive_runner import AdaptiveRunner
from src.backend import SharedBackend
from src.openai_backend import OpenAIFatalError
from src.improvement import TraceBackend,request_rejected,utc
from src.logging_store import JSONLLogger
from src.oracle import Oracle
from src.paper_final import validate_local_digest
from src.research_protocol import jobs,key,row_key,rows,read,require_frozen,public_hash,suite_lock,sha,FREEZE
from src.tool_catalog import validate_arguments
from src.tools import bind_arguments,execute_tool

def linked_token(c):return c.get('wording_pair_id') or public_hash(c)

def score(decision,c):
    preferred=c.get('preferred_path','tool')
    hit=decision['executor_type']==preferred and (preferred=='llm' or decision['tool']==c['preferred_tool'])
    out=dict(preferred_hit=hit,deferred_to_llm=decision['executor_type']=='llm',compatible_selection=None,native_result_correct=None)
    if decision['executor_type']=='tool':
        try:args=bind_arguments(decision['tool'],c.get('payload'),c['request']);validate_arguments(decision['tool'],args)
        except (ValueError,TypeError) as exc:out.update(compatible_selection=False,binding_error=str(exc));return out
        out['compatible_selection']=True
        try:
            value=execute_tool(decision['tool'],args)
            correct=Oracle().compare(value,c['expected']) and Oracle.type_matches(value,c.get('contract',{}).get('expected_type'))
            out.update(diagnostic_result=value,native_result_correct=correct)
        except (ValueError,TypeError,ZeroDivisionError) as exc:out['execution_error']=str(exc)
    return out

def run(root,experiment,backend_factory=SharedBackend,max_jobs=None,check_environment=True):
    root=Path(root)
    with suite_lock(root):
        config,frozen=require_frozen(root)
        if experiment not in config['experiments']:raise ValueError('Unknown router-only stage')
        if (root/'results/research/holdout_access.json').exists():raise ValueError('Holdout already accessed; development stages are closed')
        planned=jobs(root,config,experiment)
        if backend_factory is SharedBackend:
            import os
            if not os.environ.get('OPENAI_API_KEY','').strip():raise ValueError('Set OPENAI_API_KEY in the launching terminal')
        if check_environment:validate_local_digest(root,config)
        directory=root/'results/research'/experiment;logger=JSONLLogger(directory/'runs.jsonl');events=JSONLLogger(directory/'events.jsonl')
        saved=rows(logger.path);seen=set()
        blocked=set(frozen['blocked_public_hashes']);blocked_links=set()
        for j in planned:
            if public_hash(j['case']) in blocked:blocked_links.add(linked_token(j['case']))
        for row in saved:
            k=row_key(row)
            if k in seen:raise ValueError('Duplicate outcome keys; preserve logs and audit')
            seen.add(k)
            if request_rejected(row):blocked_links.add(row['linked_token'])
        expected={key(j) for j in planned}
        if not seen<=expected:raise ValueError('Unexpected saved outcome key')
        for event in rows(events.path):
            if event.get('kind')=='research_unit_started' and row_key(event) not in seen:
                raise ValueError('Uncertain interrupted request in events.jsonl; audit its outcome before resuming, do not resend automatically')
        backend=backend_factory();done=0
        try:
            for j in planned:
                if key(j) in seen:continue
                c=j['case'];profile=j['profile'];identity=dict(run_id=config['study_id']+'-'+experiment+'-'+j['policy'],model_id=profile['router_model']['model'],case_id=c['case_id'],repeat_id=j['repeat_id'],attempt_id=1)
                trace=TraceBackend(backend,events,identity);start=time.perf_counter();error=None
                row=dict(identity,experiment=experiment,policy=j['policy'],family_id=c.get('family_id',c.get('oracle_case_id')),function_id=c.get('oracle_case_id'),public_input_sha256=public_hash(c),linked_token=linked_token(c),wording_pair_id=c.get('wording_pair_id'),wording=c.get('wording'),started_at=utc(),human_reviewed=False,evaluation_use='exploratory_router_only',freeze_sha256=sha(root/FREEZE),preferred_tool_for_scoring=c.get('preferred_tool'),preferred_hit=False)
                if linked_token(c) in blocked_links:row.update(not_executed_due_to_provider_rejection=True,error_type='PriorRejectedInputNotResent',attempted=False)
                else:
                    row['attempted']=True
                    events.append(dict(identity,kind='research_unit_started',experiment=experiment,policy=j['policy'],freeze_sha256=row['freeze_sha256']))
                    route_start=time.perf_counter()
                    try:
                        decision,*_=AdaptiveRunner(trace,profile)._route(c['request'],c.get('payload'))
                        row['routing_ms']=max(0,(time.perf_counter()-route_start)*1000-trace.logging_ms)
                        row.update(decision=decision,**score(decision,c))
                    except BaseException as exc:
                        row.setdefault('routing_ms',max(0,(time.perf_counter()-route_start)*1000-trace.logging_ms))
                        error=exc;row.update(error_type=type(exc).__name__,error=str(exc),request_rejected=bool(getattr(exc,'request_rejected',False)))
                row.update(ended_at=utc(),wall_ms=(time.perf_counter()-start)*1000,response_trace=trace.calls,tool_catalogs=trace.tool_catalogs,logical_calls=len(trace.calls))
                if request_rejected(row):blocked_links.add(linked_token(c))
                logger.append(row);seen.add(key(j));done+=1
                print(f'[research] {experiment} {len(seen)}/{len(planned)} preferred={row["preferred_hit"]} error={row.get("error_type")}',flush=True)
                if isinstance(error,(KeyboardInterrupt,SystemExit,OpenAIFatalError,URLError,TimeoutError)):raise error
                if max_jobs and done>=max_jobs:break
        finally:backend.close()
        return directory,done
