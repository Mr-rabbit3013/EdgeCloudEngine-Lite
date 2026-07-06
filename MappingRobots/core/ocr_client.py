from __future__ import annotations

import json
import logging
import os
import shutil
import socket
import threading
import uuid
from dataclasses import dataclass
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

DEFAULT_OCR_API_URL = "http://192.168.102.144:9001/ocr/rapidocr"


@dataclass
class OcrSettings:
    api_url: str = DEFAULT_OCR_API_URL
    serve_host: str = ""
    timeout_sec: float = 60.0
    serve_dir: str = ""
    retries: int = 3


def guess_lan_ip(probe_host: str = "192.168.102.144") -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect((probe_host, 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def load_ocr_settings(mirror_config: Optional[Dict[str, Any]] = None) -> OcrSettings:
    mirror_config = mirror_config or {}
    ocr_raw = mirror_config.get("ocr") or {}
    api_url = (
        os.environ.get("MIRROR_OCR_API_URL", "").strip()
        or str(ocr_raw.get("api_url", DEFAULT_OCR_API_URL)).strip()
    )
    serve_host = (
        os.environ.get("MIRROR_OCR_SERVE_HOST", "").strip()
        or str(ocr_raw.get("serve_host", "")).strip()
    )
    if not serve_host:
        host_part = api_url.split("//", 1)[-1].split("/", 1)[0].split(":")[0]
        serve_host = guess_lan_ip(host_part if host_part else "192.168.102.144")
    timeout_sec = float(
        os.environ.get("MIRROR_OCR_TIMEOUT_SEC", ocr_raw.get("timeout_sec", 60))
    )
    retries = int(os.environ.get("MIRROR_OCR_RETRIES", ocr_raw.get("retries", 3)))
    serve_dir = str(ocr_raw.get("serve_dir", "")).strip()
    return OcrSettings(
        api_url=api_url,
        serve_host=serve_host,
        timeout_sec=timeout_sec,
        serve_dir=serve_dir,
        retries=retries,
    )


def find_text_center(results: List[Dict[str, Any]], keyword: str) -> Optional[Tuple[int, int]]:
    if not keyword:
        return None
    for item in results:
        text = str(item.get("text", "")).strip()
        normalized = text.replace(" ", "")
        if not text or (keyword not in text and keyword not in normalized):
            continue
        rect = item.get("rect", item.get("box"))
        center = _rect_center(rect)
        if center:
            logger.info("[remote_ocr] matched text=%r center=%s", text, center)
            return center
    return None


def _rect_center(rect: Any) -> Optional[Tuple[int, int]]:
    if rect is None:
        return None
    if isinstance(rect, dict):
        left = rect.get("left", rect.get("x", 0))
        top = rect.get("top", rect.get("y", 0))
        width = rect.get("width", rect.get("w", 0))
        height = rect.get("height", rect.get("h", 0))
    elif isinstance(rect, (list, tuple)):
        if len(rect) == 4 and all(isinstance(v, (int, float)) for v in rect):
            left, top, width, height = rect
        elif len(rect) >= 4 and isinstance(rect[0], (list, tuple)):
            xs = [p[0] for p in rect]
            ys = [p[1] for p in rect]
            left, top = min(xs), min(ys)
            width, height = max(xs) - left, max(ys) - top
        else:
            return None
    else:
        return None
    return int(left + width / 2), int(top + height / 2)


class _ImageHttpPublisher:
    """临时 HTTP 目录，供 OCR 服务拉取截图。"""

    def __init__(self, serve_dir: Path, serve_host: str) -> None:
        self.serve_dir = serve_dir
        self.serve_host = serve_host
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.port = 0

    def start(self) -> None:
        self.serve_dir.mkdir(parents=True, exist_ok=True)
        directory = str(self.serve_dir)

        class Handler(SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=directory, **kwargs)

            def log_message(self, fmt: str, *args) -> None:
                logger.debug("[ocr_http] " + fmt, *args)

        self._httpd = ThreadingHTTPServer(("0.0.0.0", 0), Handler)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        logger.info("[remote_ocr] image server http://%s:%s/ -> %s", self.serve_host, self.port, self.serve_dir)

    def stop(self) -> None:
        if self._httpd:
            self._httpd.shutdown()
            if self._thread:
                self._thread.join(timeout=3)
            self._httpd = None
            self._thread = None

    def publish(self, png_path: Path) -> str:
        with self._lock:
            name = f"{uuid.uuid4().hex}.png"
            dest = self.serve_dir / name
            shutil.copy2(png_path, dest)
        return f"http://{self.serve_host}:{self.port}/{quote(name)}"


class RemoteOcrClient:
    """调用 RapidOCR HTTP API：adb 截图 → 临时 URL → POST /ocr/rapidocr。"""

    def __init__(self, settings: Optional[OcrSettings] = None, *, serve_root: Optional[Path] = None) -> None:
        self.settings = settings or load_ocr_settings()
        root = serve_root or Path(self.settings.serve_dir) if self.settings.serve_dir else None
        if root is None:
            repo = Path(__file__).resolve().parents[2]
            root = repo / "tests" / "mirror_robot_artifacts" / "_ocr_serve" / uuid.uuid4().hex[:12]
        self._publisher = _ImageHttpPublisher(root, self.settings.serve_host)
        self._started = False

    def start(self) -> "RemoteOcrClient":
        if not self._started:
            self._publisher.start()
            self._started = True
        return self

    def stop(self) -> None:
        if self._started:
            self._publisher.stop()
            self._started = False

    def __enter__(self) -> "RemoteOcrClient":
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()

    def call_api(self, img_url: str, request_uuid: Optional[str] = None) -> List[Dict[str, Any]]:
        request_uuid = request_uuid or str(uuid.uuid4())
        payload = {"uuid": request_uuid, "img": img_url}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = Request(
            self.settings.api_url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        last_err = ""
        for attempt in range(1, self.settings.retries + 1):
            try:
                with urlopen(req, timeout=self.settings.timeout_sec) as resp:
                    raw = resp.read().decode("utf-8")
                data = json.loads(raw)
                if data.get("uuid") != request_uuid:
                    raise ValueError(f"uuid mismatch: sent={request_uuid!r}, got={data.get('uuid')!r}")
                result = data.get("result")
                if not isinstance(result, list):
                    raise ValueError(f"invalid OCR response: {data!r}")
                return result
            except (HTTPError, URLError, json.JSONDecodeError, ValueError) as exc:
                last_err = str(exc)
                logger.warning("[remote_ocr] attempt=%s failed: %s", attempt, exc)
        raise RuntimeError(f"OCR API 调用失败: {last_err}")

    def ocr_png(self, png_path: Path) -> List[Dict[str, Any]]:
        if not self._started:
            self.start()
        img_url = self._publisher.publish(png_path)
        logger.debug("[remote_ocr] POST %s img=%s", self.settings.api_url, img_url)
        return self.call_api(img_url)

    def ocr_device(self, device_id: str) -> List[Dict[str, Any]]:
        from startup_verify.rpa.ocr_helper import capture_screen_png

        png = capture_screen_png(device_id)
        try:
            return self.ocr_png(png)
        finally:
            try:
                png.unlink(missing_ok=True)
            except OSError:
                pass

    def extract_texts(self, results: List[Dict[str, Any]]) -> List[str]:
        return [str(item.get("text", "")).strip() for item in results if str(item.get("text", "")).strip()]
