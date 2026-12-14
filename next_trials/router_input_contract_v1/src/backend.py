from __future__ import annotations
import json
import os
import shutil
import subprocess
import sys
import time
import re
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

@dataclass
class Reply:
    content: str
    usage: dict


class GeminiAPIError(RuntimeError):
    """Gemini HTTP failure with the provider's safe diagnostic response."""

    def __init__(self,status,reason,detail,retry_after=None):
        super().__init__(f'Gemini API HTTP {status} {reason}: {detail}')
        self.status=status
        self.retry_after=retry_after


class GeminiQuotaExhausted(GeminiAPIError):
    """Non-transient Gemini quota exhaustion that should stop an experiment."""


class GroqAPIError(RuntimeError):
    """Groq HTTP failure with the provider's diagnostic response."""

    def __init__(self,status,reason,detail,retry_after=None):
        super().__init__(f'Groq API HTTP {status} {reason}: {detail}')
        self.status=status
        self.detail=detail
        self.retry_after=retry_after


class GroqQuotaExhausted(GroqAPIError):
    """Non-transient Groq daily quota exhaustion."""


class GroqResponseError(ValueError):
    """Preserve observed usage for refusal/incomplete Chat Completions."""

    def __init__(self,message,data,usage,*,rejected=False,incomplete=False):
        super().__init__(message)
        self.raw_response=json.dumps(data,ensure_ascii=False)
        self.usage=usage
        self.request_rejected=rejected
        self.format_repairable=incomplete and not rejected


def _is_non_transient_quota_error(error: GeminiAPIError) -> bool:
    if error.status != 429:
        return False
    detail=str(error).lower()
    markers=(
        'perday', 'per day', 'daily', 'requests_per_day',
        'generate_requests_per_model_per_day', 'limit: 0', 'limit=0',
    )
    return any(marker in detail for marker in markers)


def _gemini_error(error: HTTPError) -> GeminiAPIError:
    raw=error.read().decode('utf-8',errors='replace')[:4000]
    detail=raw
    try:
        payload=json.loads(raw) if raw else {}
        provider_error=payload.get('error',payload) if isinstance(payload,dict) else payload
        if isinstance(provider_error,dict):
            detail=provider_error.get('message') or json.dumps(provider_error,ensure_ascii=False)
        elif isinstance(provider_error,list):
            messages=[]
            for item in provider_error:
                if isinstance(item,dict):
                    messages.append(str(item.get('message') or item.get('error') or json.dumps(item,ensure_ascii=False)))
                else:
                    messages.append(str(item))
            detail='; '.join(messages) or 'empty error list'
    except json.JSONDecodeError:
        pass
    retry_after=None
    match=re.search(r"['\"]retryDelay['\"]\s*:\s*['\"]([0-9]+(?:\.[0-9]+)?)s['\"]",raw)
    if match:
        retry_after=float(match.group(1))
    elif error.headers:
        value=error.headers.get('Retry-After')
        try:retry_after=float(value) if value is not None else None
        except ValueError:retry_after=None
    return GeminiAPIError(error.code,error.reason,detail or 'no response body',retry_after)


def _groq_error(error: HTTPError) -> GroqAPIError:
    raw=error.read().decode('utf-8',errors='replace')[:4000]
    configured_key=os.environ.get('GROQ_API_KEY')
    if configured_key:raw=raw.replace(configured_key,'[REDACTED]')
    detail=raw;code=None
    try:
        payload=json.loads(raw) if raw else {}
        provider_error=payload.get('error',payload) if isinstance(payload,dict) else payload
        if isinstance(provider_error,dict):
            detail=provider_error.get('message') or json.dumps(provider_error,ensure_ascii=False)
            code=provider_error.get('code') or provider_error.get('type')
    except json.JSONDecodeError:
        pass
    retry_after=None
    if error.headers:
        value=error.headers.get('Retry-After') or error.headers.get('retry-after')
        try:retry_after=float(value) if value is not None else None
        except ValueError:retry_after=None
    if retry_after is None:
        match=re.search(r'(?:try again in|retry after)\s*(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m)?(?:(\d+(?:\.\d+)?)s)?',raw,re.I)
        if match and any(match.groups()):
            hours=float(match.group(1) or 0)
            minutes=float(match.group(2) or 0)
            seconds=float(match.group(3) or 0)
            retry_after=hours*3600+minutes*60+seconds
    parsed=GroqAPIError(error.code,error.reason,detail or 'no response body',retry_after)
    parsed.error_code=code
    parsed.request_rejected=code in ('invalid_prompt','content_policy_violation','content_filter','prompt_rejected')
    return parsed


