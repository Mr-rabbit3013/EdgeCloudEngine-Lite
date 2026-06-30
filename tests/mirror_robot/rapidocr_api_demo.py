#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RapidOCR HTTP API demo

POST http://192.168.102.144:9001/ocr/rapidocr
Body (JSON):
  {"uuid": "<request-id>", "img": "<image-url>"}

Response (JSON):
  {"uuid": "<request-id>", "result": [{"text": "...", ...}, ...]}

本地图片：接口只接受 URL，脚本会临时起一个 HTTP 服务，把本地文件暴露给 OCR 服务端下载。
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import threading
import uuid
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterator
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

DEFAULT_API = "http://192.168.102.144:9001/ocr/rapidocr"


def call_rapidocr(api_url: str, img_url: str, request_uuid: str | None = None) -> dict[str, Any]:
    request_uuid = request_uuid or str(uuid.uuid4())

    payload = {
        "uuid": request_uuid,
        "img": img_url,
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    req = Request(
        api_url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urlopen(req, timeout=60) as resp:
        raw = resp.read().decode("utf-8")

    data = json.loads(raw)

    if data.get("uuid") != request_uuid:
        raise ValueError(f"uuid mismatch: sent={request_uuid!r}, got={data.get('uuid')!r}")

    if "result" not in data or not isinstance(data["result"], list):
        raise ValueError(f"invalid response shape: {data!r}")

    return data


def guess_lan_ip(fallback_host: str = "192.168.102.144") -> str:
    """Pick a routable local IP (same path OCR server would use to reach this machine)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect((fallback_host, 80))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


def is_remote_url(value: str) -> bool:
    lower = value.strip().lower()
    return lower.startswith("http://") or lower.startswith("https://")


def resolve_image_input(img: str, serve_host: str) -> tuple[str, Path | None]:
    """
    Return (img_url_for_api, local_path_or_none).
    Local path -> temporary HTTP URL; http(s) -> use as-is.
    """
    if is_remote_url(img):
        return img.strip(), None

    local_path = Path(img).expanduser().resolve()
    if not local_path.is_file():
        raise FileNotFoundError(f"local image not found: {local_path}")

    return "", local_path


@contextmanager
def serve_local_file(image_path: Path, serve_host: str) -> Iterator[str]:
    directory = str(image_path.parent)
    filename = image_path.name

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=directory, **kwargs)

        def log_message(self, format: str, *args) -> None:
            print(f"[http] {self.address_string()} - {format % args}")

    httpd = ThreadingHTTPServer(("0.0.0.0", 0), Handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    img_url = f"http://{serve_host}:{port}/{quote(filename)}"
    print(f"Local file : {image_path}")
    print(f"Serving at : {img_url}")
    print("(OCR server must be able to reach this address)")
    print()

    try:
        yield img_url
    finally:
        httpd.shutdown()
        thread.join(timeout=2)


def main() -> int:
    parser = argparse.ArgumentParser(description="Call RapidOCR HTTP API demo")
    parser.add_argument(
        "--api",
        default=DEFAULT_API,
        help=f"OCR API endpoint (default: {DEFAULT_API})",
    )
    parser.add_argument(
        "--img",
        required=True,
        help="Local image path, e.g. D:\\screenshots\\screen.png (or http(s) URL)",
    )
    parser.add_argument(
        "--serve-host",
        default="",
        help="LAN IP for serving local file (default: auto-detect; OCR server must reach it)",
    )
    parser.add_argument(
        "--uuid",
        default="",
        help="Optional request uuid; auto-generated if omitted",
    )
    args = parser.parse_args()

    request_uuid = args.uuid.strip() or str(uuid.uuid4())
    serve_host = args.serve_host.strip() or guess_lan_ip()

    try:
        img_url, local_path = resolve_image_input(args.img, serve_host)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    def run_once(url: str) -> int:
        print("Request:")
        print(json.dumps({"uuid": request_uuid, "img": url}, ensure_ascii=False, indent=2))
        print()

        try:
            response = call_rapidocr(args.api, url, request_uuid)
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            print(f"HTTP {exc.code}: {detail}", file=sys.stderr)
            return 1
        except URLError as exc:
            print(f"Network error: {exc.reason}", file=sys.stderr)
            return 1
        except (json.JSONDecodeError, ValueError) as exc:
            print(f"Bad response: {exc}", file=sys.stderr)
            return 1

        print("Response:")
        print(json.dumps(response, ensure_ascii=False, indent=2))
        print()

        print(f"Detected {len(response['result'])} text region(s):")
        for i, item in enumerate(response["result"], start=1):
            text = item.get("text", "")
            score = item.get("score", item.get("confidence", ""))
            rect = item.get("rect", item.get("box", ""))
            print(f"  [{i}] text={text!r} score={score} rect={rect}")
        return 0

    if local_path is None:
        return run_once(img_url)

    with serve_local_file(local_path, serve_host) as url:
        return run_once(url)


if __name__ == "__main__":
    raise SystemExit(main())
