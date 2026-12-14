import json
import re
import math

def parse_json_response(raw):
    if isinstance(raw,(dict,list)): return raw
    if not isinstance(raw,str) or not raw.strip():raise ValueError('JSON_EMPTY')
    s=raw.strip()
    fenced=re.fullmatch(r'```(?:json)?\s*(.*?)\s*```',s,re.S|re.I)
    if fenced:s=fenced.group(1).strip()
    def reject_constant(value):raise ValueError('JSON_NON_FINITE_'+value)
    try:return json.loads(s,parse_constant=reject_constant)
    except json.JSONDecodeError as exc:raise ValueError('JSON_PARSE_ERROR') from exc

def validate_schema(obj,schema):
    if not isinstance(obj,dict):raise ValueError('SCHEMA_NOT_OBJECT')
    def validate(value,node,path):
        if 'anyOf' in node:
            for alternative in node['anyOf']:
                try:validate(value,alternative,path)
                except ValueError:continue
                break
            else:raise ValueError('SCHEMA_ANYOF_'+path)
        types=node.get('type',[])
        if isinstance(types,str):types=[types]
        good={'integer':lambda x:type(x) is int,'number':lambda x:type(x) in (int,float),'string':lambda x:isinstance(x,str),'boolean':lambda x:type(x) is bool,'array':lambda x:isinstance(x,list),'object':lambda x:isinstance(x,dict),'null':lambda x:x is None}
        if types and not any(good[t](value) for t in types if t in good):raise ValueError('SCHEMA_TYPE_'+path)
        if type(value) is float and not math.isfinite(value):raise ValueError('SCHEMA_NON_FINITE_'+path)
        if 'enum' in node:
            def matches(item):
                if type(value) is bool or type(item) is bool:return type(value) is type(item) and value==item
                return value==item
            if not any(matches(item) for item in node['enum']):raise ValueError('SCHEMA_ENUM_'+path)
        if isinstance(value,dict):
            props=node.get('properties',{})
            for key in node.get('required',[]):
                if key not in value:raise ValueError('SCHEMA_MISSING_'+key)
            if node.get('additionalProperties') is False and set(value)-set(props):
                raise ValueError('SCHEMA_EXTRA_'+path)
            for key,prop in props.items():
                if key in value:validate(value[key],prop,key if path=='root' else path+'.'+key)
        if isinstance(value,list) and 'items' in node:
            for i,item in enumerate(value):validate(item,node['items'],path+f'[{i}]')
    validate(obj,schema,'root')
    return True
