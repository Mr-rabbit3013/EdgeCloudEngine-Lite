#!/usr/bin/env python3
"""拉取区服信息 get_areainfo — HTTP POST demo。

POST http://192.168.1.125:65502/api/mod(logon)/get_areainfo
Body: {"appcode": "<你的应用码>"}

用法（在仓库根目录或 examples 目录）::

  set AREAINFO_APPCODE=你的appcode
  python examples/get_areainfo_demo.py

  # 或命令行指定
  python examples/get_areainfo_demo.py --appcode 你的appcode

  # 自定义网关
  python examples/get_areainfo_demo.py --base-url http://192.168.1.125:65502 --appcode 你的appcode
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from MappingRobots.core.areainfo_client import (
    DEFAULT_AREAINFO_BASE_URL,
    DEFAULT_AREAINFO_PATH,
    DEFAULT_TIMEOUT_SEC,
    fetch_areainfo,
)


def build_url(base_url: str, path: str = DEFAULT_AREAINFO_PATH) -> str:
    return f"{base_url.rstrip('/')}{path}"


def get_areainfo(
    *,
    base_url: str,
    appcode: str,
    timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    extra_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from MappingRobots.core.areainfo_client import AreainfoSettings

    settings = AreainfoSettings(base_url=base_url, timeout_sec=timeout_sec)
    return fetch_areainfo(appcode=appcode, settings=settings)


def format_response(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def resolve_appcode(cli_appcode: str | None) -> str:
    appcode = (cli_appcode or os.getenv("AREAINFO_APPCODE", "")).strip()
    if not appcode:
        raise SystemExit(
            "缺少 appcode。请设置环境变量 AREAINFO_APPCODE，或使用 --appcode。\n"
            "示例: python examples/get_areainfo_demo.py --appcode 10001"
        )
    return appcode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="POST get_areainfo 拉区服信息")
    parser.add_argument(
        "--base-url",
        default=os.getenv("AREAINFO_BASE_URL", DEFAULT_AREAINFO_BASE_URL),
        help=f"网关根地址（默认 {DEFAULT_AREAINFO_BASE_URL}，可用 AREAINFO_BASE_URL）",
    )
    parser.add_argument(
        "--appcode",
        default=None,
        help="应用码（也可用环境变量 AREAINFO_APPCODE）",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=float(os.getenv("AREAINFO_TIMEOUT_SEC", DEFAULT_TIMEOUT_SEC)),
        help="请求超时秒数",
    )
    args = parser.parse_args(argv)

    appcode = resolve_appcode(args.appcode)
    url = build_url(args.base_url)

    print(f"POST {url}")
    print(f"body = {json.dumps({'appcode': appcode}, ensure_ascii=False)}")
    print("-" * 40)

    try:
        data = get_areainfo(
            base_url=args.base_url,
            appcode=appcode,
            timeout_sec=args.timeout,
        )
    except Exception as exc:
        print(f"请求失败: {exc}", file=sys.stderr)
        return 1

    print(format_response(data))
    return 0


if __name__ == "__main__":
    # print("еҲқзә§жҲҝ".encode("utf-8"))
    raise SystemExit(main())
