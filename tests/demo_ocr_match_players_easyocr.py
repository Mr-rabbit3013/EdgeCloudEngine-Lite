#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Demo: 使用 EasyOCR 识别游戏截图中的「正在匹配牌友」。

依赖（项目 venv 已包含）:
  pip install easyocr opencv-python

首次运行会从 GitHub 下载检测/识别模型（约 100MB+）到:
  %USERPROFILE%\\.EasyOCR\\model\\
若网络不通，可手动下载后放到上述目录，或使用 --model-dir 指定路径。

用法:
  python tests/demo_ocr_match_players_easyocr.py
  python tests/demo_ocr_match_players_easyocr.py --image path/to/screenshot.png --save
  python tests/demo_ocr_match_players_easyocr.py --gpu
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_IMAGE = _REPO_ROOT / "tests" / "fixtures" / "mahjong_matching.png"
_DEFAULT_TARGET = "正在匹配牌友"
_DEFAULT_LANGS = ("ch_sim", "en")
_OUTPUT_DIR = _REPO_ROOT / "tests" / "ocr_demo_output"

_reader_cache: dict = {}


@dataclass
class OcrHit:
    text: str
    score: float
    box: List[List[float]]
    source: str  # "full" | "center"


def _normalize_text(text: str) -> str:
    return re.sub(r"[\s\.。…·,，!！?？:：;；\-—_]", "", text or "")


def _contains_target(recognized: str, target: str) -> bool:
    a = _normalize_text(recognized)
    b = _normalize_text(target)
    return bool(b) and b in a


def _center_roi(
    image: np.ndarray,
    y_ratio: Tuple[float, float] = (0.35, 0.65),
    x_ratio: Tuple[float, float] = (0.15, 0.85),
) -> Tuple[np.ndarray, int, int]:
    h, w = image.shape[:2]
    y1, y2 = int(h * y_ratio[0]), int(h * y_ratio[1])
    x1, x2 = int(w * x_ratio[0]), int(w * x_ratio[1])
    return image[y1:y2, x1:x2], x1, y1


def _offset_box(box: Sequence[Sequence[float]], dx: int, dy: int) -> List[List[float]]:
    return [[float(p[0]) + dx, float(p[1]) + dy] for p in box]


def _bgr_to_rgb(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2RGB)
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def _get_reader(
    langs: Sequence[str],
    gpu: bool,
    model_dir: Optional[Path],
    download_enabled: bool,
):
    import easyocr

    key = (tuple(langs), gpu, str(model_dir) if model_dir else None, download_enabled)
    if key not in _reader_cache:
        kwargs = {
            "lang_list": list(langs),
            "gpu": gpu,
            "verbose": False,
            "download_enabled": download_enabled,
        }
        if model_dir is not None:
            kwargs["model_storage_directory"] = str(model_dir)
        try:
            _reader_cache[key] = easyocr.Reader(**kwargs)
        except Exception as exc:
            raise RuntimeError(
                "EasyOCR 初始化失败。首次使用需联网下载模型到 ~/.EasyOCR/model/。\n"
                "所需文件示例: craft_mlt_25k.pth, zh_sim_g2.pth\n"
                f"原始错误: {exc}"
            ) from exc
    return _reader_cache[key]


def _run_easyocr(reader, image_bgr: np.ndarray) -> List[Tuple]:
    rgb = _bgr_to_rgb(image_bgr)
    lines = reader.readtext(rgb, detail=1, paragraph=False)
    return lines or []


