from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from MappingRobots.core.models import CaseActor, GameProfile, OcrClickTarget
from MappingRobots.core.area_catalog import AreaCatalog, resolve_hall_and_room_targets
from MappingRobots.core.ocr_client import RemoteOcrClient
from MappingRobots.rpa.ocr_click import click_match_button, click_target

logger = logging.getLogger(__name__)


def _poll_device_state(
    *,
    device_id: str,
    device_label: str,
    room_id: int,
    timeout_sec: float,
    poll_sec: float,
    ocr_client: RemoteOcrClient,
    artifact_dir: Optional[Path],
) -> Dict[str, Any]:
    start = time.time()
    polls: List[Dict[str, Any]] = []
    last_texts: List[str] = []
    while time.time() - start < timeout_sec:
        elapsed = time.time() - start
        try:
            results = ocr_client.ocr_device(device_id)
            texts = ocr_client.extract_texts(results)
            last_texts = texts
            joined = "\n".join(texts)
            if any(k in joined for k in ["出牌", "要不起", "理牌", "叫地主"]):
                state = "in_game"
            elif any(k in joined for k in ["匹配中", "正在匹配", "请稍候"]):
                state = "matching"
            else:
                state = "unknown"
            polls.append({"t": round(elapsed, 2), "state": state, "texts": texts[:20]})
            if state == "in_game":
                break
        except Exception as exc:
            logger.warning("[poll][%s] OCR failed: %s", device_label, exc)
            polls.append({"t": round(time.time() - start, 2), "state": "ocr_error", "error": str(exc)})
        time.sleep(poll_sec)

    return {
        "device_id": device_id,
        "label": device_label,
        "room_id": room_id,
        "polls": polls,
        "last_texts": last_texts,
    }


def run_mirror_device_flow(
    *,
    game: GameProfile,
    actor: CaseActor,
    app_package: str,
    app_activity: str,
    verify_config_path: str,
    rpa_params: Dict[str, Any],
    device_id: str,
    device_label: str,
    ocr_client: RemoteOcrClient,
    artifact_dir: Optional[Path] = None,
    skip_login: bool = False,
    rpa_exec_id: str = "",
    case_run_id: str = "",
    case_ids: Optional[List[str]] = None,
    area_catalog: Optional[Any] = None,
) -> Dict[str, Any]:
    """单设备：同城游登录 → 可选大厅(OCR) → 进房(OCR) → 匹配 → 轮询状态(OCR)。"""
    from startup_verify.rpa.tongcheng_flow import (
        assert_game_foreground,
        capture_artifacts,
        click_first_search_result,
        click_start_play_button,
        input_search_keyword,
        open_search_page,
        open_tongcheng_app,
    )

    report: Dict[str, Any] = {
        "rpa_exec_id": rpa_exec_id,
        "case_run_id": case_run_id,
        "case_ids": list(case_ids or []),
        "device_id": device_id,
        "label": device_label,
        "account": actor.account,
        "room_id": actor.room_id,
        "ok": False,
        "steps": [],
    }

    if actor.enter_at_sec > 0:
        time.sleep(actor.enter_at_sec)

    if not skip_login:
        open_tongcheng_app(
            app_package,
            app_activity,
            float(rpa_params.get("app_launch_wait_sec", 15)),
            max_retries=int(rpa_params.get("app_launch_retries", 3)),
            device_label=device_label,
            device_id=device_id,
        )
        if artifact_dir:
            capture_artifacts(artifact_dir, "01_after_launch", device_id)
        assert_game_foreground(app_package, device_label, device_id)
        open_search_page(
            float(rpa_params.get("step_wait_sec", 2)),
            device_label=device_label,
            app_package=app_package,
            device_id=device_id,
        )
        input_search_keyword(game.search_keyword, float(rpa_params.get("step_wait_sec", 2)))
        click_first_search_result(
            game.search_keyword,
            game.game_match_text,
            float(rpa_params.get("search_result_wait_sec", 4)),
            float(rpa_params.get("step_wait_sec", 2)),
        )
        start_btn = game.start_play_button
        click_start_play_button(
            game.start_play_button_text,
            float(rpa_params.get("search_result_wait_sec", 4)),
            float(rpa_params.get("step_wait_sec", 2)),
            alternate_texts=game.start_play_button_texts or None,
            click_ratio=start_btn.click_ratio if start_btn else None,
            click_point=start_btn.click_point if start_btn else None,
            device_id=device_id,
        )
        report["steps"].append("login_and_enter_game")

    catalog: Optional[AreaCatalog] = None
    if isinstance(area_catalog, AreaCatalog):
        catalog = area_catalog
    elif isinstance(area_catalog, dict) and area_catalog.get("rooms"):
        catalog = AreaCatalog.from_dict(area_catalog)

    hall_target, room_target, nav_meta = resolve_hall_and_room_targets(
        game=game,
        catalog=catalog,
        actor=actor,
    )
    report["nav"] = nav_meta

    if hall_target is not None and hall_target.text:
        click_target(
            hall_target,
            device_id=device_id,
            device_label=device_label,
            ocr_client=ocr_client,
        )
        report["steps"].append(f"hall:ocr:{hall_target.text}")
    else:
        report["steps"].append("hall:skipped")

    click_target(
        room_target,
        device_id=device_id,
        device_label=device_label,
        ocr_client=ocr_client,
        skip_if_none=False,
    )
    report["steps"].append(f"room:ocr:{room_target.text}")

    click_match_button(device_id=device_id, button_text=game.match_button_text, ocr_client=ocr_client)
    report["steps"].append("match_click:ocr")

    poll = _poll_device_state(
        device_id=device_id,
        device_label=device_label,
        room_id=actor.room_id,
        timeout_sec=float(rpa_params.get("room_check_timeout_sec", 120)),
        poll_sec=float(rpa_params.get("room_check_poll_sec", 5)),
        ocr_client=ocr_client,
        artifact_dir=artifact_dir,
    )
    report.update(poll)
    report["ok"] = any(p.get("state") == "in_game" for p in poll.get("polls", []))
    return report
