"""Opt-in instrumented studies. Never invoked by analysis."""
from __future__ import annotations

import copy
import fcntl
from contextlib import contextmanager,nullcontext
import hashlib
import json
import os
import platform
import time
import traceback
from urllib.error import URLError
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path

from src.adaptive_runner import AdaptiveRunner
from src.backend import SharedBackend,GroqAPIError,GroqQuotaExhausted
from src.openai_backend import OpenAIFatalError
from src.evaluation import canonical,digest,load_config,safe
from src.hybrid_runner import HybridRunner
from src.logging_store import JSONLLogger
from src.multi_llm_runner import MultiLLMRunner
from src.oracle import Oracle
from src.parser import parse_json_response
from src.runner import Runner

RUNNERS={'llm_only':Runner,'hybrid':HybridRunner,'multi_llm':MultiLLMRunner,'adaptive':AdaptiveRunner}
ALLOWED={'ollama','llama_cpp','openai'}


def utc():return datetime.now(timezone.utc).isoformat()


def request_rejected(record):
    if record.get('request_rejected'):return True
    # Recover the explicit provider code from legacy rows, without guessing
    # from the user prompt or retrying a blocked request to classify it.
    return any(e.get('event')=='http_request_failed' and e.get('status')==400 and e.get('error_code')=='invalid_prompt'
               for call in record.get('response_trace',[]) for e in call.get('transport_events',[]))


def terminal_record(record):
    return bool(not record.get('error_type') or request_rejected(record) or record.get('not_executed_due_to_provider_rejection'))


def inherited_rejections(root,config,cases):
    """Carry blocked cases into a new condition without resending rejected inputs."""
    hashes={c['case_id']:digest(json.dumps(c,ensure_ascii=False,sort_keys=True).encode()) for c in cases}
    blocked={}
    for item in config.get('rejection_sources',[]):
        path=Path(root)/item['path'];data=path.read_bytes()
        if digest(data)!=item['sha256']:raise ValueError('Rejection source changed: '+str(path))
        for number,line in enumerate(data.decode('utf-8').splitlines(),1):
            record=json.loads(line);cid=record.get('case_id')
            if cid not in hashes or not request_rejected(record):continue
            if record.get('case_hash')!=hashes[cid]:raise ValueError('Rejection source case hash differs: '+cid)
            blocked.setdefault(cid,dict(source_file=str(path),source_sha256=item['sha256'],source_line=number,
                run_id=record['run_id'],case_id=cid,repeat_id=record['repeat_id'],error_type=record.get('error_type')))
    return blocked


def compatible_resume_patch(root,old,code_hash,code_hashes):
    """Accept only an exactly pinned, transport-only fix, with an audit record."""
    path=Path(root)/'configs/openai_transport_resume_patch.json'
    if not path.is_file():return None
    patch=load_config(path)
    changed=sorted(p for p in set(old.get('source_code_sha256',{}))|set(code_hashes)
                   if old.get('source_code_sha256',{}).get(p)!=code_hashes.get(p))
    if (old['code_revision']!=patch.get('from_code_revision') or code_hash!=patch.get('to_code_revision')
            or changed!=sorted(patch.get('changed_paths',[]))):return None
    return dict(patch_id=patch['patch_id'],reason=patch['reason'],changed_paths=changed,
                previous_code_revision=old['code_revision'],new_code_revision=code_hash,
                previous_source_code_sha256=old['source_code_sha256'],
                patch_file_sha256=digest(path.read_bytes()),applied_at=utc())


def role_specs(profile):
    if profile.get('provider'):
        return {'planner':profile,'executor':profile,'validator':profile}
    return {'planner':profile['router_model'],'executor':profile['executor_model'],
            'validator':profile.get('validator_model',profile['router_model'])}


def required_credentials(plan):
    providers={s.get('provider') for j in plan['jobs'] for s in role_specs(j['profile']).values()}
    for provider,name in (('openai','OPENAI_API_KEY'),('groq','GROQ_API_KEY')):
        if provider in providers and not os.environ.get(name,'').strip():
            raise ValueError(name+' is required in the launching terminal; never put it in configuration')


