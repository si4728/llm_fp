"""Public-input tool contracts for the isolated next-trial intervention.

Eligibility is based only on request/payload binding and declared input types.
It does not execute tools or use case IDs, Oracle answers, or expected routes.
"""
from __future__ import annotations
import copy
import math

from src.tools import TOOLS,TOOL_DESCRIPTIONS,bind_arguments

POLICY_COMPONENTS={
 'legacy':{'disclose':False,'filter':False,'priority':False},
 'input-contracts-v1':{'disclose':True,'filter':True,'priority':True},
 'ablation-none':{'disclose':False,'filter':False,'priority':False},
 'ablation-schema':{'disclose':True,'filter':False,'priority':False},
 'ablation-filter':{'disclose':False,'filter':True,'priority':False},
 'ablation-both':{'disclose':True,'filter':True,'priority':False},
}
POLICIES=tuple(POLICY_COMPONENTS)
NUMBER={'type':'number'}
BOOLEAN={'type':'boolean'}
TEXT={'type':'string'}
VALUES={'type':'array','items':NUMBER}


def contract(properties):
    return {'type':'object','properties':copy.deepcopy(properties),'required':list(properties),'additionalProperties':False}


INPUT_CONTRACTS={
 'add':contract({'a':NUMBER,'b':NUMBER}),
 'subtract':contract({'a':NUMBER,'b':NUMBER}),
 'divide':contract({'a':NUMBER,'b':NUMBER,'zero_sentinel':BOOLEAN}),
 'add_then_multiply':contract({'a':NUMBER,'b':NUMBER,'c':NUMBER}),
 'count_words':contract({'text':TEXT}),
 'count_unicode':contract({'text':TEXT}),
 'count_non_space':contract({'text':TEXT}),
 'max_value':contract({'values':dict(VALUES,minItems=1)}),
 'reverse_text':contract({'text':TEXT}),
 'classify_grade':contract({'score':NUMBER}),
 'ask_for_clarification':contract({}),
 'classify_sign':contract({'value':NUMBER}),
 'pass_fail':contract({'score':NUMBER}),
 'round_value':contract({'value':NUMBER,'digits':{'type':'integer'}}),
 'boolean_expression':contract({'a':BOOLEAN,'b':BOOLEAN,'c':BOOLEAN}),
 'is_leap_year':contract({'year':{'type':'integer'}}),
 'sorted_unique':contract({'values':VALUES}),
}
BINDING_NOTES={
 'add':{'aliases':{'a':'x','b':'y'},'precedence':'a/b fields precede x/y aliases'},
 'divide':{'zero_sentinel':'application sets true only if request contains DIVISION_BY_ZERO'},
 'round_value':{'digits':'application constant 2'},
 'add_then_multiply':{'request_only':'existing (number+number)*number parser is used only with empty/absent payload'},
}
ROUTER_GUIDANCE=(
 'Choose the primary operation explicitly requested, then verify it completely solves the request. '
 'Qualifiers such as preserving a sign do not change the requested operation. '
 'The catalog is filtered by bound input fields/types; this does not guarantee semantic correctness. '
 'Check the required inputs in input_schema. Application-injected constants and aliases are described in binding. '
 'Do not invent missing fields or transform the payload to fit a different tool.'
)


def _matches(value,schema):
    typ=schema['type']
    if typ=='number':return type(value) in (int,float) and (type(value) is int or math.isfinite(value))
    if typ=='integer':return type(value) is int
    if typ=='boolean':return type(value) is bool
    if typ=='string':return type(value) is str
    if typ=='array':return type(value) is list and len(value)>=schema.get('minItems',0) and all(_matches(v,schema['items']) for v in value)
    raise ValueError('Unsupported tool input type: '+typ)


def validate_arguments(name,arguments):
    if name not in INPUT_CONTRACTS:raise ValueError('TOOL_INPUT_CONTRACT_UNKNOWN')
    schema=INPUT_CONTRACTS[name]
    if not isinstance(arguments,dict) or set(arguments)!=set(schema['required']):
        raise ValueError('TOOL_INPUT_CONTRACT_FIELDS')
    for key,field in schema['properties'].items():
        if not _matches(arguments[key],field):raise ValueError('TOOL_INPUT_CONTRACT_TYPE:'+key)


def prepare_catalog(request,payload,disabled=(),policy='input-contracts-v1'):
    if policy not in POLICIES:raise ValueError('Unknown router catalog policy: '+policy)
    components=POLICY_COMPONENTS[policy]
    if set(INPUT_CONTRACTS)!=set(TOOLS) or any(set(v['required'])!=TOOLS[k][0] for k,v in INPUT_CONTRACTS.items()):
        raise ValueError('Tool contract registry differs from executable tool registry')
    disabled=set(disabled);catalog=[];excluded={}
    for name,description in TOOL_DESCRIPTIONS.items():
        if name in disabled:excluded[name]='disabled_by_experiment';continue
        if components['filter']:
            try:
                arguments=bind_arguments(name,payload,request)
                validate_arguments(name,arguments)
            except (ValueError,TypeError) as error:
                excluded[name]=str(error);continue
        item={'name':name,'description':description}
        if components['disclose']:
            item['input_schema']=copy.deepcopy(INPUT_CONTRACTS[name])
            if name in BINDING_NOTES:item['binding']=copy.deepcopy(BINDING_NOTES[name])
        catalog.append(item)
    return catalog,{'policy':policy,'eligible_tools':[x['name'] for x in catalog],'excluded_tools':excluded}


def record_catalog(backend,report):
    method=getattr(backend,'record_tool_catalog',None)
    if method:method(report)
