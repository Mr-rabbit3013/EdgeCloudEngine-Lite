from __future__ import annotations

import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from startup_verify.game_config import GameVerifyConfig, compile_player_count_patterns

logger = logging.getLogger(__name__)

_PLAYER_HINT_KEYWORDS = ("人", "满员", "开局", "玩家", "座位", "准备", "/")


@dataclass
class PlayerCountDetection:
    count: Optional[int]
    hint: str = ""
    matched_by: str = "none"
    player_related_texts: List[str] = field(default_factory=list)
    match_details: List[str] = field(default_factory=list)

    @property
    def success(self) -> bool:
        return self.count is not None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "count": self.count,
            "hint": self.hint,
            "matched_by": self.matched_by,
            "player_related_texts": self.player_related_texts,
            "match_details": self.match_details,
        }

@dataclass
class RoomVerifyResult:
    startup_success: bool
    game_name: str
    expected_player_count: int
    detected_player_count: int
    message: str
    checks: List[Dict[str, Any]]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _ocr_image(image_path: Path) -> List[Dict[str, Any]]:
    from auto_engine_client.drivers.ocr_driver_impl import process_long_image_with_rapidocr

    results = process_long_image_with_rapidocr(str(image_path))
    return results if isinstance(results, list) else []


def _extract_texts(ocr_results: List[Dict[str, Any]]) -> List[str]:
    texts: List[str] = []
    for item in ocr_results:
        text = str(item.get("text", "")).strip()
        if text:
            texts.append(text)
    return texts


def _filter_player_related_texts(texts: List[str]) -> List[str]:
    related: List[str] = []
    for text in texts:
        normalized = text.replace(" ", "")
        if any(key in normalized for key in _PLAYER_HINT_KEYWORDS):
            related.append(text)
            continue
        if any(ch.isdigit() for ch in normalized):
            related.append(text)
    return related


def detect_player_count(texts: List[str], cfg: GameVerifyConfig) -> tuple[Optional[int], str]:
    detail = detect_player_count_detail(texts, cfg)
    return detail.count, detail.hint


def _normalize_text(text: str) -> str:
    return text.replace(" ", "")


def _joined_texts(texts: List[str]) -> str:
    return "\n".join(_normalize_text(t) for t in texts)


def _detect_in_game_started(texts: List[str], cfg: GameVerifyConfig) -> Optional[str]:
    joined = _joined_texts(texts)
    for keyword in cfg.in_game_success_keywords:
        if keyword and keyword in joined:
            return keyword
    for group in cfg.in_game_keyword_groups:
        if group and all(keyword in joined for keyword in group):
            return "+".join(group)
    return None


def _count_ready_players(texts: List[str], cfg: GameVerifyConfig) -> int:
    keyword = cfg.ready_player_keyword
    if not keyword:
        return 0
    return sum(1 for text in texts if keyword in _normalize_text(text))


def _count_players_by_name_markers(texts: List[str], cfg: GameVerifyConfig) -> int:
    markers = cfg.player_name_markers or ["玩家"]
    joined = _joined_texts(texts)
    if not any(marker in joined for marker in markers):
        return 0

    opponent_count = 0
    for text in texts:
        normalized = _normalize_text(text)
        if any(marker in normalized for marker in markers):
            opponent_count += 1

    if opponent_count <= 0:
        return 0

    # 对手昵称 + 本机玩家
    return min(cfg.expected_player_count, opponent_count + 1)


def _apply_best_count(
    *,
    candidate_count: Optional[int],
    candidate_hint: str,
    candidate_by: str,
    best_count: Optional[int],
    best_hint: str,
    best_by: str,
    match_details: List[str],
) -> tuple[Optional[int], str, str]:
    if candidate_count is None:
        return best_count, best_hint, best_by
    match_details.append(f"{candidate_by}: {candidate_hint} => {candidate_count}")
    if candidate_count > (best_count or 0):
        return candidate_count, candidate_hint, candidate_by
    return best_count, best_hint, best_by