def recognize_text(
    image_path: Path,
    target: str = _DEFAULT_TARGET,
    min_score: float = 0.5,
    langs: Sequence[str] = _DEFAULT_LANGS,
    gpu: bool = False,
    model_dir: Optional[Path] = None,
    download_enabled: bool = True,
) -> dict:
    image = cv2.imread(str(image_path))
    if image is None:
        raise FileNotFoundError(f"无法读取图片: {image_path}")

    reader = _get_reader(langs, gpu, model_dir, download_enabled)
    all_hits: List[OcrHit] = []

    regions: List[Tuple[str, np.ndarray, int, int]] = [("full", image, 0, 0)]
    crop, ox, oy = _center_roi(image)
    regions.append(("center", crop, ox, oy))

    for source, img, ox, oy in regions:
        for box, text, score in _run_easyocr(reader, img):
            if float(score) < min_score:
                continue
            all_hits.append(
                OcrHit(
                    text=text,
                    score=float(score),
                    box=_offset_box(box, ox, oy),
                    source=source,
                )
            )

    matched = [h for h in all_hits if _contains_target(h.text, target)]
    best = max(matched, key=lambda h: h.score) if matched else None

    return {
        "engine": "easyocr",
        "langs": list(langs),
        "image": str(image_path),
        "target": target,
        "found": best is not None,
        "best_match": asdict(best) if best else None,
        "all_texts": [{"text": h.text, "score": h.score, "source": h.source} for h in all_hits],
    }


def _draw_result(image: np.ndarray, hit: OcrHit, target: str) -> np.ndarray:
    out = image.copy()
    pts = np.array(hit.box, dtype=np.int32)
    cv2.polylines(out, [pts], isClosed=True, color=(255, 128, 0), thickness=2)
    label = f"{hit.text} ({hit.score:.2f})"
    x, y = int(pts[:, 0].min()), int(pts[:, 1].min()) - 8
    cv2.putText(
        out,
        label,
        (max(x, 0), max(y, 20)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (255, 128, 0),
        2,
        cv2.LINE_AA,
    )
    status = f"EasyOCR OK: {target}" if _contains_target(hit.text, target) else f"EasyOCR?: {target}"
    cv2.putText(out, status, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 200, 255), 2)
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="EasyOCR demo: 识别「正在匹配牌友」")
    parser.add_argument("--image", type=Path, default=_DEFAULT_IMAGE, help="截图路径")
    parser.add_argument("--target", default=_DEFAULT_TARGET, help="目标文字")
    parser.add_argument("--min-score", type=float, default=0.5, help="最低置信度")
    parser.add_argument(
        "--lang",
        action="append",
        dest="langs",
        help="语言代码，可多次指定，默认 ch_sim + en",
    )
    parser.add_argument("--gpu", action="store_true", help="使用 GPU（需 CUDA）")
    parser.add_argument(
        "--model-dir",
        type=Path,
        default=None,
        help="EasyOCR 模型目录（默认 ~/.EasyOCR/model）",
    )
    parser.add_argument(
        "--no-download",
        action="store_true",
        help="禁止自动下载模型（仅使用本地已有模型）",
    )
    parser.add_argument("--save", action="store_true", help="保存标注图与 JSON")
    args = parser.parse_args(argv)

    if not args.image.is_file():
        print(f"图片不存在: {args.image}", file=sys.stderr)
        return 1

    langs = tuple(args.langs) if args.langs else _DEFAULT_LANGS

    try:
        report = recognize_text(
            args.image,
            target=args.target,
            min_score=args.min_score,
            langs=langs,
            gpu=args.gpu,
            model_dir=args.model_dir,
            download_enabled=not args.no_download,
        )
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print("=== EasyOCR Demo ===")
    print(f"图片: {report['image']}")
    print(f"语言: {', '.join(report['langs'])}")
    print(f"目标: {report['target']}")
    print(f"识别成功: {'是' if report['found'] else '否'}")
    if report["best_match"]:
        m = report["best_match"]
        print(f"最佳匹配: {m['text']}  (score={m['score']:.3f}, source={m['source']})")
    print("\n全部识别结果:")
    for item in report["all_texts"]:
        mark = " <-- 命中" if _contains_target(item["text"], args.target) else ""
        print(f"  [{item['source']}] {item['text']}\t{item['score']:.3f}{mark}")

    if args.save and report["best_match"]:
        _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        image = cv2.imread(str(args.image))
        hit = OcrHit(**report["best_match"])
        annotated = _draw_result(image, hit, args.target)
        out_img = _OUTPUT_DIR / "match_players_easyocr_annotated.png"
        out_json = _OUTPUT_DIR / "match_players_easyocr_result.json"
        cv2.imwrite(str(out_img), annotated)
        out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n已保存: {out_img}")
        print(f"已保存: {out_json}")

    return 0 if report["found"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
