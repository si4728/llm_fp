import json,time
from src.parser import parse_json_response,validate_schema
from src.request_input import user_input
from src.response_contracts import PLAN_WIRE_SCHEMA,incomplete_attempt,short_output_retry
PLAN_SCHEMA={'type':'object','properties':{'task_type':{'type':'string'},'execution_steps':{'type':'array'},'output_schema':{'type':'object'}},'required':['task_type','execution_steps','output_schema']}
RESULT_SCHEMA={'type':'object','properties':{'result':{'type':['number','string','boolean','array','null']},'status':{'type':'string'}},'required':['result','status']}
class Planner:
    def __init__(self,backend,model_spec):self.backend,self.model_spec=backend,model_spec
    def plan(self,request,payload):
        messages=[{'role':'system','content':'Plan the requested function but NEVER execute it. The user request is authoritative. Return one JSON object with task_type string, execution_steps array of short unambiguous strings, and output_schema object. Semantic guide: len("ab c") is 4 Unicode code points including the space; removing spaces leaves 3; "가나" has 2 Unicode code points; whitespace-delimited words in "a bb c" are 3. For (a+b)*c, add inside parentheses before multiplying. For thresholds, test the highest threshold first. Count means return one integer, never code values or their sum. Output_schema must be {"type":"object","properties":{"result":{"type":["number","string","boolean","array","null"]},"status":{"type":"string"}},"required":["result","status"]}. No answer values.'},{'role':'user','content':json.dumps(user_input(request,payload),ensure_ascii=False)}]
        schema=PLAN_SCHEMA
        if self.model_spec.get('structured_outputs'):
            schema=PLAN_WIRE_SCHEMA
            messages[0]['content']=messages[0]['content'].split(' Output_schema must be ')[0].replace(
                'Return one JSON object with task_type string, execution_steps array of short unambiguous strings, and output_schema object.',
                'Return only task_type string and execution_steps array of short unambiguous strings. The application supplies output_schema; do not generate it.')+' No answer values.'
        attempts=[];last_incomplete=None
        for _ in range(int(self.model_spec.get('semantic_max_attempts',2))):
            t=time.perf_counter()
            try:reply=self.backend.generate(self.model_spec,messages,temperature=0,max_tokens=256,timeout=self.model_spec.get('timeout',180),response_schema=schema)
            except ValueError as error:
                item=incomplete_attempt(error,t,self.model_spec.get('structured_outputs'))
                if item is None:raise
                attempts.append(item);last_incomplete=error;messages.append(short_output_retry());continue
            last_incomplete=None
            attempts.append({'raw':reply.content,'latency_ms':(time.perf_counter()-t)*1000,'usage':reply.usage})
            try:
                parsed=parse_json_response(reply.content);validate_schema(parsed,schema)
                parsed['output_schema']=RESULT_SCHEMA # safety contract, not function result
                return {'parsed':parsed,'raw':reply.content,'latency_ms':sum(x['latency_ms'] for x in attempts),'usage':reply.usage,'attempts':attempts}
            except ValueError:
                messages.extend([{'role':'assistant','content':reply.content},{'role':'user','content':'Return exactly one valid JSON object matching the required schema.'}])
        if last_incomplete is not None:raise last_incomplete
        raise ValueError('PLANNER_INVALID_JSON_AFTER_RETRY')
