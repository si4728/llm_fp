#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
import argparse
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))

from src.backend import GroqAPIError,SharedBackend


def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument('--list-models',action='store_true')
    args=parser.parse_args()
    parser.error('Groq is reference-only; no connection/model calls. Use the OpenAI workflow in PAPER_FINAL_RUN_GUIDE.md')
    if not os.environ.get('GROQ_API_KEY'):
        print('BLOCKED: set GROQ_API_KEY first.',file=sys.stderr)
        return 2
    model=os.environ.get('GROQ_MODEL','openai/gpt-oss-120b')
    spec={'provider':'groq','model':model,'base_url':'https://api.groq.com/openai/v1','timeout':30,'max_retries':1,'max_retry_delay_seconds':10,'use_json_object':False,'reasoning_effort':'low','include_reasoning':False,'minimum_completion_tokens':512}
    backend=SharedBackend()
    try:
        if args.list_models:
            data=backend.list_groq_models(spec)
            models=sorted(item.get('id') for item in data.get('data',[]) if item.get('id'))
            print(json.dumps({'groq_models':models},ensure_ascii=False,indent=2))
            return 0
        info=backend.check_groq_model(spec)
        reply=backend.generate(spec,[{'role':'system','content':'Return only JSON.'},{'role':'user','content':'Return {"status":"ok"}.'}],max_tokens=512,response_schema={'type':'object'})
        print(json.dumps({'groq_connection':'ok','model':info.get('id',model),'response':reply.content},ensure_ascii=False))
        return 0
    except GroqAPIError as error:
        print(json.dumps({'groq_connection':'failed','error':str(error)},ensure_ascii=False),file=sys.stderr)
        return 1
    finally:
        backend.close()


if __name__=='__main__':raise SystemExit(main())
