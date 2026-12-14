"""OpenAI Responses transport with explicit credentials and measured retry events.

No SDK dependency, provider fallback, fixed Groq pacing, or credential persistence.
"""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import math
import os
import random
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from src.response_contracts import ensure_strict_schema


class OpenAIAPIError(RuntimeError):
    def __init__(self, status, code, detail):
        self.status, self.code = status, code
        super().__init__(redact(f'OpenAI API HTTP {status} ({code or "unknown"}): {detail}'))


class OpenAIFatalError(OpenAIAPIError):
    """Authentication, access, billing or request configuration requires a fix."""


class OpenAIPromptRejected(OpenAIAPIError):
    """Provider rejected this input: retain failure, never automatically resend it."""
    request_rejected = True


class OpenAIResponseError(ValueError):
    """Incomplete, refused, or otherwise unusable response; never grade as complete."""


def redact(value):
    value = str(value)
    key = os.environ.get('OPENAI_API_KEY')
    if key: value = value.replace(key, '[REDACTED]')
    value = re.sub(r'\bsk-[A-Za-z0-9_-]{8,}', '[REDACTED]', value)
    return re.sub(r'(?i)Bearer\s+[^\s"\',}]+', 'Bearer [REDACTED]', value)


def retry_after(headers):
    """Accept delta seconds, HTTP dates, and the SDK-compatible millisecond header."""
    if not headers: return None
    delays = []
    for field, scale in (('Retry-After', 1), ('retry-after-ms', 0.001)):
        value = headers.get(field)
        if value is None: continue
        try:
            delay = float(value)*scale
        except (ValueError, TypeError):
            if field != 'Retry-After': continue
            try:
                target = parsedate_to_datetime(value)
                if target.tzinfo is None: target = target.replace(tzinfo=timezone.utc)
                delay = (target-datetime.now(timezone.utc)).total_seconds()
            except (ValueError, TypeError, OverflowError): continue
        if math.isfinite(delay): delays.append(max(0, delay))
    return max(delays) if delays else None


def http_error(error):
    raw = redact(error.read().decode('utf-8', errors='replace')[:4000])
    code, detail = None, raw or 'no response body'
    try:
        payload = json.loads(raw)
        item = payload.get('error', payload) if isinstance(payload, dict) else {}
        if isinstance(item, dict):
            code = item.get('code') or item.get('type')
            detail = item.get('message') or detail
    except json.JSONDecodeError: pass
    fatal_codes = {'insufficient_quota', 'quota_exceeded', 'billing_hard_limit_reached',
                   'billing_not_active', 'organization_usage_limit_exceeded',
                   'project_usage_limit_exceeded', 'invalid_api_key', 'model_not_found'}
    fatal = error.code in (400, 401, 403, 404, 422) or code in fatal_codes
    cls = OpenAIPromptRejected if error.code==400 and code=='invalid_prompt' else OpenAIFatalError if fatal else OpenAIAPIError
    return cls(error.code, code, detail)


def response_text(data):
    if data.get('status') != 'completed':
        reason = (data.get('incomplete_details') or {}).get('reason') or (data.get('error') or {}).get('code')
        if reason=='invalid_prompt':
            raise OpenAIPromptRejected(400,reason,(data.get('error') or {}).get('message','Provider rejected input'))
        error=OpenAIResponseError(redact(f'OpenAI response status={data.get("status")}; reason={reason}'))
        error.format_repairable=data.get('status')=='incomplete' and reason=='max_output_tokens'
        raise error
    parts = []
    for item in data.get('output', []):
        if item.get('type') != 'message': continue
        for part in item.get('content', []):
            if part.get('type') == 'refusal':
                error=OpenAIResponseError('OpenAI response refused the request')
                error.request_rejected=True
                raise error
            if part.get('type') == 'output_text' and isinstance(part.get('text'), str):
                parts.append(part['text'])
    if not parts or not ''.join(parts).strip():
        raise OpenAIResponseError('OpenAI completed response contains no output_text')
    return ''.join(parts)


