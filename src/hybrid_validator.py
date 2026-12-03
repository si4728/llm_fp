from __future__ import annotations

from src.tools import execute_tool
from src.validator import same_value


def validate_tool_result(route, candidate):
    if not isinstance(route, dict) or not isinstance(candidate, dict):
        return {'decision':'invalid','reason':'Route and candidate must be objects.','expected':None}
    expected=execute_tool(route.get('tool'),route.get('arguments'))
    actual=candidate.get('result')
    valid=candidate.get('status')=='success' and same_value(actual,expected)
    return {
        'decision':'valid' if valid else 'invalid',
        'reason':'Candidate exactly matches deterministic tool replay.' if valid else 'Candidate differs from deterministic tool replay.',
        'expected':expected,
    }


def perturb_value(value):
    if type(value) is bool:return not value
    if type(value) in (int,float):return value+1
    if isinstance(value,str):return value+'__NEGATIVE_CONTROL__'
    if isinstance(value,list):return value+['__NEGATIVE_CONTROL__']
    if value is None:return '__NEGATIVE_CONTROL__'
    raise ValueError('UNSUPPORTED_NEGATIVE_CONTROL_TYPE')