def study_plan(root,config,smoke=False,exploratory=False):
    root=Path(root)
    if not config.get('study_id') or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-.' for c in config['study_id']):
        raise ValueError('Invalid study_id')
    data=(root/config['case_file']).read_bytes()
    if digest(data)!=config['case_sha256']:raise ValueError('Case hash differs from frozen configuration')
    cases=json.loads(data)
    if isinstance(cases,dict):cases=cases['cases']
    ids=[c['case_id'] for c in cases]
    if len(set(ids))!=len(ids):raise ValueError('Duplicate case IDs')
    if any('contract' not in c or not c.get('oracle_case_id') for c in cases):
        raise ValueError('Reviewed result contracts and function IDs are required')
    selected=[];counts=Counter()
    for case in cases:
        fid=case['oracle_case_id']
        if config.get('cases_per_function') and counts[fid]>=config['cases_per_function']:continue
        selected.append(case);counts[fid]+=1
    if smoke:selected=selected[:1]
    repeats=1 if smoke else int(config.get('repeats',5))
    if repeats<1:raise ValueError('repeats must be positive')
    study_id=config['study_id']+('-exploratory' if exploratory else '')
    evaluation_use='exploratory' if exploratory else 'development_smoke' if smoke else 'confirmatory'
    jobs=[];conditions=[];budget=[]
    for version in config['versions']:
        semantic=int(version['semantic_max_attempts'])
        router_policy=version.get('router_catalog_policy','legacy')
        from src.tool_catalog import POLICIES
        if router_policy not in POLICIES:raise ValueError('Unknown router catalog policy')
        if semantic not in (1,2):raise ValueError('Only one or two semantic format attempts are supported')
        for cfg_path in config['condition_configs']:
            cfg=load_config(root/cfg_path);g=cfg['experimental_group']
            for profile in cfg['models']:
                profile=copy.deepcopy(profile)
                profile['router_catalog_policy']=router_policy
                if config.get('router_common_guidance'):profile['router_common_guidance']=config['router_common_guidance']
                specs=role_specs(profile)
                for spec in specs.values():
                    if spec.get('provider') not in ALLOWED:
                        raise ValueError('New external calls must use OpenAI; Groq is disabled for this runner. Local providers: Ollama/llama_cpp')
                    if not spec.get('model'):raise ValueError('Explicit model ID required; no fallback')
                    if any(k.lower() in ('api_key','authorization','secret') for k in spec):raise ValueError('Use environment credentials only')
                    spec['semantic_max_attempts']=semantic
                if cfg['execution_mode'] in ('hybrid','adaptive'):
                    if profile.get('provider'):profile['semantic_max_attempts']=semantic
                run_id=f"{study_id}-{version['id']}-{g}"+('-smoke' if smoke else '')
                expected=len(selected)*repeats
                conditions.append(dict(run_id=run_id,model_id=profile['model'],group=g,mode=cfg['execution_mode'],
                                       prompt_version=cfg['prompt_version'],expected=expected,version=version['id']))
                base_calls=1 if g=='B' else 3
                max_logical=semantic if g=='B' else 2*semantic+1
                http_upper=max(int(spec.get('max_retries',5))+1 if spec.get('provider') in ('openai','groq') else 1 for spec in specs.values())
                budget.append(dict(version=version['id'],group=g,profile=profile['model'],jobs=expected,
                                   nominal_logical_calls=expected*base_calls,maximum_logical_calls=expected*max_logical,
                                   maximum_provider_requests=expected*max_logical*http_upper,
                                   note='D nominal upper path is LLM; tool path uses one router call. No price assumed.'))
                for case in selected:
                    for rep in range(1,repeats+1):
                        jobs.append(dict(condition=conditions[-1],config=cfg,profile=profile,case=case,repeat_id=rep))
    if len({(j['condition']['run_id'],j['profile']['model'],j['case']['case_id'],j['repeat_id']) for j in jobs})!=len(jobs):
        raise ValueError('Colliding version/group/profile keys')
    inherited=inherited_rejections(root,config,selected)
    if config.get('protocol_version')=='paper-final-openai-v1':
        from src.paper_final import validate_plan,balanced_jobs
        validate_plan(root,config,selected,smoke,exploratory)
        jobs=balanced_jobs(jobs,config)
    if config.get('protocol_version')=='router-input-contracts-v1':
        expected_versions=[{'id':'catalog-baseline','semantic_max_attempts':1,'router_catalog_policy':'legacy'},
                           {'id':'catalog-contracts-v1','semantic_max_attempts':1,'router_catalog_policy':'input-contracts-v1'}]
        if config['versions']!=expected_versions or {c['group'] for c in conditions}!={'D'}:
            raise ValueError('Router trial must use D only, two fixed catalog policies and one attempt in both versions')
        from src.paper_final import balanced_jobs
        jobs=balanced_jobs(jobs,config)
    if config.get('protocol_version')=='delegation-research-holdout-v2':
        from src.paper_final import balanced_jobs
        jobs=balanced_jobs(jobs,config)
    return dict(study_id=study_id+('-smoke' if smoke else ''),cases=selected,repeats=repeats,jobs=jobs,
                expected_conditions=conditions,budget=budget,source_case_sha256=digest(data),
                evaluation_use=evaluation_use,
                inherited_rejected_case_ids=sorted(inherited),
                dataset_status=config['dataset_status'],improvement=config.get('comparison_description','Only format/schema repair attempts differ between versions; no Oracle answers in prompts.'))


