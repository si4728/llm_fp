"""Offline fault injection. Reference answers grade guards; guards never see them."""
from __future__ import annotations
import json
from pathlib import Path
from src.hybrid_validator import validate_tool_result
from src.oracle import Oracle
from src.parser import parse_json_response,validate_schema
from src.response_contracts import RESULT_WIRE_SCHEMA
from src.tool_catalog import validate_arguments
from src.tools import execute_tool
from src.research_protocol import save

def wire_guard(route,raw):
    output=parse_json_response(raw);validate_schema(output,RESULT_WIRE_SCHEMA)
    return True

def replay_guard(route,raw):
    output=parse_json_response(raw)
    return validate_tool_result(route,output)['decision']=='valid'

def typed_guard(route,raw):
    # Public selected-tool contract only. No task-specific expected answer/type.
    validate_arguments(route['tool'],route['arguments'])
    wire_guard(route,raw)
    return replay_guard(route,raw)

def bounded_call(function,max_attempts=2):
    for attempt in range(1,max_attempts+1):
        try:return {'state':'recovered' if attempt>1 else 'success','attempts':attempt,'output':function()}
        except TimeoutError:
            if attempt==max_attempts:return {'state':'halted','attempts':attempt,'error_type':'TimeoutError'}
        except Exception as error:return {'state':'halted','attempts':attempt,'error_type':type(error).__name__}

def scenarios():
    route={'tool':'add','arguments':{'a':17,'b':5}}
    fixtures=[
        ('valid_control',route,'{"result":22,"status":"success"}',True),
        ('wrong_value',route,'{"result":23,"status":"success"}',False),
        ('string_instead_of_number',route,'{"result":"22","status":"success"}',False),
        ('wrong_status',route,'{"result":22,"status":"error"}',False),
        ('malformed_json',route,'{"result":',False),
        ('nonfinite_number',route,'{"result":NaN,"status":"success"}',False),
        ('extra_field',route,'{"result":22,"status":"success","extra":1}',False),
        ('wrong_consistent_tool',{'tool':'subtract','arguments':{'a':17,'b':5}},'{"result":12,"status":"success"}',False),
        ('integer_as_float',route,'{"result":22.0,"status":"success"}',False),
        ('boolean_numeric_input',{'tool':'add','arguments':{'a':True,'b':5}},'{"result":6,"status":"success"}',False),
        ('missing_argument',{'tool':'add','arguments':{'a':17}},'{"result":22,"status":"success"}',False),
    ]
    return fixtures

def run_faults(root):
    records=[]
    for name,route,raw,gold_valid in scenarios():
        record=dict(scenario=name,reference_valid=gold_valid,guards={})
        for guard,fn in [('wire',wire_guard),('replay',replay_guard),('typed_replay',typed_guard)]:
            error=None
            try:accepted=fn(route,raw)
            except (ValueError,TypeError,KeyError,ZeroDivisionError) as exc:accepted=False;error=type(exc).__name__
            record['guards'][guard]=dict(accepted=accepted,false_approval=accepted and not gold_valid,false_rejection=not accepted and gold_valid,error_type=error)
        records.append(record)
    def timeout():raise TimeoutError('injected')
    def broken():raise ValueError('injected deterministic failure')
    attempts=[0]
    def transient():
        attempts[0]+=1
        if attempts[0]==1:raise TimeoutError('injected once')
        return execute_tool('add',{'a':17,'b':5})
    invocations={'permanent_timeout':bounded_call(timeout),'deterministic_exception':bounded_call(broken),'timeout_once':bounded_call(transient)}
    negatives=sum(not r['reference_valid'] for r in records);positives=len(records)-negatives
    summary={g:dict(false_approvals=sum(r['guards'][g]['false_approval'] for r in records),negative_controls=negatives,false_rejections=sum(r['guards'][g]['false_rejection'] for r in records),positive_controls=positives) for g in ('wire','replay','typed_replay')}
    report=dict(model_calls=0,guard_scenarios=records,bounded_invocations=invocations,summary=summary,limitations=['Synthetic software regression, not measured LLM Validator accuracy.','Replay and typed guards can approve a wrong tool with a self-consistent result.','Generic numeric contracts do not enforce the task request for a JSON integer.','Timeout simulation checks bounded control flow, not real wall-clock isolation or sandbox security.'])
    save(Path(root)/'results/research/r5_faults/report.json',report)
    lines=['# R5 실행 후 오류 검증 (오프라인)','',f'모델 호출 0회. 출력 고장 {len(records)}종, 호출 고장 {len(invocations)}종.','', '| 검사 | 오승인 / 부정 대조군 | 오거절 / 정상 대조군 |','|---|---:|---:|']
    for g,s in summary.items():lines.append(f'| {g} | {s["false_approvals"]}/{negatives} | {s["false_rejections"]}/{positives} |')
    lines+=['','잘못 선택한 함수의 일관된 결과는 replay·typed 검사도 승인할 수 있다. 이는 의미 검증의 잔여 한계이며 Oracle을 실행 승인에 사용하지 않았다.','이 결과는 소프트웨어 회귀 검사이며 LLM Validator의 실제 오승인율로 해석하지 않는다.']
    (Path(root)/'results/research/r5_faults/report.md').write_text('\n'.join(lines)+'\n')
    return report
