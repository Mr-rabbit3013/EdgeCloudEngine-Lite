#!/usr/bin/env python3
"""AI 聚合平台 Chat Completions Demo

与 aggregator_glm52_demo_requests.py 使用同一套 HTTP 逻辑（默认）。
OpenAI SDK 仅在你显式加 --sdk 时使用（部分 New API 网关 SDK 路径易踩坑）。

  $env:AGGREGATOR_API_KEY = "sk-..."
  $env:AGGREGATOR_BASE_URL = "http://aiapi.tcy365.net:82"
  $env:AGGREGATOR_MODEL = "glm-5.1"

  python examples/aggregator_glm52_demo.py
  python examples/aggregator_glm52_demo.py --sdk --stream
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        print(f"缺少环境变量 {name}", file=sys.stderr)
        sys.exit(1)
    return value


def normalize_base_url(base_url: str) -> str:
    """实际请求: {base}/v1/chat/completions"""
    url = base_url.strip().rstrip("/")
    if not url.endswith("/v1"):
        url = f"{url}/v1"
    return url


def chat_completions_url(base_url: str) -> str:
    return f"{normalize_base_url(base_url)}/chat/completions"


def is_html_body(text: str) -> bool:
    s = text.lstrip().lower()
    return s.startswith("<!doctype html") or s.startswith("<html")


def extract_text(payload: Any) -> str:
    if payload is None:
        return ""
    if isinstance(payload, str):
        if is_html_body(payload):
            raise RuntimeError(
                "返回 HTML 网页而非 JSON，请检查 AGGREGATOR_BASE_URL（需能访问 /v1/chat/completions）"
            )
        return payload

    if hasattr(payload, "choices"):
        choices = payload.choices
        if choices:
            content = getattr(choices[0].message, "content", None)
            if content:
                return str(content)
        return ""

    if isinstance(payload, dict):
        if payload.get("choices"):
            msg = payload["choices"][0].get("message") or {}
            if isinstance(msg, dict) and msg.get("content"):
                return str(msg["content"])
        for key in ("content", "text", "result", "answer", "output"):
            if payload.get(key):
                return str(payload[key])
        data = payload.get("data")
        if data is not None:
            return extract_text(data)
        return json.dumps(payload, ensure_ascii=False, indent=2)

    return str(payload)


def chat_raw_http(*, api_key: str, base_url: str, model: str, messages: list) -> Any:
    import urllib.error
    import urllib.request

    url = chat_completions_url(base_url)
    body = {
        "model": model,
        "messages": messages,
        "max_tokens": 512,
        "temperature": 0.7,
    }
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        err = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} POST {url}\n{err}") from exc

    if is_html_body(raw):
        raise RuntimeError(
            f"POST {url} 返回 HTML（打到管理后台了），请确认 New API 首页的 API Base URL"
        )

    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"非 JSON 响应 POST {url}\n{raw[:500]}") from exc


def chat_via_openai_sdk(
    *,
    api_key: str,
    base_url: str,
    model: str,
    messages: list,
    stream: bool,
) -> None:
    from openai import OpenAI

    # 必须与 HTTP 版一致：base_url 以 /v1 结尾
    client = OpenAI(api_key=api_key, base_url=normalize_base_url(base_url))

    if stream:
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            max_tokens=512,
            temperature=0.7,
            stream=True,
        )
        for chunk in resp:
            delta = chunk.choices[0].delta.content or ""
            print(delta, end="", flush=True)
        print()
        return

    resp = client.chat.completions.create(
        model=model,
        messages=messages,
        max_tokens=512,
        temperature=0.7,
    )
    print(extract_text(resp))
    usage = getattr(resp, "usage", None)
    if usage:
        print("-" * 40)
        print(
            f"tokens: prompt={usage.prompt_tokens} "
            f"completion={usage.completion_tokens} "
            f"total={usage.total_tokens}"
        )


def chat_once(*, stream: bool, debug: bool, use_sdk: bool) -> None:
    api_key = "sk-GYi0Y25VyqRjMrDLfHBMtE8KbSD6cyHMgWyy9RANhaJd8PMb"
    base_url = "http://aiapi.tcy365.net:82"
    model = "glm-5.2"

    messages = [
        {"role": "system", "content": "你是一个简洁有用的助手。"},
        {"role": "user", "content": "用三句话介绍你自己。"},
    ]

    print(f"POST {chat_completions_url(base_url)}")
    print(f"model = {model}")
    print(f"mode  = {'openai-sdk' if use_sdk else 'http (default)'}")
    print("-" * 40)

    if use_sdk:
        chat_via_openai_sdk(
            api_key=api_key,
            base_url=base_url,
            model=model,
            messages=messages,
            stream=stream,
        )
        return

    payload = chat_raw_http(
        api_key=api_key,
        base_url=base_url,
        model=model,
        messages=messages,
    )
    if debug:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:4000])
        print("-" * 40)
    print(extract_text(payload))


def main() -> None:
    parser = argparse.ArgumentParser(description="聚合平台 Chat Completions demo")
    parser.add_argument("--sdk", action="store_true", help="使用 openai SDK（默认用 HTTP）")
    parser.add_argument("--stream", action="store_true", help="流式（仅 --sdk）")
    parser.add_argument("--debug", action="store_true", help="打印原始 JSON")
    args = parser.parse_args()
    if args.stream and not args.sdk:
        print("--stream 需配合 --sdk；默认 HTTP 模式不支持流式", file=sys.stderr)
        sys.exit(1)
    chat_once(stream=args.stream, debug=args.debug, use_sdk=args.sdk)


if __name__ == "__main__":
    main()