def validate_execution(root,config,plan,smoke=False,exploratory=False):
    """Keep human review claims separate from explicit exploratory execution."""
    if config.get('protocol_version')=='delegation-research-holdout-v2':
        from src.research_protocol import validate_holdout
        validate_holdout(root,config,exploratory)
        return
    if config.get('protocol_version')=='router-input-contracts-v1':
        from src.trial_guard import validate_next_execution
        validate_next_execution(root,config,smoke,exploratory)
        return
    if config.get('protocol_version')=='paper-final-openai-v1':
        from src.paper_final import validate_review
        validate_review(root,config,plan,smoke,exploratory)
        return
    if smoke or exploratory:return
    if config['dataset_status']!='reviewed_frozen_unseen' or not config.get('reviewed_by'):
        raise ValueError(
            f"Dataset review is pending (dataset_status={config['dataset_status']}, "
            f"reviewed_by={config.get('reviewed_by')!r}). "
            'Use --exploratory --execute to run a separately labeled exploratory study without claiming human review; '
            'or complete genuine human review for confirmatory evaluation.')
    historical=Path(root)/'cases/delegation_evaluation_v1.json'
    if historical.is_file() and digest(historical.read_bytes())==plan['source_case_sha256']:
        raise ValueError('Existing 90-case data is exposed; use --exploratory for development or separately frozen unseen inputs for confirmatory comparison')


