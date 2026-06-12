from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

logger = logging.getLogger(__name__)

SEARCH_ENTRY_SELECTORS = None
SEARCH_INPUT_SELECTORS = None


def _ensure_sdk() -> None:
    from startup_verify.rpa.appium_bootstrap import ensure_desktop_sdk_on_path

    ensure_desktop_sdk_on_path()


def _get_search_entry_selectors():
    global SEARCH_ENTRY_SELECTORS
    if SEARCH_ENTRY_SELECTORS is None:
        from auto_engine_client.api.by import By

        SEARCH_ENTRY_SELECTORS = [
            By.desc_contains("搜索"),
            By.text("搜索"),
            By.text_contains("搜索"),
            By.res("com.uc108.mobile.gamecenter:id/search"),
            By.res("com.uc108.mobile.gamecenter:id/tv_search"),
            By.res("com.uc108.mobile.gamecenter:id/ll_search"),
            By.res("com.uc108.mobile.gamecenter:id/search_layout"),
        ]
    return SEARCH_ENTRY_SELECTORS


def _get_search_input_selectors():
    global SEARCH_INPUT_SELECTORS
    if SEARCH_INPUT_SELECTORS is None:
        from auto_engine_client.api.by import By

        SEARCH_INPUT_SELECTORS = [
            By.res("com.uc108.mobile.gamecenter:id/search_et"),
            By.res("com.uc108.mobile.gamecenter:id/et_search"),
            By.res("com.uc108.mobile.gamecenter:id/search_edit"),
            By.clazz("android.widget.EditText"),
        ]
    return SEARCH_INPUT_SELECTORS


def _click_first(selectors: Iterable, timeout: float = 3.0) -> bool:
    from auto_engine_client.api.appium.automator import click_by_selector, wait

    for selector in selectors:
        if wait(selector, timeout=timeout):
            if click_by_selector(selector, timeout=timeout):
                logger.info("[flow] clicked selector=%s", selector)
                return True
    return False


def _click_by_ocr(keyword: str) -> bool:
    from startup_verify.rpa.ocr_helper import click_text_on_screen

    try:
        return click_text_on_screen(keyword)
    except Exception as exc:
        logger.warning("[flow] OCR click failed keyword=%s err=%s", keyword, exc)
    return False


from startup_verify.rpa.screen_state import (
    is_game_activity,
    is_home_screen,
    is_launcher_activity,
    is_mode_selection_screen,
)


def open_tongcheng_app(
    app_package: str,
    app_activity: str,
    wait_sec: float,
    *,
    max_retries: int = 3,
    device_label: str = "",
) -> None:
    from auto_engine_client.api.appium.automator import get_page, start_app

    label = device_label or "device"
    last_activity = ""
    retries = max(1, max_retries)
    for attempt in range(1, retries + 1):
        logger.info(
            "[flow][%s] start_app attempt=%s/%s package=%s activity=%s",
            label,
            attempt,
            retries,
            app_package,
            app_activity,
        )
        start_app(app_package, app_activity)
        time.sleep(wait_sec)
        last_activity = get_page() or ""
        if is_game_activity(last_activity, app_package):
            logger.info("[flow][%s] app in foreground activity=%s", label, last_activity)
            return
        logger.warning(
            "[flow][%s] app not in foreground attempt=%s activity=%s",
            label,
            attempt,
            last_activity or "(empty)",
        )
    raise RuntimeError(
        f"[{label}] 同城游未成功启动，当前 Activity={last_activity or '(empty)'}"
    )


def assert_game_foreground(app_package: str, device_label: str = "") -> None:
    from auto_engine_client.api.appium.automator import get_page

    activity = get_page() or ""
    if is_game_activity(activity, app_package):
        return
    label = device_label or "device"
    raise RuntimeError(
        f"[{label}] 当前不在同城游内，Activity={activity or '(empty)'}"
    )


