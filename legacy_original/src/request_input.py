from __future__ import annotations


def user_input(request, payload=None, **extra):
    """Build the LLM-visible input, omitting payload when a case is request-only."""
    message = {'request': request}
    if payload is not None:
        message['payload'] = payload
    message.update(extra)
    return message


def case_data(case):
    """Separate LLM-visible payload from hidden data used only by the oracle."""
    return case['request'], case.get('payload'), case.get('oracle_payload', case.get('payload', {}))


def oracle_case_id(case):
    """Return the hidden base function ID used by held-out case variants."""
    return case.get('oracle_case_id', case['case_id'])