class TraceBackend:
    def __init__(self,backend,logger,identity):
        self.backend=backend;self.calls=[];self.logger=logger;self.identity=identity;self.current=None
        self.logging_ms=0.0
        self.spans=[]
        self.bound_route={}
        self.tool_catalogs=[]
        self.backend.event_sink=self.observe

    def record_binding(self,tool,arguments):
        self.bound_route={'tool':tool,'arguments':arguments}
        self.write_event(dict(self.identity,kind='bound_arguments',**self.bound_route))

    def record_tool_catalog(self,report):
        self.tool_catalogs.append(report)
        self.write_event(dict(self.identity,kind='tool_catalog_prepared',**report))

    @contextmanager
    def stage(self,name):
        start=time.perf_counter();logging_start=self.logging_ms
        entry={'stage':name,'error_type':None}
        try:yield
        except BaseException as exc:entry['error_type']=type(exc).__name__;raise
        finally:
            entry['duration_ms']=max(0,(time.perf_counter()-start)*1000-(self.logging_ms-logging_start))
            self.spans.append(entry)

    def write_event(self,record):
        start=time.perf_counter()
        record.setdefault('profile_id',self.identity.get('model_id'))
        self.logger.append(safe(record))
        self.logging_ms+=(time.perf_counter()-start)*1000

    def observe(self,event):
        if self.current is not None:self.current['transport_events'].append(event)
        self.write_event(dict(self.identity,kind='transport',actual_model_id=self.current.get('model_id') if self.current else None,
                              role=self.current.get('role') if self.current else None,**event))

    def generate(self,spec,messages,**kwargs):
        properties=(kwargs.get('response_schema') or {}).get('properties',{})
        role='validator' if 'expected' in properties else 'planner' if 'task_type' in properties else 'router' if ('tool' in properties or 'executor_type' in properties) else 'executor'
        call=dict(role=role,model_id=spec['model'],provider=spec.get('provider'),started_at=utc(),
                  prompt_hash=digest(canonical(messages).encode()),effective_settings=safe(dict(spec,**{k:v for k,v in kwargs.items() if k!='response_schema'})),
                  transport_events=[],raw_response=None,usage=None,error_type=None)
        self.calls.append(call);self.current=call;start=time.perf_counter()
        self.write_event(dict(self.identity,kind='logical_call_started',role=role,model_id=spec['model'],prompt_hash=call['prompt_hash']))
        try:
            reply=self.backend.generate(spec,messages,**kwargs)
            call['raw_response']=safe(reply.content);call['usage']=reply.usage
            if reply.usage and reply.usage.get('_effective_settings') is not None:
                call['applied_request_settings']=safe(reply.usage['_effective_settings'])
                call['response_model_id']=reply.usage.get('_response_model_id')
                call['response_settings']=safe(reply.usage.get('_response_settings'))
            try:call['parsed_response']=parse_json_response(reply.content)
            except ValueError:call['parsed_response']=None
            return reply
        except BaseException as exc:
            call['error_type']=type(exc).__name__;call['error_message']=safe(str(exc))
            if getattr(exc,'usage',None) is not None:
                call['usage']=safe(exc.usage)
                call['applied_request_settings']=safe(exc.usage.get('_effective_settings'))
                call['response_model_id']=exc.usage.get('_response_model_id')
                call['response_settings']=safe(exc.usage.get('_response_settings'))
            if getattr(exc,'raw_response',None) is not None:call['raw_response']=safe(exc.raw_response)
            raise
        finally:
            call['ended_at']=utc();call['duration_ms']=(time.perf_counter()-start)*1000
            self.write_event(dict(self.identity,kind='logical_call_finished',**call))
            self.current=None


class TimedProxy:
    def __init__(self,obj,stage,spans,trace=None):self.obj,self.stage,self.spans,self.trace=obj,stage,spans,trace
    def __getattr__(self,key):
        value=getattr(self.obj,key)
        if not callable(value):return value
        def measured(*args,**kwargs):
            start=time.perf_counter()
            logging_start=self.trace.logging_ms if self.trace else 0
            entry={'stage':self.stage,'method':key,'error_type':None}
            try:return value(*args,**kwargs)
            except BaseException as exc:entry['error_type']=type(exc).__name__;raise
            finally:
                logging=(self.trace.logging_ms-logging_start) if self.trace else 0
                entry['duration_ms']=max(0,(time.perf_counter()-start)*1000-logging)
                self.spans.append(entry)
        return measured


