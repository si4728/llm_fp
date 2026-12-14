#!/usr/bin/env python3
"""Test Gemini model access and one minimal OpenAI-compatible chat call."""
from __future__ import annotations

import argparse
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"


def request_json(url: str, key: str, *, body: dict | None = None, timeout: int = 30):
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    data = None
    method = "GET"
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
        method = "POST"
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            return response.status, json.loads(raw) if raw else {}
    except HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            detail = {"raw": raw[:2000]}
        return error.code, detail


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--timeout", type=int, default=30)
    args = parser.parse_args()

    # Prefer the variable named specifically for Gemini to avoid accidentally
    # selecting an unrelated Google API key.
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        print("BLOCKED: GEMINI_API_KEY 또는 GOOGLE_API_KEY를 설정하세요.", file=sys.stderr)
        return 2

    base = args.base_url.rstrip("/")
    model_url = f"{base}/models/{args.model}"
    chat_url = f"{base}/chat/completions"

    try:
        model_status, model_result = request_json(model_url, key, timeout=args.timeout)
        print(json.dumps({"test": "model_access", "url": model_url,
                          "status": model_status, "response": model_result},
                         ensure_ascii=False, indent=2))
        if model_status != 200:
            print("모델 조회 실패: 채팅 호출을 중단합니다.", file=sys.stderr)
            return 1

        chat_status, chat_result = request_json(
            chat_url,
            key,
            body={
                "model": args.model,
                "messages": [{"role": "user", "content": "Reply with exactly: OK"}],
                "temperature": 0,
                "max_tokens": 8,
            },
            timeout=args.timeout,
        )
        content = None
        if chat_status == 200:
            try:
                content = chat_result["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError):
                pass
        safe_result = {"content": content, "usage": chat_result.get("usage")}
        if chat_status != 200:
            safe_result = chat_result
        print(json.dumps({"test": "chat_completion", "url": chat_url,
                          "status": chat_status, "response": safe_result},
                         ensure_ascii=False, indent=2))
        return 0 if chat_status == 200 else 1
    except URLError as error:
        print(json.dumps({"test": "network", "error": str(error.reason)},
                         ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