def generate(spec, messages, temperature=0.0, max_tokens=256, timeout=None,
             response_schema=None, emit=lambda *args, **kwargs: None):
    key = os.environ.get('OPENAI_API_KEY', '').strip()
    if not key: raise RuntimeError('OPENAI_API_KEY is required in the launching terminal')
    if not spec.get('model'): raise ValueError('OpenAI requires an explicit model ID; no fallback')
    if spec.get('api','responses')!='responses': raise ValueError('OpenAI provider uses the Responses API')
    base = spec.get('base_url', 'https://api.openai.com/v1').rstrip('/')
    parsed = urlsplit(base)
    if parsed.scheme != 'https' or parsed.netloc != 'api.openai.com' or parsed.path != '/v1':
        raise ValueError('OpenAI provider requires https://api.openai.com/v1')
    body = dict(model=spec['model'], input=messages, store=False,
                max_output_tokens=max(int(max_tokens), int(spec.get('minimum_completion_tokens', 512))))
    if spec.get('reasoning_effort') is not None:
        body['reasoning'] = {'effort': spec['reasoning_effort']}
    # Sampling parameters are model dependent. Do not send an unsupported
    # temperature or pretend the requested legacy value was applied.
    if spec.get('send_temperature', False):
        if spec['model'].startswith('gpt-6') and spec.get('reasoning_effort')!='none':
            raise OpenAIFatalError(None,'unsupported_sampling_configuration','GPT-6 sampling parameters require reasoning_effort=none')
        value=spec.get('temperature',temperature)
        if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=2:
            raise OpenAIFatalError(None,'invalid_temperature','temperature must be a finite number between 0 and 2')
        body['temperature'] = value
    text = {}
    if spec.get('verbosity'): text['verbosity'] = spec['verbosity']
    if response_schema and spec.get('use_response_format', False):
        if spec.get('strict_schema',False):
            try:ensure_strict_schema(response_schema)
            except ValueError as error:raise OpenAIFatalError(None,'invalid_json_schema_local',str(error)) from None
        text['format'] = dict(type='json_schema', name='function_reply',
                              schema=response_schema, strict=bool(spec.get('strict_schema', False)))
    elif response_schema and spec.get('use_json_object', False):
        text['format'] = {'type': 'json_object'}
    if text: body['text'] = text
    settings = {k:v for k,v in body.items() if k != 'input'}
    settings['endpoint'] = base+'/responses'
    settings['temperature'] = body.get('temperature')
    req = Request(base+'/responses', data=json.dumps(body, ensure_ascii=False, allow_nan=False).encode(),
                  headers={'Content-Type':'application/json', 'Authorization':'Bearer '+key,
                           'Accept':'application/json'}, method='POST')
    retries = int(spec.get('max_retries', 5))
    if retries < 0: raise ValueError('max_retries must be nonnegative')
    fallback_max = float(spec.get('max_retry_delay_seconds', 60))
    jitter = float(spec.get('retry_jitter_seconds', 0.25))
    pacing = float(spec.get('openai_request_delay_seconds', 0))
    if not all(math.isfinite(v) for v in (fallback_max, jitter, pacing)) or fallback_max <= 0 or min(jitter, pacing)<0:
        raise ValueError('Invalid OpenAI delay settings')
    rate_wait = retry_wait = provider_latency = 0.0
    if pacing:
        start = time.perf_counter(); time.sleep(pacing)
        rate_wait = (time.perf_counter()-start)*1000
        emit('rate_limit_wait', provider='openai', duration_ms=rate_wait)
    for attempt in range(1, retries+2):
        start = time.perf_counter()
        emit('http_request_started', provider='openai', attempt=attempt, request_settings=settings)
        requested = None
        try:
            with urlopen(req, timeout=timeout or spec.get('timeout', 180)) as response:
                data = json.load(response)
                request_id = response.headers.get('x-request-id')
            duration = (time.perf_counter()-start)*1000; provider_latency += duration
            emit('http_request_finished', provider='openai', attempt=attempt, duration_ms=duration,
                 request_id=request_id, response_model_id=data.get('model'), response_status=data.get('status'))
            break
        except HTTPError as error:
            duration = (time.perf_counter()-start)*1000; provider_latency += duration
            requested = retry_after(error.headers)
            failure = http_error(error)
            emit('http_request_failed', provider='openai', attempt=attempt, status=error.code,
                 error_code=failure.code, duration_ms=duration)
            if isinstance(failure, OpenAIFatalError) or error.code not in (408, 409, 429, 500, 502, 503, 504) or attempt>retries:
                raise failure from None
            reason = 'http_'+str(error.code)
        except (URLError, TimeoutError, ConnectionError) as error:
            duration = (time.perf_counter()-start)*1000; provider_latency += duration
            emit('http_request_failed', provider='openai', attempt=attempt, status=None,
                 error_type=type(error).__name__, duration_ms=duration)
            if attempt>retries:
                raise OpenAIAPIError(None, type(error).__name__, redact(error)) from None
            reason = 'connection_error'
        # Retry-After is a minimum, even when larger than the fallback cap.
        delay = max(min(fallback_max, 2.0**(attempt-1)), requested or 0)+random.uniform(0, jitter)
        emit('retry_wait_started', provider='openai', reason=reason, planned_wait_ms=delay*1000)
        print(f'[openai] {reason}; retry {attempt}/{retries} in {delay:.1f}s', file=sys.stderr, flush=True)
        start = time.perf_counter(); time.sleep(delay)
        waited = (time.perf_counter()-start)*1000; retry_wait += waited
        emit('retry_wait', provider='openai', reason=reason, duration_ms=waited)
    usage = dict(data.get('usage') or {})
    usage.update(prompt_tokens=usage.get('input_tokens'), completion_tokens=usage.get('output_tokens'),
                 _provider_request_count=attempt, _provider_latency_ms=provider_latency,
                 _rate_limit_wait_ms=rate_wait, _retry_wait_ms=retry_wait,
                 _effective_settings=settings, _response_model_id=data.get('model'), _request_id=request_id)
    usage['_response_settings']={'temperature':data.get('temperature'),'top_p':data.get('top_p'),
        'reasoning_effort':(data.get('reasoning') or {}).get('effort'),
        'output_format':((data.get('text') or {}).get('format') or {}).get('type')}
    try:
        content=response_text(data)
    except (OpenAIResponseError,OpenAIPromptRejected) as error:
        # A completed HTTP request can still be incomplete/refused. Preserve
        # known billed usage without accepting partial output as a final answer.
        error.usage=usage
        error.raw_response=redact(json.dumps(data,ensure_ascii=False))
        raise
    return content, usage