def execute_one(backend,job,identity,event_logger,code_hash):
    profile,case=job['profile'],job['case']
    trace=TraceBackend(backend,event_logger,identity);spans=[]
    trace.spans=spans
    runner=RUNNERS[job['config']['execution_mode']](trace,profile)
    for attr in ('planner','executor','validator','llm_validator'):
        if hasattr(runner,attr):
            stage='validator' if attr=='llm_validator' else attr
            setattr(runner,attr,TimedProxy(getattr(runner,attr),stage,spans,trace))
    # Oracle timing is separated; it is never supplied to the model backend.
    runner.oracle=TimedProxy(runner.oracle,'scoring',spans)
    started_at=utc();start=time.perf_counter();result=None;error=None
    try:result=runner.run_case(case)
    except BaseException as exc:error=exc
    elapsed=(time.perf_counter()-start)*1000;ended_at=utc()
    scoring=sum(x['duration_ms'] for x in spans if x['stage']=='scoring')
    output=result['executor']['parsed'] if result else next((c.get('parsed_response') for c in reversed(trace.calls) if c['role']=='executor' and isinstance(c.get('parsed_response'),dict)),None)
    score_start=time.perf_counter()
    judge=Oracle();payload=case.get('oracle_payload',case.get('payload',{}))
    def grade(value):
        if not isinstance(value,dict):return False
        try:return judge.judge(case['oracle_case_id'],payload,value,case.get('contract'))['correct']
        except (ValueError,KeyError,TypeError,ZeroDivisionError):return None
    roles=Counter(c['role'] for c in trace.calls)
    repairs=sum(max(0,n-1) for n in roles.values())
    first_executor=next((c.get('parsed_response') for c in trace.calls if c['role']=='executor'),None)
    first_executor_correct=grade(first_executor) if any(c['role']=='executor' for c in trace.calls) else None
    final_correct=False if error else grade(output)
    first_pipeline_correct=False if repairs else final_correct
    if first_executor is not None and repairs:
        first_pipeline_correct=first_executor_correct if all(sum(c['role']==role for c in trace.calls)==1 for role in ('planner','router') if roles[role]) else False
    extra_scoring=(time.perf_counter()-score_start)*1000
    route=result['planner']['parsed'].get('route',result['planner']['parsed']) if result else next((c['parsed_response'] for c in reversed(trace.calls) if c['role']=='router' and isinstance(c.get('parsed_response'),dict)),{})
    if not isinstance(route,dict):route={}
    route=dict(route,**trace.bound_route)
    actual_executor=next((c['model_id'] for c in reversed(trace.calls) if c['role']=='executor'),None)
    http_started=sum(e['event']=='http_request_started' for c in trace.calls for e in c['transport_events'])
    remote_calls=sum(c['provider'] in ('groq','openai') for c in trace.calls)
    local_calls=sum(c['provider'] not in ('groq','openai') for c in trace.calls)
    all_local_requests_known=all(c.get('usage') is not None for c in trace.calls if c['provider'] not in ('groq','openai'))
    request_count=http_started+local_calls if all_local_requests_known else None
    def token(name):
        vals=[(c.get('usage') or {}).get(name) for c in trace.calls]
        return sum(vals) if vals and all(type(v) is int for v in vals) else None
    transport=Counter()
    for c in trace.calls:
        for e in c['transport_events']:
            if e['event'] in ('retry_wait','rate_limit_wait'):transport[e['event']]+=e['duration_ms']
    record=dict(identity,experiment_id='FORMAT-REPAIR-EVALUATION-v1',phase='improvement',
                experimental_group=job['condition']['group'],execution_mode=job['config']['execution_mode'],
                profile_id=profile['model'],provider=profile.get('provider','composite'),function_id=case['oracle_case_id'],oracle_case_id=case['oracle_case_id'],
                variant_type=case['contract'].get('variant_type'),case_hash=digest(json.dumps(case,ensure_ascii=False,sort_keys=True).encode()),
                prompt_version=job['config']['prompt_version'],prompt_hash=digest(canonical([c['prompt_hash'] for c in trace.calls]).encode()),
                code_revision=code_hash,role_model_ids={k:v['model'] for k,v in role_specs(profile).items()},
                effective_settings=safe(profile),environment={'python':platform.python_version(),'platform':platform.platform()},
                executor_parsed=output,oracle_correct=final_correct,executor_intermediate_correct=grade(output),
                oracle_expected=result['oracle'].get('expected') if result else None,case_contract=case['contract'],
                first_model_response_correct=None,first_model_response_missing_reason='first call is planning/routing, not a final answer',
                first_executor_response_correct=first_executor_correct,first_pipeline_correct=first_pipeline_correct,
                recovered_by_repair=first_pipeline_correct is False and final_correct is True,
                correct_became_wrong=first_executor_correct is True and final_correct is False,
                selected_route=route,selected_arguments=None,actual_execution_model=actual_executor,
                router_catalog_policy=profile.get('router_catalog_policy','legacy'),tool_catalogs=trace.tool_catalogs,
                validator_decision=result['validator']['decision'] if result else None,
                failure_stage=next((x['stage'] for x in reversed(spans) if x['error_type']), 'routing_or_tool') if error else None,
                error_type=type(error).__name__ if error else None,error_message=safe(str(error)) if error else None,
                request_rejected=bool(getattr(error,'request_rejected',False)),
                error_traceback=safe(''.join(traceback.format_exception(error))) if error else None,
                started_at=started_at,ended_at=ended_at,total_latency_ms=max(0,elapsed-scoring-trace.logging_ms),
                wall_latency_ms=elapsed,trace_logging_ms=trace.logging_ms,
                execution_latency_ms=max(0,elapsed-scoring-trace.logging_ms),scoring_latency_ms=scoring+extra_scoring,
                stage_spans=spans,stage_spans_note='top-level role spans are sequential; logical calls/HTTP events are nested and must not be added to spans',
                unallocated_execution_ms=max(0,elapsed-scoring-trace.logging_ms-sum(x['duration_ms'] for x in spans if x['stage']!='scoring')),
                logical_llm_call_count=len(trace.calls),semantic_repair_calls=repairs,
                provider_request_count=request_count,http_retries=max(0,http_started-remote_calls),
                prompt_tokens=token('prompt_tokens'),completion_tokens=token('completion_tokens'),
                rate_limit_wait_ms=transport.get('rate_limit_wait'),retry_wait_ms=transport.get('retry_wait'),
                llm_calls=[{'role':c['role'],'model_id':c['model_id'],'provider':c['provider'],'latency_ms':c['duration_ms'],'usage':c.get('usage')} for c in trace.calls],
                response_trace=trace.calls,
                missing_reason={'selected_arguments':'LLM selects only function; arguments bound by code',
                                'legacy_stage_timers':'tool/router internals may appear in unallocated execution time'})
    record['retry_reason']=sorted({e['reason'] for c in trace.calls for e in c['transport_events'] if e.get('reason')} | ({'format_schema_repair'} if repairs else set()))
    return safe(record),error