def navigate_to_mode_screen(
    *,
    search_keyword: str,
    game_match_text: str,
    start_play_button_text: str,
    step_wait_sec: float,
    search_result_wait_sec: float,
    device_label: str = "",
) -> None:
    label = device_label or "device"
    logger.info("[flow][%s] 重新导航：搜索 -> 开始玩 -> 模式选择页", label)
    open_search_page(step_wait_sec)
    input_search_keyword(search_keyword, step_wait_sec)
    click_first_search_result(search_keyword, game_match_text, search_result_wait_sec, step_wait_sec)
    click_start_play_button(start_play_button_text, search_result_wait_sec, step_wait_sec)


def open_search_page(step_wait_sec: float) -> None:
    time.sleep(step_wait_sec)
    if _click_first(_get_search_entry_selectors(), timeout=4.0):
        time.sleep(step_wait_sec)
        return
    if _click_by_ocr("搜索"):
        time.sleep(step_wait_sec)
        return
    raise RuntimeError("未找到搜索入口，请检查 UI 或在 verify_config 中补充坐标")


def input_search_keyword(keyword: str, step_wait_sec: float) -> None:
    from auto_engine_client.api.appium.automator import text, wait

    for selector in _get_search_input_selectors():
        if wait(selector, timeout=3.0):
            if text(selector, keyword, timeout=5.0):
                logger.info("[flow] input keyword=%s", keyword)
                time.sleep(step_wait_sec)
                return
    raise RuntimeError(f"未找到搜索输入框，无法输入「{keyword}」")


def click_first_search_result(
    search_keyword: str,
    game_match_text: str,
    result_wait_sec: float,
    step_wait_sec: float,
) -> None:
    """点击搜索联想列表中的第一条结果（如「独食-独食-android」）。"""
    from auto_engine_client.api.by import By
    from auto_engine_client.api.appium.automator import click_by_selector, wait

    time.sleep(result_wait_sec)

    first_result_text = game_match_text or f"{search_keyword}-{search_keyword}-android"
    result_selectors = [
        By.xpath(
            '//android.widget.ListView[@resource-id="com.uc108.mobile.gamecenter:id/search_key_lv"]'
            "/android.widget.RelativeLayout[1]"
        ),
        By.xpath(
            '//android.widget.ListView[@resource-id="com.uc108.mobile.gamecenter:id/search_key_lv"]/*[1]'
        ),
        By.res("com.uc108.mobile.gamecenter:id/search_key_lv").has_child(
            By.text(first_result_text)
        ),
        By.text(first_result_text),
        By.text_contains(f"{search_keyword}-"),
    ]

    if _click_first(result_selectors, timeout=5.0):
        logger.info("[flow] clicked first search result text=%s", first_result_text)
        time.sleep(step_wait_sec)
        return

    if _click_by_ocr(first_result_text.split("-")[0]):
        logger.info("[flow] clicked first search result via OCR keyword=%s", search_keyword)
        time.sleep(step_wait_sec)
        return

    raise RuntimeError(f"未能点击第一条搜索结果（期望：{first_result_text}）")


def click_start_play_button(button_text: str, result_wait_sec: float, step_wait_sec: float) -> None:
    """点击游戏详情页右侧的「开始玩」按钮。"""
    from auto_engine_client.api.by import By

    time.sleep(result_wait_sec)
    play_selectors = [
        By.res("com.uc108.mobile.gamecenter:id/btn_open"),
        By.text(button_text),
        By.text_contains(button_text),
        By.desc_contains(button_text),
    ]

    if _click_first(play_selectors, timeout=8.0):
        logger.info("[flow] clicked start play button text=%s", button_text)
        time.sleep(step_wait_sec)
        return

    if _click_by_ocr(button_text):
        logger.info("[flow] clicked start play button via OCR text=%s", button_text)
        time.sleep(step_wait_sec)
        return

    raise RuntimeError(f"未找到「{button_text}」按钮")


