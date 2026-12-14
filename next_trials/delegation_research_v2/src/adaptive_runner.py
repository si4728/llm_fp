from __future__ import annotations

import json
import time

from src.executor import Executor
from src.hybrid_validator import validate_tool_result
from src.oracle import Oracle
from src.parser import parse_json_response,validate_schema
from src.tools import CASE_TO_TOOL,TOOL_DESCRIPTIONS,bind_arguments,execute_tool
from src.validator import Validator
from src.request_input import case_data, oracle_case_id, user_input
from src.telemetry import stage,record_binding
from src.response_contracts import adaptive_decision_schema,incomplete_attempt,short_output_retry
from src.tool_catalog import prepare_catalog,record_catalog,validate_arguments,ROUTER_GUIDANCE,POLICY_COMPONENTS


DECISION_SCHEMA={'type':'object','properties':{'executor_type':{'type':'string','enum':['tool','llm']},'tool':{'type':['string','null']}},'required':['executor_type','tool']}
RESULT_SCHEMA={'type':'object','properties':{'result':{'type':['number','string','boolean','array','null']},'status':{'type':'string'}},'required':['result','status']}


class AdaptiveRunner:
    """Routes deterministic supported work to tools and open-ended work to an executor LLM."""
    def __init__(self,backend,profile):
        self.backend=backend
        self.profile=profile
        self.router_model=profile['router_model']
        self.executor=Executor(backend,profile['executor_model'])
        self.llm_validator=Validator(backend,profile.get('validator_model',profile['router_model']))
        self.oracle=Oracle()

    def _route(self,request,payload):
        disabled=set(self.profile.get('adaptive_disabled_tools',[]))
        policy=self.profile.get('router_catalog_policy','legacy')
        catalog,catalog_report=prepare_catalog(request,payload,disabled,policy)
        record_catalog(self.backend,catalog_report)
        messages=[
            {'role':'system','content':'Choose executor_type tool only when one allowed tool directly and completely implements the request; otherwise choose llm. If tool, return its exact name. If llm, tool must be null. Return JSON only.'},
            {'role':'user','content':json.dumps(user_input(request,payload,allowed_tools=catalog),ensure_ascii=False)},
        ]
        if POLICY_COMPONENTS[policy]['priority']:messages[0]['content']+=' '+ROUTER_GUIDANCE
        if self.profile.get('router_common_guidance'):messages[0]['content']+=' '+self.profile['router_common_guidance']
        allowed={item['name'] for item in catalog}
        structured=self.router_model.get('structured_outputs',False)
        schema=adaptive_decision_schema(allowed) if structured else DECISION_SCHEMA
        if structured:
            messages[0]['content']+=' executor_type is the execution path, never a function name. For llm, tool must be JSON null.'
        attempts=[]
        last_incomplete=None
        last_error='ADAPTIVE_ROUTING_INVALID'
        for _ in range(int(self.router_model.get('semantic_max_attempts',2))):
            start=time.perf_counter()
            try:reply=self.backend.generate(self.router_model,messages,temperature=0,max_tokens=192,timeout=self.router_model.get('timeout',180),response_schema=schema)
            except ValueError as error:
                item=incomplete_attempt(error,start,structured)
                if item is None:raise
                attempts.append(item);last_incomplete=error;messages.append(short_output_retry());continue
            last_incomplete=None
            latency=(time.perf_counter()-start)*1000
            attempts.append({'raw':reply.content,'latency_ms':latency,'usage':reply.usage})
            try:
                parsed=parse_json_response(reply.content)
                if not isinstance(parsed,dict):raise ValueError('SCHEMA_NOT_OBJECT')
                if not structured:
                    if isinstance(parsed.get('executor_type'),str):parsed['executor_type']=parsed['executor_type'].strip().lower()
                    if isinstance(parsed.get('tool'),str):parsed['tool']=parsed['tool'].strip()
                validate_schema(parsed,schema)
                if parsed['executor_type'] not in ('tool','llm'):raise ValueError('ADAPTIVE_BAD_EXECUTOR_TYPE')
                if parsed['executor_type']=='llm':
                    if structured and parsed.get('tool') is not None:raise ValueError('ADAPTIVE_LLM_TOOL_MUST_BE_NULL')
                    parsed['tool']=None
                if parsed['executor_type']=='tool' and parsed.get('tool') not in allowed:raise ValueError('ADAPTIVE_TOOL_NOT_AVAILABLE')
                return parsed,reply.content,sum(a['latency_ms'] for a in attempts),reply.usage,attempts
            except ValueError as error:
                last_error=str(error)
                messages.extend([
                    {'role':'assistant','content':reply.content},
                    {'role':'user','content':'Your response is invalid. Return exactly one JSON object: {"executor_type":"tool","tool":"one exact allowed tool name"} or {"executor_type":"llm","tool":null}. No other values or text.'},
                ])
        if last_incomplete is not None:raise last_incomplete
        raise ValueError(last_error+': '+attempts[-1]['raw'][:500])

    def run_case(self,case):
        request,payload,oracle_payload=case_data(case)
        with stage(self.backend,'routing'):
            decision,raw,route_latency,usage,route_attempts=self._route(request,payload)
        disabled=set(self.profile.get('adaptive_disabled_tools',[]))
        expected_tool=CASE_TO_TOOL.get(oracle_case_id(case))
        expected_executor_type='tool' if expected_tool in TOOL_DESCRIPTIONS and expected_tool not in disabled else 'llm'
        decision['expected_executor_type']=expected_executor_type
        decision['expected_tool']=expected_tool if expected_executor_type=='tool' else None
        decision['route_correct']=decision['executor_type']==expected_executor_type and (decision['executor_type']!='tool' or decision.get('tool')==expected_tool)
        plan={'parsed':{'task_type':'adaptive','execution_steps':[decision['executor_type']],'output_schema':RESULT_SCHEMA,'route':decision},'raw':raw,'latency_ms':route_latency,'usage':usage,'attempts':route_attempts}
        if decision['executor_type']=='tool':
            tool=decision.get('tool')
            with stage(self.backend,'argument_binding'):
                arguments=bind_arguments(tool,payload,request)
                if POLICY_COMPONENTS[self.profile.get('router_catalog_policy','legacy')]['filter']:validate_arguments(tool,arguments)
            record_binding(self.backend,tool,arguments)
            binding='deterministic_payload_schema' if payload is not None else 'deterministic_request_parser'
            route={'tool':tool,'arguments':arguments,'binding':binding}
            start=time.perf_counter()
            with stage(self.backend,'tool_execution'):
                value=execute_tool(tool,arguments)
            latency=(time.perf_counter()-start)*1000
            output={'result':value,'status':'success'}
            executed={'parsed':output,'raw':json.dumps(output,ensure_ascii=False),'attempts':[{'tool':tool,'arguments':arguments,'latency_ms':latency}],'latency_ms':latency}
            with stage(self.backend,'validator'):
                check=validate_tool_result(route,output)
            validation={**check,'raw':json.dumps(check,ensure_ascii=False),'latency_ms':0.0}
            plan['parsed']['route']['arguments']=arguments
        else:
            llm_plan={'task_type':'llm_fallback','execution_steps':['Execute the request exactly'],'output_schema':RESULT_SCHEMA}
            executed=self.executor.execute(request,payload,llm_plan)
            validation=self.llm_validator.validate(request,payload,executed['parsed'])
        oracle=self.oracle.judge(oracle_case_id(case),oracle_payload,executed['parsed'],case.get('contract'))
        return {'planner':plan,'executor':executed,'validator':validation,'oracle':oracle}
