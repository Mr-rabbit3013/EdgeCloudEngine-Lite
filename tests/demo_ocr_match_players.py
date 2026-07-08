#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Demo: 识别游戏截图中的「正在匹配牌友」等中文文案。

依赖（项目 venv 已包含）:
  pip install opencv-python rapidocr-onnxruntime

用法:
  python tests/demo_ocr_match_players.py
  python tests/demo_ocr_match_players.py --image path/to/screenshot.png
  python tests/demo_ocr_match_players.py --target 正在匹配牌友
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
from rapidocr_onnxruntime import RapidOCR

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_IMAGE = _REPO_ROOT / "tests" / "fixtures" / "mahjong_matching.png"
_DEFAULT_TARGET = "正在匹配牌友"
_OUTPUT_DIR = _REPO_ROOT / "tests" / "ocr_demo_output"


@dataclass
class OcrHit:
    text: str
    score: float
    box: List[List[float]]  # 4 点多边形，坐标相对原图
    source: str  # "full" | "center"


def _normalize_text(text: str) -> str:
    """去掉标点、空白，便于模糊匹配。"""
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


def _run_ocr(engine: RapidOCR, image: np.ndarray) -> List[Tuple]:
    result, _ = engine(image)
    return result or []


def recognize_text(
    image_path: Path,
    target: str = _DEFAULT_TARGET,
    min_score: float = 0.5,
) -> dict:
    image = cv2.imread(str(image_path))
    if image is None:
        raise FileNotFoundError(f"无法读取图片: {image_path}")

    engine = RapidOCR()
    all_hits: List[OcrHit] = []

    regions: List[Tuple[str, np.ndarray, int, int]] = [("full", image, 0, 0)]
    crop, ox, oy = _center_roi(image)
    regions.append(("center", crop, ox, oy))

    for source, img, ox, oy in regions:
        for box, text, score in _run_ocr(engine, img):
            if score < min_score:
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
        "image": str(image_path),
        "target": target,
        "found": best is not None,
        "best_match": asdict(best) if best else None,
        "all_texts": [{"text": h.text, "score": h.score, "source": h.source} for h in all_hits],
    }


def _draw_result(image: np.ndarray, hit: OcrHit, target: str) -> np.ndarray:
    out = image.copy()
    pts = np.array(hit.box, dtype=np.int32)
    cv2.polylines(out, [pts], isClosed=True, color=(0, 255, 0), thickness=2)
    label = f"{hit.text} ({hit.score:.2f})"
    x, y = int(pts[:, 0].min()), int(pts[:, 1].min()) - 8
    cv2.putText(
        out,
        label,
        (max(x, 0), max(y, 20)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (0, 255, 0),
        2,
        cv2.LINE_AA,
    )
    status = f"TARGET OK: {target}" if _contains_target(hit.text, target) else f"TARGET?: {target}"
    cv2.putText(out, status, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 200, 255), 2)
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="OCR demo: 识别「正在匹配牌友」")
    parser.add_argument(
        "--image",
        type=Path,
        default=_DEFAULT_IMAGE,
        help="截图路径（默认使用本次对话提供的麻将匹配界面）",
    )
    parser.add_argument(
        "--target",
        default=_DEFAULT_TARGET,
        help="要匹配的目标文字",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=0.5,
        help="最低置信度阈值",
    )
    parser.add_argument(
        "--save",
        action="store_true",
        help="保存标注图与 JSON 结果到 tests/ocr_demo_output/",
    )
    args = parser.parse_args(argv)

    if not args.image.is_file():
        print(f"图片不存在: {args.image}", file=sys.stderr)
        return 1

    report = recognize_text(args.image, target=args.target, min_score=args.min_score)

    print("=== OCR Demo ===")
    print(f"图片: {report['image']}")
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
        out_img = _OUTPUT_DIR / "match_players_annotated.png"
        out_json = _OUTPUT_DIR / "match_players_result.json"
        cv2.imwrite(str(out_img), annotated)
        out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n已保存: {out_img}")
        print(f"已保存: {out_json}")

    return 0 if report["found"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