def click_game_mode(
    mode_name: str,
    *,
    all_modes: list[str],
    all_device_ids: list[str],
    device_id: str,
    mode_sync_dir: str,
    mode_sync_post_ready_delay_sec: float,
    mode_sync_timeout_sec: float,
    device_label: str,
    app_package: str,
    app_activity: str,
    search_keyword: str,
    game_match_text: str,
    start_play_button_text: str,
    app_launch_wait_sec: float,
    app_launch_retries: int,
    mode_wait_sec: float,
    step_wait_sec: float,
    search_result_wait_sec: float,
    mode_screen_timeout_sec: float,
    mode_screen_poll_sec: float,
    artifact_dir: Optional[Path] = None,
) -> None:
    """等待全部设备进入模式选择页后，统一点击指定模式（OCR 优先，坐标兜底）。"""
    from auto_engine_client.api.appium.automator import click, get_display_height, get_display_width, get_page
    from startup_verify.rpa.mode_ui_config import resolve_mode_click_point
    from startup_verify.rpa.ocr_helper import capture_screen_png, find_text_center, ocr_image
    from startup_verify.server.mode_sync import (
        mark_mode_screen_ready,
        wait_for_synchronized_mode_click,
    )

    label = device_label or device_id or "device"
    if mode_wait_sec > 0:
        time.sleep(mode_wait_sec)

    sync_path = Path(mode_sync_dir) if mode_sync_dir else None
    if not sync_path or not all_device_ids or not device_id:
        raise RuntimeError("模式同步目录或设备列表未配置，无法统一点击模式")

    deadline = time.time() + mode_screen_timeout_sec
    attempt = 0
    mode_screen_ready = False

    logger.info("[flow][%s] 等待进入模式选择页 mode=%s timeout=%ss ...", label, mode_name, mode_screen_timeout_sec)
    while time.time() < deadline:
        attempt += 1
        png = capture_screen_png()
        try:
            if artifact_dir and attempt <= 12:
                target = artifact_dir / "mode_screen" / f"poll_{attempt:03d}.png"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(png.read_bytes())

            results = ocr_image(png)
            if is_mode_selection_screen(results, all_modes):
                mode_screen_ready = True
                logger.info("[flow][%s] 检测到模式选择页 (attempt=%s)", label, attempt)
                mark_mode_screen_ready(sync_path, device_id, label)
                break

            activity = get_page() or ""
            if (
                attempt >= 6
                and activity
                and not is_launcher_activity(activity)
                and not is_home_screen(results, activity, all_modes)
                and is_game_activity(activity, app_package)
                and "hallhome" not in activity.lower()
            ):
                mode_screen_ready = True
                logger.info(
                    "[flow][%s] OCR 未命中模式名，按 Activity 判定已在游戏内页 activity=%s (attempt=%s)",
                    label,
                    activity,
                    attempt,
                )
                mark_mode_screen_ready(sync_path, device_id, label)
                break

            if is_home_screen(results, activity, all_modes):
                logger.warning(
                    "[flow][%s] 检测到桌面 activity=%s，重新启动并尝试回到模式页",
                    label,
                    activity or "(empty)",
                )
                open_tongcheng_app(
                    app_package,
                    app_activity,
                    app_launch_wait_sec,
                    max_retries=app_launch_retries,
                    device_label=label,
                )
                try:
                    navigate_to_mode_screen(
                        search_keyword=search_keyword,
                        game_match_text=game_match_text,
                        start_play_button_text=start_play_button_text,
                        step_wait_sec=step_wait_sec,
                        search_result_wait_sec=search_result_wait_sec,
                        device_label=label,
                    )
                except Exception as exc:
                    logger.warning(
                        "[flow][%s] 桌面恢复导航未完成，继续等待模式页 OCR: %s",
                        label,
                        exc,
                    )
        finally:
            try:
                png.unlink(missing_ok=True)
            except OSError:
                pass
        time.sleep(mode_screen_poll_sec)

    if not mode_screen_ready:
        raise RuntimeError(f"[{label}] 超时未进入模式选择页，无法选择「{mode_name}」")

    wait_for_synchronized_mode_click(
        sync_path,
        device_id,
        all_device_ids,
        device_label=label,
        post_ready_delay_sec=mode_sync_post_ready_delay_sec,
        timeout_sec=mode_sync_timeout_sec,
    )

    png = capture_screen_png()
    try:
        results = ocr_image(png)
        center = find_text_center(results, mode_name)
        if center:
            click(center[0], center[1])
            logger.info(
                "[flow][%s] synchronized click mode=%s via OCR center=%s",
                label,
                mode_name,
                center,
            )
        else:
            width, height = get_display_width(), get_display_height()
            x, y = resolve_mode_click_point(mode_name, width, height)
            click(x, y)
            logger.info(
                "[flow][%s] synchronized click mode=%s via coordinate (%s,%s) screen=%sx%s",
                label,
                mode_name,
                x,
                y,
                width,
                height,
            )
    finally:
        try:
            png.unlink(missing_ok=True)
        except OSError:
            pass

    time.sleep(step_wait_sec)