def rejection_skip_record(job,identity,code_hash,source):
    """An unexecuted case is explicit; no made-up model answer, latency or tokens."""
    case=job['case'];profile=job['profile']
    return dict(identity,experiment_id='FORMAT-REPAIR-EVALUATION-v1',phase='improvement',
                experimental_group=job['condition']['group'],execution_mode=job['config']['execution_mode'],
                profile_id=profile['model'],provider=profile.get('provider','composite'),
                function_id=case['oracle_case_id'],oracle_case_id=case['oracle_case_id'],
                variant_type=case['contract'].get('variant_type'),
                case_hash=digest(json.dumps(case,ensure_ascii=False,sort_keys=True).encode()),
                case_contract=case['contract'],prompt_version=job['config']['prompt_version'],code_revision=code_hash,
                role_model_ids={k:v['model'] for k,v in role_specs(profile).items()},
                actual_execution_model=None,executor_parsed=None,oracle_correct=False,oracle_expected=None,
                validator_decision=None,selected_route={},selected_arguments=None,
                request_rejected=True,not_executed_due_to_provider_rejection=True,rejection_source=source,
                error_type='ProviderRejectedCaseSkipped',failure_stage='provider_rejection',
                error_message='Not executed: this case was previously rejected by the provider; no automatic resubmission',
                started_at=utc(),ended_at=utc(),total_latency_ms=None,execution_latency_ms=None,
                logical_llm_call_count=0,provider_request_count=0,http_retries=0,prompt_tokens=None,completion_tokens=None,
                response_trace=[],llm_calls=[],stage_spans=[],
                missing_reason={'result':'case not executed after provider rejection',
                                'tokens_and_latency':'no model request was made; not imputed'})


