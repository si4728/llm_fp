"""Closed response contracts for the separate structured-output experiment.

No case IDs, Oracle labels, expected answers, or case-specific value types are
sent through these schemas. The current evaluation's arrays contain numbers.
"""
from __future__ import annotations

import copy
import time


def object_schema(properties):
    return {'type':'object','properties':copy.deepcopy(properties),
            'required':list(properties),'additionalProperties':False}


VALUE_SCHEMA={'anyOf':[{'type':'number'},{'type':'string'},{'type':'boolean'},
                       {'type':'array','items':{'type':'number'}},{'type':'null'}]}
PLAN_WIRE_SCHEMA=object_schema({'task_type':{'type':'string'},
                                'execution_steps':{'type':'array','items':{'type':'string'}}})
RESULT_WIRE_SCHEMA=object_schema({'result':VALUE_SCHEMA,
                                  'status':{'type':'string','enum':['success','error']}})
VALIDATOR_WIRE_SCHEMA=object_schema({'expected':VALUE_SCHEMA,
                                     'decision':{'type':'string','enum':['valid','invalid']},
                                     'reason':{'type':'string'}})


def tool_selection_schema(names):
    names=sorted(set(names))
    if not names:raise ValueError('Tool selection requires at least one allowed tool')
    return object_schema({'tool':{'type':'string','enum':names}})


def adaptive_decision_schema(names):
    return object_schema({'executor_type':{'type':'string','enum':['tool','llm']},
                          'tool':{'type':['string','null'],'enum':sorted(set(names))+[None]}})


def incomplete_attempt(error,started,structured):
    """Count output-limit repair inside the same per-role format-attempt budget."""
    if not structured or getattr(error,'request_rejected',False) or not getattr(error,'format_repairable',False):return None
    return {'raw':getattr(error,'raw_response',None),'latency_ms':(time.perf_counter()-started)*1000,
            'usage':getattr(error,'usage',None),'error':str(error),
            'response_incomplete':True,'raw_source':'provider_response_envelope'}


def short_output_retry():
    return {'role':'user','content':'The previous response hit its output limit. Return only one concise JSON object matching the required schema; no explanation, repeated objects, or extra fields.'}


def ensure_strict_schema(schema):
    """Fail locally for common unsupported strict-schema shapes before any API call."""
    if schema.get('type')!='object' or 'anyOf' in schema:
        raise ValueError('Strict response root must be an object')
    def visit(node,path):
        if not isinstance(node,dict):raise ValueError('Schema node must be an object: '+path)
        types=node.get('type',[])
        if isinstance(types,str):types=[types]
        if 'object' in types:
            props=node.get('properties',{})
            if node.get('additionalProperties') is not False:
                raise ValueError('Strict object needs additionalProperties=false: '+path)
            if set(node.get('required',[]))!=set(props):
                raise ValueError('All strict object properties must be required: '+path)
            for key,value in props.items():visit(value,path+'.'+key)
        if 'array' in types:
            if 'items' not in node:raise ValueError('Strict array needs items: '+path)
            visit(node['items'],path+'[]')
        for i,child in enumerate(node.get('anyOf',[])):visit(child,path+f'.anyOf[{i}]')
    visit(schema,'root')
    return schema