def capture_artifacts(out_dir: Path, tag: str) -> None:
    from auto_engine_client.api.appium.automator import dump, snapshot

    out_dir.mkdir(parents=True, exist_ok=True)
    dump(str(out_dir / f"{tag}.xml"))
    snapshot(str(out_dir / f"{tag}.png"))


def run_tongcheng_search_flow(
    *,
    app_package: str,
    app_activity: str,
    search_keyword: str,
    game_match_text: str,
    start_play_button_text: str,
    game_mode: str,
    game_name: str,
    game_config_path: str,
    app_launch_wait_sec: float,
    app_launch_retries: int = 3,
    step_wait_sec: float,
    search_result_wait_sec: float,
    mode_select_wait_sec: float,
    mode_screen_timeout_sec: float,
    mode_screen_poll_sec: float,
    mode_sync_timeout_sec: float,
    game_modes: list[str],
    all_device_ids: list[str],
    device_id: str,
    mode_sync_dir: str,
    mode_sync_post_ready_delay_sec: float,
    device_label: str = "",
    artifact_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    from startup_verify.game_config import load_game_verify_config
    from startup_verify.rpa.room_verify import wait_for_room_ready

    _ensure_sdk()
    open_tongcheng_app(
        app_package,
        app_activity,
        app_launch_wait_sec,
        max_retries=app_launch_retries,
        device_label=device_label,
    )
    if artifact_dir:
        capture_artifacts(artifact_dir, "01_after_launch")
    assert_game_foreground(app_package, device_label)
    open_search_page(step_wait_sec)
    if artifact_dir:
        capture_artifacts(artifact_dir, "02_search_open")
    input_search_keyword(search_keyword, step_wait_sec)
    if artifact_dir:
        capture_artifacts(artifact_dir, "03_after_input")
    click_first_search_result(search_keyword, game_match_text, search_result_wait_sec, step_wait_sec)
    if artifact_dir:
        capture_artifacts(artifact_dir, "04_after_click_result")
    click_start_play_button(start_play_button_text, search_result_wait_sec, step_wait_sec)
    if artifact_dir:
        capture_artifacts(artifact_dir, "05_after_start_play")
    click_game_mode(
        game_mode,
        all_modes=game_modes,
        all_device_ids=all_device_ids,
        device_id=device_id,
        mode_sync_dir=mode_sync_dir,
        mode_sync_post_ready_delay_sec=mode_sync_post_ready_delay_sec,
        mode_sync_timeout_sec=mode_sync_timeout_sec,
        device_label=device_label,
        app_package=app_package,
        app_activity=app_activity,
        search_keyword=search_keyword,
        game_match_text=game_match_text,
        start_play_button_text=start_play_button_text,
        app_launch_wait_sec=app_launch_wait_sec,
        app_launch_retries=app_launch_retries,
        mode_wait_sec=mode_select_wait_sec,
        step_wait_sec=step_wait_sec,
        search_result_wait_sec=search_result_wait_sec,
        mode_screen_timeout_sec=mode_screen_timeout_sec,
        mode_screen_poll_sec=mode_screen_poll_sec,
        artifact_dir=artifact_dir,
    )
    if artifact_dir:
        capture_artifacts(artifact_dir, "06_after_select_mode")

    game_cfg = load_game_verify_config(game_name, game_config_path)
    room_result = wait_for_room_ready(
        cfg=game_cfg,
        artifact_dir=artifact_dir,
        device_label=device_label or game_mode,
    )
    if artifact_dir:
        capture_artifacts(artifact_dir, "07_after_room_verify")

    result = room_result.to_dict()
    result["game_mode"] = game_mode
    result["search_keyword"] = search_keyword
    logger.info(
        "[flow] finished game=%s mode=%s startup_success=%s message=%s",
        game_name,
        game_mode,
        result.get("startup_success"),
        result.get("message"),
    )
    return result