def _run_study(root,config,smoke=False,resume=False,max_jobs=None,backend_factory=SharedBackend,exploratory=False):
    root=Path(root).resolve();plan=study_plan(root,config,smoke,exploratory)
    validate_execution(root,config,plan,smoke,exploratory)
    required_credentials(plan)
    if config.get('protocol_version')=='paper-final-openai-v1' and config.get('data_use') in ('heldout_candidate','ai_self_reviewed_exploratory'):
        from src.paper_final import validate_local_digest
        validate_local_digest(root,config)
    if config.get('protocol_version')=='router-input-contracts-v1':
        from src.paper_final import validate_local_digest
        validate_local_digest(root,config)
    if config.get('protocol_version')=='delegation-research-holdout-v2':
        from src.paper_final import validate_local_digest
        validate_local_digest(root,config)
    out=root/config.get('output_root','results/improvement')/plan['study_id']
    raw=(root/'results/raw').resolve()
    if raw==out.resolve() or raw in out.resolve().parents:raise ValueError('Use separate improvement output root')
    fingerprint=digest(canonical({'config':config,'cases':plan['cases'],'smoke':smoke,'exploratory':exploratory,
        'condition_configs':{p:digest((root/p).read_bytes()) for p in config['condition_configs']}}).encode())
    code_paths=sorted((root/'src').glob('*.py'))+sorted((root/'scripts').glob('*.py'))
    code_hashes={str(p.relative_to(root)):digest(p.read_bytes()) for p in code_paths}
    code_hash=digest(canonical(code_hashes).encode())
    manifest_path=out/'manifest.json'
    if manifest_path.exists():
        if not resume:raise FileExistsError('Study exists; use --resume with identical config, code and smoke mode')
        old=json.loads(manifest_path.read_text())
        if old['fingerprint']!=fingerprint:raise ValueError('Study configuration/data changed; choose a new study_id')
        if old['code_revision']!=code_hash:
            patch=compatible_resume_patch(root,old,code_hash,code_hashes)
            if patch is None:raise ValueError('Study code changed; choose a new study_id')
            old.setdefault('code_updates',[]).append(patch)
            old.update(code_revision=code_hash,source_code_sha256=code_hashes)
            manifest_path.write_text(json.dumps(safe(old),ensure_ascii=False,indent=2))
            print(f"[improvement] applied audited transport fix: {patch['patch_id']}",flush=True)
    else:
        out.mkdir(parents=True,exist_ok=True)
        selected_bytes=(json.dumps(plan['cases'],ensure_ascii=False,indent=2)+'\n').encode()
        (out/'cases.json').write_bytes(selected_bytes)
        (out/'cases.manifest.json').write_text(json.dumps({'dataset_id':plan['study_id'],'sha256':digest(selected_bytes),'unique_cases':len(plan['cases']),
            'evaluation_use':plan['evaluation_use'],'source_dataset_status':config['dataset_status'],'reviewed_by':config.get('reviewed_by'),
            'review_authority':config.get('review_authority'),'human_reviewed':config.get('dataset_status')=='reviewed_frozen_unseen'}))
        manifest_path.write_text(json.dumps(safe(dict(study_id=plan['study_id'],fingerprint=fingerprint,code_revision=code_hash,
                                                     source_code_sha256=code_hashes,configuration=config,created_at=utc(),
                                                     expected_conditions=plan['expected_conditions'],budget=plan['budget'],
                                                     smoke=smoke,evaluation_use=plan['evaluation_use'],
                                                     dataset_status=config['dataset_status'],reviewed_by=config.get('reviewed_by'),
                                                     review_authority=config.get('review_authority'),human_reviewed=config.get('dataset_status')=='reviewed_frozen_unseen')),ensure_ascii=False,indent=2))
        relative=os.path.relpath(out,root)
        analysis_config=dict(analysis_id=plan['study_id']+'-evaluation',output_root='results/evaluation',
            input_globs=[relative+'/runs.jsonl'],case_file=relative+'/cases.json',case_manifest=relative+'/cases.manifest.json',
            condition_manifests=[relative+'/manifest.json'],repeats=plan['repeats'],bootstrap_iterations=10000,seed=42,campaigns=[])
        if config.get('protocol_version')=='paper-final-openai-v1':
            analysis_config['paired_population']='same_attempted_units'
            analysis_config['comparison_versions']=[v['id'] for v in config['versions']]
            if config.get('data_use')=='heldout_candidate':analysis_config['delegation_spec']=config['delegation_spec']
        for field in ('paired_population','comparison_versions'):
            if field in config:analysis_config[field]=config[field]
        (out/'evaluation_config.json').write_text(json.dumps(analysis_config,indent=2))
    logger=JSONLLogger(out/'runs.jsonl');event_logger=JSONLLogger(out/'call_events.jsonl')
    latest={};attempts=Counter();blocked_cases=inherited_rejections(root,config,plan['cases'])
    if logger.path.exists():
        for line_number,line in enumerate(logger.path.read_text().splitlines(),1):
            r=json.loads(line);k=tuple(r[x] for x in ('run_id','model_id','case_id','repeat_id'))
            latest[k]=r;attempts[k]=max(attempts[k],int(r['attempt_id']))
            if request_rejected(r):
                blocked_cases.setdefault(r['case_id'],dict(source_file=str(logger.path),source_line=line_number,
                    run_id=r['run_id'],case_id=r['case_id'],repeat_id=r['repeat_id'],error_type=r.get('error_type')))
    def job_key(job):
        return (job['condition']['run_id'],job['profile']['model'],job['case']['case_id'],job['repeat_id'])
    if config.get('protocol_version')=='delegation-research-holdout-v2' and event_logger.path.exists():
        for line in event_logger.path.read_text().splitlines():
            event=json.loads(line)
            if event.get('kind')!='logical_call_started':continue
            k=(event['run_id'],event.get('profile_id',event['model_id']),event['case_id'],event['repeat_id'])
            if k not in latest:raise ValueError('Uncertain interrupted pipeline request; audit call_events.jsonl before resuming')
    def finished(record):
        return config.get('protocol_version')=='delegation-research-holdout-v2' or terminal_record(record)
    completed=sum(job_key(j) in latest and finished(latest[job_key(j)]) for j in plan['jobs'])
    pending=len(plan['jobs'])-completed
    print(f"[improvement] {plan['study_id']}: {completed} completed, {pending} pending; mode={plan['evaluation_use']}",flush=True)
    if blocked_cases:print(f"[improvement] {len(blocked_cases)} provider-rejected cases will not be sent again; skipped outcomes remain failures",flush=True)
    backend=backend_factory();done=0
    try:
        for job in plan['jobs']:
            identity=dict(run_id=job['condition']['run_id'],model_id=job['profile']['model'],case_id=job['case']['case_id'],repeat_id=job['repeat_id'])
            k=tuple(identity[x] for x in ('run_id','model_id','case_id','repeat_id'))
            if k in latest and finished(latest[k]):continue
            identity['attempt_id']=attempts[k]+1
            print(f"[improvement] start {done+1}/{pending} group={job['condition']['group']} version={job['condition']['version']} case={identity['case_id']} repeat={identity['repeat_id']}",flush=True)
            if identity['case_id'] in blocked_cases:
                record=rejection_skip_record(job,identity,code_hash,blocked_cases[identity['case_id']]);error=None
                event_logger.append(safe(dict(identity,kind='case_skipped',reason='prior_provider_rejection',rejection_source=record['rejection_source'])))
            else:
                record,error=execute_one(backend,job,identity,event_logger,code_hash)
                if request_rejected(record):
                    blocked_cases[identity['case_id']]=dict(source_file=str(logger.path),run_id=identity['run_id'],
                        case_id=identity['case_id'],repeat_id=identity['repeat_id'],attempt_id=identity['attempt_id'],error_type=record.get('error_type'))
            record.update(evaluation_use=plan['evaluation_use'],dataset_status=config['dataset_status'],reviewed_by=config.get('reviewed_by'),
                          review_authority=config.get('review_authority'),human_reviewed=config.get('dataset_status')=='reviewed_frozen_unseen')
            logger.append(record);done+=1
            print(f"[improvement] finish {done}/{pending} correct={record['oracle_correct']} error={record['error_type'] or 'none'}",flush=True)
            if isinstance(error,(KeyboardInterrupt,SystemExit,GroqQuotaExhausted,OpenAIFatalError,URLError,TimeoutError)) or isinstance(error,GroqAPIError) and not getattr(error,'request_rejected',False):raise error
            if max_jobs and done>=max_jobs:break
    finally:backend.close()
    return out,done


def run_study(root,config,smoke=False,resume=False,max_jobs=None,backend_factory=SharedBackend,exploratory=False):
    """Hold a process lock across preflight, manifest and all attempt writes."""
    root=Path(root).resolve()
    plan=study_plan(root,config,smoke,exploratory)
    validate_execution(root,config,plan,smoke,exploratory)
    required_credentials(plan)
    out=root/config.get('output_root','results/improvement')/plan['study_id']
    raw=(root/'results/raw').resolve()
    if out.resolve()==raw or raw in out.resolve().parents:raise ValueError('Use separate improvement output root')
    out.mkdir(parents=True,exist_ok=True)
    if config.get('protocol_version')=='delegation-research-holdout-v2':
        from src.research_protocol import suite_lock
        research_lock=suite_lock(root)
    else:research_lock=nullcontext()
    with research_lock,(out/'.execution.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise RuntimeError('Another process is executing this study') from exc
        return _run_study(root,config,smoke,resume,max_jobs,backend_factory,exploratory)