def detect_player_count_detail(texts: List[str], cfg: GameVerifyConfig) -> PlayerCountDetection:
    patterns = compile_player_count_patterns(cfg)
    expected = cfg.expected_player_count
    player_related = _filter_player_related_texts(texts)
    match_details: List[str] = []

    for keyword in cfg.success_keywords:
        for text in texts:
            if keyword in text:
                match_details.append(f"命中成功关键词「{keyword}」: {text}")
                return PlayerCountDetection(
                    count=expected,
                    hint=text,
                    matched_by="success_keyword",
                    player_related_texts=player_related,
                    match_details=match_details,
                )

    in_game_hint = _detect_in_game_started(texts, cfg)
    if in_game_hint:
        match_details.append(f"检测到牌局进行中 UI: {in_game_hint}")
        return PlayerCountDetection(
            count=expected,
            hint=in_game_hint,
            matched_by="in_game_ui",
            player_related_texts=player_related,
            match_details=match_details,
        )

    best_count: Optional[int] = None
    best_hint = ""
    best_by = "none"

    for text in texts:
        normalized = _normalize_text(text)
        for pattern in patterns:
            match = pattern.search(normalized)
            if not match:
                continue
            try:
                count = int(match.group(1))
            except (IndexError, ValueError):
                continue
            match_details.append(f"正则 {pattern.pattern!r} 匹配「{text}」=> {count}")
            if count > (best_count or 0):
                best_count = count
                best_hint = text
                best_by = "regex"

        if normalized in {f"{expected}人", f"{expected}/4"}:
            match_details.append(f"精确匹配玩家数文本: {text}")
            if expected > (best_count or 0):
                best_count = expected
                best_hint = text
                best_by = "exact_text"

    ready_count = _count_ready_players(texts, cfg)
    if ready_count > 0:
        best_count, best_hint, best_by = _apply_best_count(
            candidate_count=ready_count,
            candidate_hint=f"{cfg.ready_player_keyword} x{ready_count}",
            candidate_by="ready_marker",
            best_count=best_count,
            best_hint=best_hint,
            best_by=best_by,
            match_details=match_details,
        )

    marker_count = _count_players_by_name_markers(texts, cfg)
    if marker_count > 0:
        best_count, best_hint, best_by = _apply_best_count(
            candidate_count=marker_count,
            candidate_hint=f"玩家昵称 x{marker_count}",
            candidate_by="player_name_marker",
            best_count=best_count,
            best_hint=best_hint,
            best_by=best_by,
            match_details=match_details,
        )

    if best_count is None:
        match_details.append("未从 OCR 文本中解析出有效玩家数")

    return PlayerCountDetection(
        count=best_count,
        hint=best_hint,
        matched_by=best_by,
        player_related_texts=player_related,
        match_details=match_details,
    )


def _format_text_list(texts: List[str], limit: int = 40) -> str:
    if not texts:
        return "(无)"
    shown = texts[:limit]
    body = " | ".join(shown)
    if len(texts) > limit:
        body += f" | ...(共 {len(texts)} 条)"
    return body


def _log_player_check(
    *,
    device_label: str,
    check_index: int,
    cfg: GameVerifyConfig,
    png_path: Path,
    all_texts: List[str],
    detection: PlayerCountDetection,
    verdict: str,
    elapsed_sec: float,
) -> None:
    prefix = f"[room_verify][{device_label}]"
    logger.info("%s ===== 第 %s 次玩家数识别 (已等待 %.1fs) =====", prefix, check_index, elapsed_sec)
    logger.info("%s 截图: %s", prefix, png_path)
    logger.info("%s OCR 识别全文(%d): %s", prefix, len(all_texts), _format_text_list(all_texts))
    logger.info(
        "%s 玩家相关文本(%d): %s",
        prefix,
        len(detection.player_related_texts),
        _format_text_list(detection.player_related_texts),
    )
    for detail in detection.match_details:
        logger.info("%s 识别过程: %s", prefix, detail)
    logger.info(
        "%s 识别结果: detected=%s expected=%s matched_by=%s hint=%s",
        prefix,
        detection.count,
        cfg.expected_player_count,
        detection.matched_by,
        detection.hint or "(无)",
    )
    logger.info("%s 本轮结论: %s", prefix, verdict)

