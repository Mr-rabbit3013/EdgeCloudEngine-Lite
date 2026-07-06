#!/usr/bin/env python3
"""纯 HTTP 版（与 aggregator_glm52_demo.py 默认逻辑相同）。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from aggregator_glm52_demo import (
    _require_env,
    chat_completions_url,
    chat_raw_http,
    extract_text,
)


def main() -> None:
    api_key = _require_env("AGGREGATOR_API_KEY")
    base_url = _require_env("AGGREGATOR_BASE_URL")
    model = os.getenv("AGGREGATOR_MODEL", "glm-5.1").strip()

    print(f"POST {chat_completions_url(base_url)}")
    print(f"model = {model}")
    print("-" * 40)

    payload = chat_raw_http(
        api_key=api_key,
        base_url=base_url,
        model=model,
        messages=[{"role": "user", "content": "杭州今天天气怎么样"}],
    )
    print(extract_text(payload))


if __name__ == "__main__":
    main()
