import hashlib,json,random,time,platform,traceback
from datetime import datetime,timezone
from pathlib import Path
from src.case_loader import load_cases
from src.logging_store import JSONLLogger
from src.runner import Runner
from src.hybrid_runner import HybridRunner
from src.multi_llm_runner import MultiLLMRunner
from src.adaptive_runner import AdaptiveRunner
from src.backend import GeminiQuotaExhausted,GroqQuotaExhausted
class ExperimentLoop:
    def __init__(self,backend,config):self.backend,self.config=backend,config
    def run(self):
        cases=load_cases(self.config['case_file'])
        if self.config.get('case_filter'):cases=[c for c in cases if c['case_id'] in self.config['case_filter']]
        path=Path(self.config.get('raw_dir','results/raw'))/(self.config['run_id']+'.jsonl')
        logger=JSONLLogger(path);done=logger.completed_keys(self.config.get('skip_failed_on_resume',False));jobs=[]
        for model in self.config['models']:
            for case in cases:
                for rep in range(1,int(self.config.get('repeats',3))+1):jobs.append((model,case,rep))
        random.Random(self.config.get('shuffle_seed',42)).shuffle(jobs)
        jobs=[job for job in jobs if (job[0]['model'],job[1]['case_id'],job[2]) not in done]
        print(f'[experiment] {self.config["run_id"]}: {len(done)} completed, {len(jobs)} pending',flush=True)
        for position,(model,case,rep) in enumerate(jobs,1):
            print(f'[experiment] start {position}/{len(jobs)} case={case["case_id"]} repeat={rep}',flush=True)
            start=time.perf_counter()
            fatal_error=None
            record={'experiment_id':self.config.get('experiment_id','FD'), 'run_id':self.config['run_id'],'phase':self.config.get('phase','pilot'),'experimental_group':self.config.get('experimental_group'),'execution_mode':self.config.get('execution_mode','llm_only'), 'model_id':model['model'],'case_id':case['case_id'],'oracle_case_id':case.get('oracle_case_id',case['case_id']),'case_contract':case.get('contract'),'repeat_id':rep,'prompt_version':self.config.get('prompt_version','v2'),'temperature':0.0,'provider':model.get('provider','composite'),'case_hash':hashlib.sha256(json.dumps(case,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),'platform':platform.platform(),'started_at':datetime.now(timezone.utc).isoformat()}
            try:
                mode=self.config.get('execution_mode','llm_only')
                runner_class={'llm_only':Runner,'hybrid':HybridRunner,'multi_llm':MultiLLMRunner,'adaptive':AdaptiveRunner}.get(mode)
                if runner_class is None:raise ValueError('UNSUPPORTED_EXECUTION_MODE_'+str(mode))
                result=runner_class(self.backend,model).run_case(case)
                calls=[]
                for role,part in (('planner',result['planner']),('executor',result['executor']),('validator',result['validator'])):
                    attempts=part.get('attempts')
                    if attempts is None and part.get('usage') is not None:attempts=[{'usage':part.get('usage'),'latency_ms':part.get('latency_ms')}]
                    for index,attempt in enumerate(attempts or [],1):
                        usage=attempt.get('usage')
                        if usage is not None:calls.append({'role':role,'attempt':index,'latency_ms':attempt.get('latency_ms'),'usage':usage})
                provider_requests=sum(int(call['usage'].get('_provider_request_count',1)) for call in calls)
                prompt_tokens=sum(int(call['usage'].get('prompt_tokens') or 0) for call in calls)
                completion_tokens=sum(int(call['usage'].get('completion_tokens') or 0) for call in calls)
                route=result['planner']['parsed'].get('route') if isinstance(result['planner'].get('parsed'),dict) else None
                if route is None and mode=='hybrid':route=result['planner'].get('parsed')
                record.update({'planner_raw':result['planner']['raw'],'planner_parsed':result['planner']['parsed'],'executor_raw_output':result['executor']['raw'],'executor_parsed':result['executor']['parsed'],'executor_attempts':result['executor']['attempts'],'validator_raw_output':result['validator']['raw'],'validator_expected':result['validator']['expected'],'validator_decision':result['validator']['decision'],'validator_reason':result['validator']['reason'],'oracle_expected':result['oracle']['expected'],'oracle_expected_type':result['oracle'].get('expected_type'),'oracle_type_correct':result['oracle'].get('type_correct'),'oracle_expected_status':result['oracle'].get('expected_status'),'oracle_status_correct':result['oracle'].get('status_correct'),'oracle_correct':result['oracle']['correct'],'planner_latency_ms':result['planner']['latency_ms'],'executor_latency_ms':result['executor']['latency_ms'],'validator_latency_ms':result['validator']['latency_ms'],'selected_route':route,'llm_calls':calls,'logical_llm_call_count':len(calls),'provider_request_count':provider_requests,'prompt_tokens':prompt_tokens,'completion_tokens':completion_tokens,'total_tokens':prompt_tokens+completion_tokens,'error_type':None})
            except Exception as e:
                record.update({'error_type':type(e).__name__,'error_message':str(e),'error_traceback':traceback.format_exc(limit=12),'oracle_correct':False,'validator_decision':None})
                if isinstance(e,(GeminiQuotaExhausted,GroqQuotaExhausted)):fatal_error=e
            record['total_latency_ms']=round((time.perf_counter()-start)*1000,3)
            logger.append(record)
            print(f'[experiment] finish {position}/{len(jobs)} case={case["case_id"]} repeat={rep} error={record.get("error_type") or "none"}',flush=True)
            if fatal_error is not None:
                print(f'[experiment] stopping: {type(fatal_error).__name__}; resume after quota reset',flush=True)
                raise fatal_error
        return str(path)
