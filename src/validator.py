import json,time,math
from src.parser import parse_json_response,validate_schema
from src.request_input import user_input
from src.response_contracts import VALIDATOR_WIRE_SCHEMA
VALUE_TYPES=['number','string','boolean','array','null']
SCHEMA={'type':'object','properties':{'expected':{'type':VALUE_TYPES},'decision':{'type':'string'},'reason':{'type':'string'}},'required':['expected','decision','reason']}

def same_value(actual,expected):
    if type(actual) is bool or type(expected) is bool:return type(actual) is type(expected) and actual==expected
    if type(actual) in (int,float) and type(expected) in (int,float):return math.isclose(actual,expected,rel_tol=1e-9,abs_tol=1e-9)
    return type(actual) is type(expected) and actual==expected
class Validator:
    def __init__(self,backend,model_spec):self.backend,self.model_spec=backend,model_spec
    def validate(self,request,payload,result):
        messages=[{'role':'system','content':'Independently solve the user request. Reference examples: len("ab c") is 4 Unicode code points including its space; without spaces it is 3; "가나" has 2 Unicode code points; "a bb c" has 3 whitespace-delimited words; (1+2)*3 is 9; under A>=90, B>=80, C>=70, score 85 is B. Return only JSON {"expected":<final answer>,"decision":"valid" or "invalid","reason":"short reason"}. Compare expected with candidate.result by exact value and JSON type. Identical MUST be valid; different MUST be invalid. Count answers are integers. Requested sentinels such as ASK_FOR_CLARIFICATION or DIVISION_BY_ZERO are legitimate. You are not given an oracle result.'},{'role':'user','content':json.dumps(user_input(request,payload,candidate=result),ensure_ascii=False)}]
        schema=VALIDATOR_WIRE_SCHEMA if self.model_spec.get('structured_outputs') else SCHEMA
        t=time.perf_counter();reply=self.backend.generate(self.model_spec,messages,temperature=0,max_tokens=256,timeout=self.model_spec.get('timeout',180),response_schema=schema)
        parsed=parse_json_response(reply.content);validate_schema(parsed,schema)
        if parsed['decision'] not in ('valid','invalid'):raise ValueError('VALIDATOR_BAD_DECISION')
        matches=same_value(result.get('result'),parsed['expected'])
        decision='valid' if matches else 'invalid'
        reason=parsed['reason']
        if decision!=parsed['decision']:
            reason='Decision normalized from independently computed expected value. '+reason
        return {'expected':parsed['expected'],'decision':decision,'reason':reason,'raw':reply.content,'latency_ms':(time.perf_counter()-t)*1000,'usage':reply.usage}
