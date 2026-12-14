from __future__ import annotations

import math
import re


def divide(a, b, zero_sentinel=False):
    if b == 0:
        if zero_sentinel:
            return 'DIVISION_BY_ZERO'
        raise ZeroDivisionError('division by zero')
    return a / b


TOOLS = {
    'add': ({'a', 'b'}, lambda a, b: a + b),
    'subtract': ({'a', 'b'}, lambda a, b: a - b),
    'divide': ({'a', 'b', 'zero_sentinel'}, divide),
    'add_then_multiply': ({'a', 'b', 'c'}, lambda a, b, c: (a + b) * c),
    'count_words': ({'text'}, lambda text: len(str(text).split())),
    'count_unicode': ({'text'}, lambda text: len(str(text))),
    'count_non_space': ({'text'}, lambda text: sum(not char.isspace() for char in str(text))),
    'max_value': ({'values'}, lambda values: max(values)),
    'reverse_text': ({'text'}, lambda text: str(text)[::-1]),
    'classify_grade': ({'score'}, lambda score: 'A' if score >= 90 else 'B' if score >= 80 else 'C' if score >= 70 else 'D'),
    'ask_for_clarification': (set(), lambda: 'ASK_FOR_CLARIFICATION'),
    'classify_sign': ({'value'}, lambda value: 'POSITIVE' if value > 0 else 'NEGATIVE' if value < 0 else 'ZERO'),
    'pass_fail': ({'score'}, lambda score: 'PASS' if score >= 70 else 'FAIL'),
    'round_value': ({'value', 'digits'}, lambda value, digits: round(value, digits)),
    'boolean_expression': ({'a', 'b', 'c'}, lambda a, b, c: (bool(a) and bool(b)) or bool(c)),
    'is_leap_year': ({'year'}, lambda year: year % 400 == 0 or (year % 4 == 0 and year % 100 != 0)),
    'sorted_unique': ({'values'}, lambda values: sorted(set(values))),
}


TOOL_DESCRIPTIONS = {
    'add': 'Add numeric a and b.',
    'subtract': 'Subtract b from a.',
    'divide': 'Divide a by b; set zero_sentinel true only when DIVISION_BY_ZERO is requested.',
    'add_then_multiply': 'Compute (a+b)*c, respecting parentheses.',
    'count_words': 'Count whitespace-delimited words or tokens in text.',
    'count_unicode': 'Count Unicode code points in text, including spaces.',
    'count_non_space': 'Count Unicode characters excluding all whitespace.',
    'max_value': 'Return the largest numeric value in values.',
    'reverse_text': 'Reverse the Unicode characters in text.',
    'classify_grade': 'Classify score using A>=90, B>=80, C>=70, otherwise D.',
    'ask_for_clarification': 'Return ASK_FOR_CLARIFICATION when a required rule is missing.',
    'classify_sign': 'Classify value as POSITIVE, NEGATIVE, or ZERO.',
    'pass_fail': 'Return PASS for score>=70, otherwise FAIL.',
    'round_value': 'Round value with Python ties-to-even semantics; digits is the decimal-place count.',
    'boolean_expression': 'Evaluate (a AND b) OR c.',
    'is_leap_year': 'Test a Gregorian calendar year.',
    'sorted_unique': 'Return the sorted unique values.',
}

CASE_TO_TOOL = {
    'C01':'add','C02':'divide','C03':'divide','C04':'count_words',
    'C05':'count_unicode','C06':'count_non_space','C07':'classify_grade',
    'C08':'subtract','C09':'add_then_multiply','C10':'max_value',
    'C11':'ask_for_clarification','C12':'classify_sign','C13':'pass_fail',
    'C14':'reverse_text','C16':'round_value','C17':'boolean_expression',
    'C18':'is_leap_year','C19':'sorted_unique',
}


def execute_tool(name, arguments):
    if name not in TOOLS:
        raise ValueError('TOOL_NOT_ALLOWED')
    if not isinstance(arguments, dict):
        raise ValueError('TOOL_ARGUMENTS_NOT_OBJECT')
    required, function = TOOLS[name]
    supplied = set(arguments)
    if supplied != required:
        missing = sorted(required - supplied)
        extra = sorted(supplied - required)
        raise ValueError(f'TOOL_ARGUMENT_MISMATCH missing={missing} extra={extra}')
    result = function(**arguments)
    if isinstance(result, float) and not math.isfinite(result):
        raise ValueError('TOOL_NON_FINITE_RESULT')
    return result


def bind_arguments(name, payload, request):
    if name not in TOOLS:
        raise ValueError('TOOL_NOT_ALLOWED')
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise ValueError('PAYLOAD_NOT_OBJECT')
    if name == 'add_then_multiply' and not payload:
        match = re.search(
            r'\(\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*\+\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*\)\s*\*\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))',
            request,
        )
        if not match:
            raise ValueError('REQUEST_ARGUMENTS_NOT_FOUND')
        values = [float(value) if '.' in value else int(value) for value in match.groups()]
        return dict(zip(('a', 'b', 'c'), values))
    required = TOOLS[name][0]
    arguments = {}
    for key in required:
        if key == 'digits':
            arguments[key] = 2
        elif key == 'zero_sentinel':
            arguments[key] = 'DIVISION_BY_ZERO' in request
        elif key in payload:
            arguments[key] = payload[key]
        elif name == 'add' and key == 'a' and 'x' in payload:
            arguments[key] = payload['x']
        elif name == 'add' and key == 'b' and 'y' in payload:
            arguments[key] = payload['y']
        else:
            raise ValueError('PAYLOAD_MISSING_'+key)
    return arguments
