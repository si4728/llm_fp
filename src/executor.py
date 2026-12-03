import json,time
from src.parser import parse_json_response,validate_schema
from src.request_input import user_input
from src.response_contracts import RESULT_WIRE_SCHEMA,incomplete_attempt,short_output_retry
class Executor:
    def __init__(self,backend,model_spec):self.backend,self.model_spec=backend,model_spec
    def execute(self,request,payload,plan):
        schema=RESULT_WIRE_SCHEMA if self.model_spec.get('structured_outputs') else plan['output_schema']; messages=[{'role':'system','content':'Execute the user request exactly. The request is authoritative and the plan is only advisory; ignore conflicting plan steps. Reference examples: len("ab c") is 4 Unicode code points including its space; after removing spaces it is 3. "가나" has 2 Unicode code points. "a bb c" has 3 whitespace-delimited words. (1+2)*3 is 9 because parentheses are evaluated first. For A>=90, B>=80, C>=70, score 85 is B. A count is one JSON number, never code values, their sum, or an array. Return ONLY {"result":...,"status":"success" or "error"}. Arithmetic results are numbers, labels strings, predicates booleans, and requested lists arrays. Requested sentinels are successful results. Verify once before responding.'},{'role':'user','content':json.dumps(user_input(request,payload,plan=plan),ensure_ascii=False)}]
        attempts=[];last_incomplete=None
        for attempt in range(int(self.model_spec.get('semantic_max_attempts',2))):
            t=time.perf_counter()
            try:reply=self.backend.generate(self.model_spec,messages,temperature=0,max_tokens=256,timeout=self.model_spec.get('timeout',180),response_schema=schema)
            except ValueError as error:
                item=incomplete_attempt(error,t,self.model_spec.get('structured_outputs'))
                if item is None:raise
                attempts.append(item);last_incomplete=error;messages.append(short_output_retry());continue
            last_incomplete=None
            record={'raw':reply.content,'latency_ms':(time.perf_counter()-t)*1000,'usage':reply.usage}
            try:
                parsed=parse_json_response(reply.content);validate_schema(parsed,schema)
                attempts.append(record);return {'parsed':parsed,'raw':reply.content,'attempts':attempts,'latency_ms':sum(x['latency_ms'] for x in attempts)}
            except ValueError as e:
                record['error']=str(e);attempts.append(record)
                messages.append({'role':'assistant','content':reply.content});messages.append({'role':'user','content':'Invalid JSON/schema. Retry with exactly one valid JSON object.'})
        if last_incomplete is not None:raise last_incomplete
        raise ValueError('EXECUTOR_INVALID_JSON_AFTER_RETRY')
