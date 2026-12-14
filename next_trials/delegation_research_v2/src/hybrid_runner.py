from __future__ import annotations

import json
import time

from src.oracle import Oracle
from src.parser import parse_json_response, validate_schema
from src.tools import CASE_TO_TOOL, TOOL_DESCRIPTIONS, bind_arguments, execute_tool
from src.hybrid_validator import validate_tool_result
from src.request_input import case_data, oracle_case_id, user_input
from src.telemetry import stage,record_binding
from src.response_contracts import tool_selection_schema,incomplete_attempt,short_output_retry
from src.tool_catalog import prepare_catalog,record_catalog,validate_arguments,ROUTER_GUIDANCE,POLICY_COMPONENTS


ROUTE_SCHEMA = {
    'type': 'object',
    'properties': {'tool': {'type': 'string'}, 'arguments': {'type': 'object'}},
    'required': ['tool', 'arguments'],
}
TOOL_SCHEMA = {'type':'object','properties':{'tool':{'type':'string','enum':list(TOOL_DESCRIPTIONS)}},'required':['tool']}


class HybridRunner:
    def __init__(self, backend, model_spec):
        self.backend = backend
        self.model_spec = model_spec
        self.oracle = Oracle()

    def _generate_json(self,messages,schema,error_name):
        attempts=[];last_incomplete=None
        for _ in range(int(self.model_spec.get('semantic_max_attempts',2))):
            start=time.perf_counter()
            try:reply=self.backend.generate(self.model_spec,messages,temperature=0,max_tokens=192,timeout=self.model_spec.get('timeout',180),response_schema=schema)
            except ValueError as error:
                item=incomplete_attempt(error,start,self.model_spec.get('structured_outputs'))
                if item is None:raise
                attempts.append(item);last_incomplete=error;messages.append(short_output_retry());continue
            last_incomplete=None
            attempts.append({'raw':reply.content,'latency_ms':(time.perf_counter()-start)*1000,'usage':reply.usage})
            try:
                parsed=parse_json_response(reply.content);validate_schema(parsed,schema)
                return parsed,reply.content,attempts
            except ValueError:
                messages.extend([{'role':'assistant','content':reply.content},{'role':'user','content':'Return exactly one valid JSON object matching the required schema.'}])
        if last_incomplete is not None:raise last_incomplete
        raise ValueError(error_name)

    def _route(self, request, payload):
        policy=self.model_spec.get('router_catalog_policy','legacy')
        catalog,catalog_report=prepare_catalog(request,payload,policy=policy)
        record_catalog(self.backend,catalog_report)
        if not catalog:raise ValueError('NO_COMPATIBLE_TOOLS')
        select_messages = [
            {'role': 'system', 'content': 'Select exactly one allowed tool that directly matches the user request. Return only JSON {"tool":"allowed_name"}. Do not calculate and do not return arguments. Use descriptions literally.'},
            {'role': 'user', 'content': json.dumps(user_input(request, payload, allowed_tools=catalog), ensure_ascii=False)},
        ]
        if POLICY_COMPONENTS[policy]['priority']:select_messages[0]['content']+=' '+ROUTER_GUIDANCE
        schema=tool_selection_schema(item['name'] for item in catalog) if self.model_spec.get('structured_outputs') or POLICY_COMPONENTS[policy]['filter'] else TOOL_SCHEMA
        with stage(self.backend,'routing'):
            selected,select_raw,select_attempts=self._generate_json(select_messages,schema,'HYBRID_TOOL_SELECTION_INVALID')
        tool=selected['tool']
        with stage(self.backend,'argument_binding'):
            arguments=bind_arguments(tool,payload,request)
            if POLICY_COMPONENTS[policy]['filter']:validate_arguments(tool,arguments)
        record_binding(self.backend,tool,arguments)
        binding='deterministic_payload_schema' if payload is not None else 'deterministic_request_parser'
        route={'tool':tool,'arguments':arguments,'binding':binding}
        return route,json.dumps({'selection':selected,'bound_arguments':arguments},ensure_ascii=False),select_attempts

    def run_case(self, case):
        request,payload,oracle_payload=case_data(case)
        route,raw,attempts=self._route(request,payload)
        expected_tool=CASE_TO_TOOL.get(oracle_case_id(case))
        route['expected_tool']=expected_tool
        route['tool_selection_correct']=route['tool']==expected_tool
        tool_start=time.perf_counter()
        with stage(self.backend,'tool_execution'):
            result=execute_tool(route['tool'],route['arguments'])
        tool_latency=(time.perf_counter()-tool_start)*1000
        output={'result':result,'status':'success'}
        with stage(self.backend,'validator'):
            check=validate_tool_result(route,output)
        validation={**check,'raw':json.dumps(check,ensure_ascii=False),'latency_ms':0.0}
        oracle=self.oracle.judge(oracle_case_id(case),oracle_payload,output,case.get('contract'))
        planner_latency=sum(a['latency_ms'] for a in attempts)
        return {
            'planner':{'parsed':route,'raw':raw,'latency_ms':planner_latency,'usage':attempts[-1]['usage'],'attempts':attempts},
            'executor':{'parsed':output,'raw':json.dumps(output,ensure_ascii=False),'attempts':[{'tool':route['tool'],'arguments':route['arguments'],'latency_ms':tool_latency}],'latency_ms':tool_latency},
            'validator':validation,
            'oracle':oracle,
        }
