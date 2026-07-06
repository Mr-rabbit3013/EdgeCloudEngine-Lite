from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Dict, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

DEFAULT_AREAINFO_BASE_URL = "http://192.168.1.125:65503"
DEFAULT_AREAINFO_PATH = "/api/mod(logon)/get_areainfo"
DEFAULT_TIMEOUT_SEC = 15.0


@dataclass
class AreainfoSettings:
    base_url: str = DEFAULT_AREAINFO_BASE_URL
    path: str = DEFAULT_AREAINFO_PATH
    timeout_sec: float = DEFAULT_TIMEOUT_SEC

    @classmethod
    def from_dict(cls, raw: Optional[Dict[str, Any]]) -> "AreainfoSettings":
        raw = raw or {}
        return cls(
            base_url=str(raw.get("base_url") or os.getenv("AREAINFO_BASE_URL") or DEFAULT_AREAINFO_BASE_URL).strip(),
            path=str(raw.get("path") or DEFAULT_AREAINFO_PATH).strip(),
            timeout_sec=float(raw.get("timeout_sec") or os.getenv("AREAINFO_TIMEOUT_SEC") or DEFAULT_TIMEOUT_SEC),
        )


def fix_mojibake_text(text: str) -> str:
    """UTF-8 字节被误按 cp1251 / latin-1 解码时的还原。"""
    if not text:
        return text
    if _cjk_count(text) and not _looks_like_mojibake(text):
        return text

    best = text
    best_score = _cjk_count(text) - _mojibake_penalty(text)
    for enc in ("cp1251", "latin-1"):
        try:
            fixed = text.encode(enc).decode("utf-8")
        except (UnicodeDecodeError, UnicodeEncodeError):
            continue
        score = _cjk_count(fixed) - _mojibake_penalty(fixed)
        if score > best_score:
            best = fixed
            best_score = score
    return best


def _cjk_count(text: str) -> int:
    return sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")


def _looks_like_mojibake(text: str) -> bool:
    return any(ord(ch) > 127 for ch in text) and _cjk_count(text) == 0


def _mojibake_penalty(text: str) -> int:
    return sum(1 for ch in text if ord(ch) > 127 and not ("\u4e00" <= ch <= "\u9fff"))


def _walk_fix_strings(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {_walk_fix_strings(k): _walk_fix_strings(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_walk_fix_strings(x) for x in obj]
    if isinstance(obj, str):
        return fix_mojibake_text(obj)
    return obj


def extract_json_text(raw: bytes) -> str:
    start = raw.find(b"{")
    if start < 0:
        raise ValueError("areainfo 响应中未找到 JSON 对象")
    text = raw[start:].decode("latin-1")
    depth = 0
    for idx, ch in enumerate(text):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[: idx + 1]
    raise ValueError("areainfo JSON 括号未闭合")


def parse_areainfo_payload(raw: bytes) -> Dict[str, Any]:
    json_text = extract_json_text(raw)
    data = json.loads(json_text)
    if not isinstance(data, dict):
        raise ValueError(f"areainfo 根节点应为 object，实际为 {type(data).__name__}")
    return _walk_fix_strings(data)


def fetch_areainfo(
    *,
    appcode: str,
    settings: Optional[AreainfoSettings] = None,
) -> Dict[str, Any]:
    settings = settings or AreainfoSettings()
    appcode = str(appcode).strip()
    if not appcode:
        raise ValueError("areainfo appcode 不能为空")

    url = f"{settings.base_url.rstrip('/')}{settings.path}"
    body = json.dumps({"appcode": appcode}).encode("utf-8")
    req = Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=settings.timeout_sec) as resp:
            raw = resp.read()
            status = getattr(resp, "status", 200)
    except HTTPError as exc:
        raw = exc.read()
        status = exc.code
        if not raw:
            raise RuntimeError(f"areainfo HTTP {status}: {exc.reason}") from exc
    except URLError as exc:
        raise RuntimeError(f"areainfo 请求失败: {exc}") from exc

    if status >= 400 and not raw:
        raise RuntimeError(f"areainfo HTTP {status} 且无响应体")

    if raw.lstrip().startswith(b"\n2\b") or b"GetConfig failed" in raw[:80]:
        raise RuntimeError(f"areainfo 返回错误（appcode={appcode!r}）")

    data = parse_areainfo_payload(raw)
    logger.info("[areainfo] appcode=%s areas=%s", appcode, len(data))
    return data