def wait_for_room_ready(
    *,
    cfg: GameVerifyConfig,
    artifact_dir: Optional[Path] = None,
    device_label: str = "",
    device_id: str = "",
) -> RoomVerifyResult:
    """
    进入房间后每隔 check_interval_sec 截图并用 OCR 识别当前玩家数。
    达到 expected_player_count 则判定开局成功，超时仍未达到则开局不成功。
    """
    from auto_engine_client.api.appium.automator import snapshot
    from startup_verify.rpa.ocr_helper import capture_device_png

    label = device_label or device_id or "device"
    logger.info(
        "[room_verify][%s] 开始轮询玩家数 game=%s expected=%s interval=%ss timeout=%ss",
        label,
        cfg.game_name,
        cfg.expected_player_count,
        cfg.room_check_interval_sec,
        cfg.room_check_timeout_sec,
    )

    if cfg.room_enter_wait_sec > 0:
        logger.info("[room_verify][%s] 进房等待 %.1fs ...", label, cfg.room_enter_wait_sec)
        time.sleep(cfg.room_enter_wait_sec)

    checks: List[Dict[str, Any]] = []
    started_at = time.time()
    deadline = started_at + cfg.room_check_timeout_sec
    check_index = 0
    last_count = 0
    last_hint = ""

    ocr_dir = None
    if artifact_dir:
        ocr_dir = artifact_dir / "room_ocr"
        ocr_dir.mkdir(parents=True, exist_ok=True)

    while time.time() <= deadline:
        check_index += 1
        png_path = (ocr_dir or Path(".")) / f"room_check_{check_index:03d}.png"
        if device_id:
            png = capture_device_png(device_id)
            try:
                png_path.write_bytes(png.read_bytes())
            finally:
                try:
                    png.unlink(missing_ok=True)
                except OSError:
                    pass
        else:
            snapshot(str(png_path))

        ocr_results = _ocr_image(png_path)
        texts = _extract_texts(ocr_results)
        detection = detect_player_count_detail(texts, cfg)
        detected = detection.count
        hint = detection.hint

        if detected is not None:
            last_count = detected
        if hint:
            last_hint = hint

        if detected is not None and detected >= cfg.expected_player_count:
            verdict = f"开局成功（{detected}/{cfg.expected_player_count}）"
        elif detected is None:
            verdict = f"继续等待（未识别到玩家数，当前最佳 {last_count}/{cfg.expected_player_count}）"
        else:
            verdict = f"继续等待（{detected}/{cfg.expected_player_count}，未满员）"

        _log_player_check(
            device_label=label,
            check_index=check_index,
            cfg=cfg,
            png_path=png_path,
            all_texts=texts,
            detection=detection,
            verdict=verdict,
            elapsed_sec=time.time() - started_at,
        )

        check_record = {
            "index": check_index,
            "screenshot": str(png_path),
            "detected_player_count": detected,
            "expected_player_count": cfg.expected_player_count,
            "matched_hint": hint,
            "matched_by": detection.matched_by,
            "match_details": detection.match_details,
            "player_related_texts": detection.player_related_texts,
            "ocr_texts": texts,
            "verdict": verdict,
            "elapsed_sec": round(time.time() - started_at, 2),
        }
        checks.append(check_record)

        if detected is not None and detected >= cfg.expected_player_count:
            logger.info(
                "[room_verify][%s] 最终结论: 开局成功 detected=%s expected=%s 共检测 %s 次 耗时 %.1fs",
                label,
                detected,
                cfg.expected_player_count,
                check_index,
                time.time() - started_at,
            )
            return RoomVerifyResult(
                startup_success=True,
                game_name=cfg.game_name,
                expected_player_count=cfg.expected_player_count,
                detected_player_count=detected,
                message="开局成功",
                checks=checks,
            )

        remaining = deadline - time.time()
        if remaining <= 0:
            break
        logger.info(
            "[room_verify][%s] %.1fs 后进行第 %s 次识别 ...",
            label,
            min(cfg.room_check_interval_sec, remaining),
            check_index + 1,
        )
        time.sleep(min(cfg.room_check_interval_sec, remaining))

    logger.info(
        "[room_verify][%s] 最终结论: 开局不成功 detected=%s expected=%s 共检测 %s 次 耗时 %.1fs last_hint=%s",
        label,
        last_count,
        cfg.expected_player_count,
        check_index,
        time.time() - started_at,
        last_hint or "(无)",
    )
    return RoomVerifyResult(
        startup_success=False,
        game_name=cfg.game_name,
        expected_player_count=cfg.expected_player_count,
        detected_player_count=last_count,
        message=f"开局不成功：当前识别到 {last_count}/{cfg.expected_player_count} 位玩家",
        checks=checks,
    )