def _openai_message_content(data) -> str:
    """Extract text from OpenAI-compatible object or content-part responses."""
    choices=data.get('choices') if isinstance(data,dict) else None
    if not isinstance(choices,list) or not choices:
        raise RuntimeError('OpenAI-compatible response has no choices array.')
    choice=choices[0]
    if not isinstance(choice,dict):
        raise RuntimeError('OpenAI-compatible response choice is not an object.')
    message=choice.get('message')
    if isinstance(message,list):
        # Some compatibility responses expose message parts directly.
        parts=message
    elif isinstance(message,dict):
        content=message.get('content')
        if isinstance(content,str) and content.strip():
            return content
        parts=content if isinstance(content,list) else []
    else:
        parts=[]
    texts=[]
    for part in parts:
        if isinstance(part,str):
            texts.append(part)
        elif isinstance(part,dict):
            value=part.get('text',part.get('content'))
            if isinstance(value,str):
                texts.append(value)
    if texts:
        return ''.join(texts)
    raise RuntimeError('OpenAI-compatible response contains no textual message content.')

class SharedBackend:
    """OpenAI-compatible local API or persistent llama_cpp GGUF; no BBS modification."""
    def __init__(self, config_path=None):
        self.config_path=config_path
        self._models={}
        self._ollama_commands=[]
        self._last_gemini_request_at=None

    def _emit_event(self,event,**fields):
        """Optional instrumentation, with no request headers, body or credentials."""
        sink=getattr(self,'event_sink',None)
        if sink is not None:sink({'event':event,**fields})

    def _wait_for_gemini_slot(self,spec):
        rpm=float(spec.get('requests_per_minute',10))
        if rpm<=0:
            raise ValueError('requests_per_minute must be positive')
        minimum=float(spec.get('gemini_min_interval_seconds',60.0/rpm))
        now=time.monotonic()
        waited=0.0
        if self._last_gemini_request_at is not None:
            remaining=minimum-(now-self._last_gemini_request_at)
            if remaining>0:
                time.sleep(remaining)
                waited=remaining
        self._last_gemini_request_at=time.monotonic()
        return waited

    @staticmethod
    def _usage_with_telemetry(usage,provider_requests=1,provider_latency_ms=0.0,rate_limit_wait_ms=0.0,retry_wait_ms=0.0):
        value=dict(usage or {})
        value.update({'_provider_request_count':provider_requests,'_provider_latency_ms':provider_latency_ms,'_rate_limit_wait_ms':rate_limit_wait_ms,'_retry_wait_ms':retry_wait_ms})
        return value

    def _is_ollama_available(self):
        return shutil.which('ollama') is not None

    def _is_ollama_server_ready(self, spec):
        base=spec.get('base_url','http://127.0.0.1:11434').rstrip('/')
        try:
            req=Request(base+'/api/tags',method='GET')
            with urlopen(req,timeout=3) as response:
                return response.status == 200
        except Exception:
            return False

    def _ensure_ollama_ready(self, spec):
        if spec.get('provider', 'ollama') != 'ollama':
            return
        ollama_path=shutil.which('ollama')
        if not ollama_path and not self._is_ollama_available():
            raise RuntimeError('Ollama is not installed or not on PATH; install Ollama and retry.')
        if not self._is_ollama_server_ready(spec):
            cmd=[ollama_path or 'ollama','serve']
            self._ollama_commands.append(cmd)
            subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
            for _ in range(50):
                if self._is_ollama_server_ready(spec):
                    break
                time.sleep(0.2)
            if not self._is_ollama_server_ready(spec):
                raise RuntimeError('Ollama server did not become ready on localhost.')
        model=spec.get('model','llama3.2:3b')
        try:
            req=Request(spec.get('base_url','http://127.0.0.1:11434').rstrip('/')+'/api/tags',method='GET')
            with urlopen(req,timeout=10) as response:
                tags=json.load(response).get('models',[])
        except Exception:
            tags=[]
        installed={m.get('name') for m in tags}
        if model not in installed:
            cmd=[ollama_path or 'ollama','pull',model]
            self._ollama_commands.append(cmd)
            subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

    def check_gemini_model(self, spec):
        """Fail fast if the configured key cannot retrieve the Gemini model."""
        key=os.environ.get('GEMINI_API_KEY') or os.environ.get('GOOGLE_API_KEY')
        if not key:
            raise RuntimeError('Gemini API key is not configured; set GEMINI_API_KEY or GOOGLE_API_KEY.')
        base=spec.get('base_url','https://generativelanguage.googleapis.com/v1beta/openai').rstrip('/')
        model=spec.get('model','gemini-3.5-flash-lite')
        req=Request(base+'/models/'+model,headers={'Authorization':'Bearer '+key,'Accept':'application/json'},method='GET')
        try:
            with urlopen(req,timeout=spec.get('timeout',30)) as response:
                data=json.load(response)
        except HTTPError as error:
            raise _gemini_error(error) from error
        return data

    def check_groq_model(self,spec):
        """Fail fast if the Groq key or requested model is unavailable."""
        key=os.environ.get('GROQ_API_KEY')
        if not key:
            raise RuntimeError('Groq API key is not configured; set GROQ_API_KEY.')
        base=spec.get('base_url','https://api.groq.com/openai/v1').rstrip('/')
        model=spec.get('model','llama-3.3-70b-versatile')
        req=Request(
            base+'/models/'+quote(model,safe='/'),
            headers={
                'Authorization':'Bearer '+key,
                'Accept':'application/json',
                'User-Agent':spec.get('user_agent','Groq/Python 1.0.0'),
            },
            method='GET',
        )
        try:
            with urlopen(req,timeout=spec.get('timeout',30)) as response:
                return json.load(response)
        except HTTPError as error:
            raise _groq_error(error) from error

    def list_groq_models(self,spec=None):
        """Return models visible to the configured Groq project."""
        spec=spec or {}
        key=os.environ.get('GROQ_API_KEY')
        if not key:raise RuntimeError('Groq API key is not configured; set GROQ_API_KEY.')
        base=spec.get('base_url','https://api.groq.com/openai/v1').rstrip('/')
        req=Request(base+'/models',headers={'Authorization':'Bearer '+key,'Accept':'application/json','User-Agent':spec.get('user_agent','Groq/Python 1.0.0')},method='GET')
        try:
            with urlopen(req,timeout=spec.get('timeout',30)) as response:return json.load(response)
        except HTTPError as error:raise _groq_error(error) from error

    def generate(self, spec, messages, temperature=0.0, max_tokens=256, timeout=None, response_schema=None):
        provider=spec.get('provider','ollama')
        if provider=='openai':
            from src.openai_backend import generate
            content,usage=generate(spec,messages,temperature,max_tokens,timeout,response_schema,self._emit_event)
            return Reply(content=content,usage=usage)
        if provider=='llama_cpp':
            from llama_cpp import Llama
            path=spec['model_path']
            key=(path,int(spec.get('n_ctx',8192)),int(spec.get('n_gpu_layers',0)),int(spec.get('n_threads',0)),int(spec.get('n_batch',512)))
            if key not in self._models:
                kwargs={'model_path':path,'n_ctx':key[1],'n_gpu_layers':key[2],'n_batch':key[4],'verbose':False}
                if key[3]>0:kwargs['n_threads']=key[3]
                self._models[key]=Llama(**kwargs)
            kwargs={}
            if response_schema:
                kwargs['response_format']={'type':'json_object','schema':response_schema}
            started=time.perf_counter();data=self._models[key].create_chat_completion(messages=messages,temperature=temperature,max_tokens=max_tokens,**kwargs)
            usage=self._usage_with_telemetry(data.get('usage'),provider_latency_ms=(time.perf_counter()-started)*1000)
            return Reply(content=_openai_message_content(data),usage=usage)

        if provider=='ollama':
            self._ensure_ollama_ready(spec)
            base=spec.get('base_url','http://127.0.0.1:11434').rstrip('/')
            body={'model':spec.get('model','llama3.2:3b'),'messages':messages,'stream':False,'options':{'temperature':temperature,'num_predict':max_tokens}}
            for option in ('num_ctx','seed','top_p'):
                if option in spec:body['options'][option]=spec[option]
            if response_schema:
                body['format']=response_schema
            req=Request(base+'/api/chat',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'},method='POST')
            started=time.perf_counter()
            with urlopen(req,timeout=timeout or spec.get('timeout',180)) as response:
                data=json.load(response)
            content=data.get('message',{}).get('content') or ''
            usage={'prompt_tokens':data.get('prompt_eval_count'), 'completion_tokens':data.get('eval_count'), 'total_tokens':(data.get('prompt_eval_count') or 0)+(data.get('eval_count') or 0)}
            usage=self._usage_with_telemetry(usage,provider_latency_ms=(time.perf_counter()-started)*1000)
            usage.update(_effective_settings={k:v for k,v in body.items() if k!='messages'},
                         _response_model_id=data.get('model'),
                         _response_settings={'done':data.get('done'),'done_reason':data.get('done_reason'),
                                             'temperature_confirmed':None,'response_format_confirmed':None})
            return Reply(content=content,usage=usage)

        if provider=='gemini':
            key=os.environ.get('GEMINI_API_KEY') or os.environ.get('GOOGLE_API_KEY')
            if not key:
                raise RuntimeError('Gemini API key is not configured; set GEMINI_API_KEY or GOOGLE_API_KEY.')
            base=spec.get('base_url','https://generativelanguage.googleapis.com/v1beta/openai').rstrip('/')
            body={'model':spec.get('model','gemini-3.5-flash-lite'),'messages':messages,'temperature':temperature,'max_tokens':max_tokens}
            if response_schema:
                body['response_format']={'type':'json_schema','json_schema':{'name':'structured_reply','schema':response_schema,'strict':True}}
            headers={
                'Content-Type':'application/json',
                'Authorization':'Bearer '+key,
                'Accept':'application/json',
            }
            req=Request(base+'/chat/completions',data=json.dumps(body).encode(),headers=headers,method='POST')
            retries=int(spec.get('max_retries',5))
            rate_wait=retry_wait=provider_latency=0.0
            for attempt in range(retries+1):
                rate_wait+=self._wait_for_gemini_slot(spec)
                started=time.perf_counter()
                try:
                    with urlopen(req,timeout=timeout or spec.get('timeout',180)) as response:
                        data=json.load(response)
                    provider_latency+=time.perf_counter()-started
                    break
                except HTTPError as error:
                    provider_latency+=time.perf_counter()-started
                    gemini_error=_gemini_error(error)
                    if _is_non_transient_quota_error(gemini_error):
                        print(
                            f'[gemini] non-transient quota exhaustion: {gemini_error}',
                            file=sys.stderr,flush=True,
                        )
                        raise GeminiQuotaExhausted(
                            gemini_error.status,
                            error.reason,
                            str(gemini_error),
                            gemini_error.retry_after,
                        ) from error
                    if gemini_error.status not in (429,503) or attempt>=retries:
                        raise gemini_error from error
                    fallback=min(60.0,2.0**attempt)
                    maximum=float(spec.get('max_retry_delay_seconds',60.0))
                    if maximum<=0:
                        raise ValueError('max_retry_delay_seconds must be positive')
                    requested=max(gemini_error.retry_after or fallback,fallback)
                    delay=min(requested,maximum)
                    print(
                        f'[gemini] HTTP {gemini_error.status}; retry '
                        f'{attempt+1}/{retries} in {delay:.1f}s '
                        f'(provider requested {requested:.1f}s)',
                        file=sys.stderr,flush=True,
                    )
                    time.sleep(delay);retry_wait+=delay
            usage=self._usage_with_telemetry(data.get('usage'),provider_requests=attempt+1,provider_latency_ms=provider_latency*1000,rate_limit_wait_ms=rate_wait*1000,retry_wait_ms=retry_wait*1000)
            return Reply(content=_openai_message_content(data),usage=usage)

        if provider=='groq':
            key=os.environ.get('GROQ_API_KEY')
            if not key:
                raise RuntimeError('Groq API key is not configured; set GROQ_API_KEY.')
            base=spec.get('base_url','https://api.groq.com/openai/v1').rstrip('/')
            if base!='https://api.groq.com/openai/v1':raise ValueError('Groq credentials may only be sent to the official API endpoint')
            completion_tokens=max(int(max_tokens),int(spec.get('minimum_completion_tokens',0)))
            body={'model':spec.get('model','openai/gpt-oss-120b'),'messages':messages,'temperature':temperature,'max_completion_tokens':completion_tokens}
            if 'top_p' in spec:body['top_p']=spec['top_p']
            if spec.get('reasoning_effort'):
                body['reasoning_effort']=spec['reasoning_effort']
            if 'include_reasoning' in spec:
                body['include_reasoning']=bool(spec['include_reasoning'])
            if response_schema and spec.get('use_response_format',False):
                from src.response_contracts import ensure_strict_schema
                ensure_strict_schema(response_schema)
                body['response_format']={'type':'json_schema','json_schema':{'name':'function_reply','schema':response_schema,'strict':bool(spec.get('strict_schema',True))}}
            elif response_schema and spec.get('use_json_object',True):
                body['response_format']={'type':'json_object'}
            applied=dict(body);applied.pop('messages')
            applied['endpoint']=base+'/chat/completions'
            req=Request(
                base+'/chat/completions',
                data=json.dumps(body).encode(),
                headers={
                    'Content-Type':'application/json',
                    'Authorization':'Bearer '+key,
                    'Accept':'application/json',
                    'User-Agent':spec.get('user_agent','Groq/Python 1.0.0'),
                },
                method='POST',
            )
            retries=int(spec.get('max_retries',5))
            retry_wait=provider_latency=0.0
            # Pace every logical Groq call, including planner/executor/validator.
            request_delay=max(4.0,float(spec.get('groq_request_delay_seconds',4.0)))
            wait_started=time.perf_counter()
            time.sleep(request_delay)
            self._emit_event('rate_limit_wait',duration_ms=(time.perf_counter()-wait_started)*1000)
            for attempt in range(retries+1):
                started=time.perf_counter()
                self._emit_event('http_request_started',provider='groq',attempt=attempt+1,request_settings=applied)
                try:
                    with urlopen(req,timeout=timeout or spec.get('timeout',180)) as response:
                        data=json.load(response)
                    provider_latency+=time.perf_counter()-started
                    self._emit_event('http_request_finished',provider='groq',attempt=attempt+1,duration_ms=(time.perf_counter()-started)*1000,response_model_id=data.get('model'))
                    break
                except HTTPError as error:
                    provider_latency+=time.perf_counter()-started
                    groq_error=_groq_error(error)
                    self._emit_event('http_request_failed',provider='groq',attempt=attempt+1,status=error.code,error_code=groq_error.error_code,duration_ms=(time.perf_counter()-started)*1000)
                    detail=str(groq_error).lower()
                    quota_limited=groq_error.status==429 and any(marker in detail for marker in ('requests per day','rpd','daily limit','tokens per day','tpd'))
                    max_quota_retry=float(spec.get('max_quota_retry_seconds',600.0))
                    if quota_limited and (groq_error.retry_after is None or groq_error.retry_after>max_quota_retry):
                        print(f'[groq] non-transient quota exhaustion: {groq_error}',file=sys.stderr,flush=True)
                        raise GroqQuotaExhausted(groq_error.status,error.reason,groq_error.detail,groq_error.retry_after) from error
                    if groq_error.status not in (429,500,502,503,504) or attempt>=retries:
                        raise groq_error from error
                    fallback=min(60.0,2.0**attempt)
                    maximum=float(spec.get('max_retry_delay_seconds',60.0))
                    if maximum<=0:raise ValueError('max_retry_delay_seconds must be positive')
                    requested=max(groq_error.retry_after or fallback,fallback)
                    # A 429 Retry-After is a minimum: capping it retries too early.
                    delay=max(4.0,requested if groq_error.status==429 else min(requested,maximum))
                    print(f'[groq] HTTP {groq_error.status}; retry {attempt+1}/{retries} in {delay:.1f}s (provider requested {requested:.1f}s)',file=sys.stderr,flush=True)
                    wait_started=time.perf_counter()
                    self._emit_event('retry_wait_started',reason='http_'+str(groq_error.status),requested_wait_ms=delay*1000)
                    time.sleep(delay);retry_wait+=delay
                    self._emit_event('retry_wait',reason='http_'+str(groq_error.status),duration_ms=(time.perf_counter()-wait_started)*1000)
                except Exception:
                    self._emit_event('http_request_failed',attempt=attempt+1,status=None,duration_ms=(time.perf_counter()-started)*1000)
                    raise
            usage=self._usage_with_telemetry(data.get('usage'),provider_requests=attempt+1,provider_latency_ms=provider_latency*1000,rate_limit_wait_ms=request_delay*1000,retry_wait_ms=retry_wait*1000)
            choice=(data.get('choices') or [{}])[0]
            finish=choice.get('finish_reason');message=choice.get('message') or {}
            usage.update(_effective_settings=applied,_response_model_id=data.get('model'),
                         _response_settings={'finish_reason':finish,'response_format_requested':body.get('response_format'),
                                             'response_format_confirmed':None,'temperature_confirmed':None},
                         _response_structure={'id':data.get('id'),'model':data.get('model'),'finish_reason':finish,
                                              'message_role':message.get('role') if isinstance(message,dict) else None})
            if (isinstance(message,dict) and message.get('refusal')) or finish=='content_filter':
                raise GroqResponseError('Groq explicitly refused the request',data,usage,rejected=True)
            if finish=='length':raise GroqResponseError('Groq output limit reached',data,usage,incomplete=True)
            return Reply(content=_openai_message_content(data),usage=usage)

        base=spec.get('base_url','http://127.0.0.1:1234/v1').rstrip('/')
        body={'model':spec['model'],'messages':messages,'temperature':temperature,'max_tokens':max_tokens}
        if response_schema and spec.get('use_response_format',False):
            body['response_format']={'type':'json_schema','json_schema':{'name':'structured_reply','schema':response_schema,'strict':True}}
        req=Request(base+'/chat/completions',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'},method='POST')
        started=time.perf_counter()
        with urlopen(req,timeout=timeout or spec.get('timeout',180)) as response:
            data=json.load(response)
        usage=self._usage_with_telemetry(data.get('usage'),provider_latency_ms=(time.perf_counter()-started)*1000)
        return Reply(content=data['choices'][0]['message'].get('content') or '',usage=usage)

    def close(self):
        for model in self._models.values():
            if hasattr(model,'close'):model.close()
        self._models.clear()
