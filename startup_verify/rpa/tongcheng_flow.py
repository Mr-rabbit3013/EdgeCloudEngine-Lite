from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Tuple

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
    can_mark_mode_screen_ready,
    is_android_desktop_screen,
    is_game_activity,
    is_home_screen,
    is_tongcheng_hall_screen,
)


def _adb_start_app(device_id: str, app_package: str, app_activity: str) -> None:
    activity = app_activity.strip()
    if activity.startswith("."):
        component = f"{app_package}/{activity}"
    elif "/" in activity:
        component = activity
    else:
        component = f"{app_package}/{activity}"
    cmd = ["adb", "-s", device_id, "shell", "am", "start", "-n", component]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
    if result.returncode != 0:
        logger.warning(
            "[flow][%s] adb start failed rc=%s stderr=%s",
            device_id,
            result.returncode,
            (result.stderr or result.stdout or "").strip(),
        )


def _adb_tap(device_id: str, x: int, y: int) -> None:
    from startup_verify.rpa.ocr_helper import adb_tap

    adb_tap(device_id, x, y)


def _capture_ocr_state(device_id: str = "") -> Tuple[Path, list[Dict[str, Any]], str]:
    from auto_engine_client.api.appium.automator import get_page
    from startup_verify.rpa.ocr_helper import capture_screen_png, ocr_image

    png = capture_screen_png(device_id)
    try:
        return png, ocr_image(png), get_page() or ""
    except Exception:
        try:
            png.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _release_png(png: Path) -> None:
    try:
        png.unlink(missing_ok=True)
    except OSError:
        pass


def _verify_tongcheng_foreground(
    app_package: str,
    *,
    device_label: str = "",
    device_id: str = "",
) -> bool:
    png, results, activity = _capture_ocr_state(device_id)
    try:
        if is_android_desktop_screen(results, activity):
            logger.warning(
                "[flow][%s] OCR 判定仍在 Android 桌面 activity=%s",
                device_label or device_id or "device",
                activity or "(empty)",
            )
            return False
        if is_tongcheng_hall_screen(results):
            return True
        if is_game_activity(activity, app_package):
            return True
        logger.warning(
            "[flow][%s] OCR 未识别到大厅页 activity=%s texts=%s",
            device_label or device_id or "device",
            activity or "(empty)",
            _joined_preview(results),
        )
        return False
    finally:
        _release_png(png)


def _joined_preview(results: list[Dict[str, Any]], limit: int = 8) -> str:
    texts = [str(item.get("text", "")).strip() for item in results if str(item.get("text", "")).strip()]
    return "|".join(texts[:limit])


def open_tongcheng_app(
    app_package: str,
    app_activity: str,
    wait_sec: float,
    *,
    max_retries: int = 3,
    device_label: str = "",
    device_id: str = "",
) -> None:
    from auto_engine_client.api.appium.automator import get_page, start_app

    label = device_label or device_id or "device"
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
        if device_id and not _verify_tongcheng_foreground(
            app_package,
            device_label=label,
            device_id=device_id,
        ):
            logger.warning("[flow][%s] Appium 启动后仍不在大厅，尝试 adb am start", label)
            _adb_start_app(device_id, app_package, app_activity)
            time.sleep(wait_sec)
        last_activity = get_page() or ""
        if _verify_tongcheng_foreground(app_package, device_label=label, device_id=device_id):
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


def assert_game_foreground(
    app_package: str,
    device_label: str = "",
    device_id: str = "",
) -> None:
    label = device_label or device_id or "device"
    if _verify_tongcheng_foreground(app_package, device_label=label, device_id=device_id):
        return
    from auto_engine_client.api.appium.automator import get_page

    activity = get_page() or ""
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
    device_id: str = "",
    app_package: str = "",
    app_activity: str = "",
    app_launch_wait_sec: float = 10.0,
    app_launch_retries: int = 3,
) -> None:
    label = device_label or device_id or "device"
    logger.info("[flow][%s] 重新导航：搜索 -> 开始玩 -> 模式选择页", label)
    if app_package and app_activity and device_id:
        open_tongcheng_app(
            app_package,
            app_activity,
            app_launch_wait_sec,
            max_retries=app_launch_retries,
            device_label=label,
            device_id=device_id,
        )
    open_search_page(step_wait_sec, device_label=label, app_package=app_package, device_id=device_id)
    input_search_keyword(search_keyword, step_wait_sec)
    click_first_search_result(search_keyword, game_match_text, search_result_wait_sec, step_wait_sec)
    click_start_play_button(start_play_button_text, search_result_wait_sec, step_wait_sec)


def open_search_page(
    step_wait_sec: float,
    *,
    device_label: str = "",
    app_package: str = "",
    device_id: str = "",
) -> None:
    label = device_label or device_id or "device"
    if app_package and device_id:
        if not _verify_tongcheng_foreground(app_package, device_label=label, device_id=device_id):
            raise RuntimeError(f"[{label}] 打开搜索前不在同城游大厅")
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

    last_err: Optional[Exception] = None
    for attempt in range(1, 4):
        for selector in _get_search_input_selectors():
            try:
                if wait(selector, timeout=3.0):
                    if text(selector, keyword, timeout=5.0):
                        logger.info("[flow] input keyword=%s attempt=%s", keyword, attempt)
                        time.sleep(step_wait_sec)
                        return
            except Exception as exc:
                last_err = exc
                logger.warning(
                    "[flow] search input failed attempt=%s selector=%s err=%s",
                    attempt,
                    selector,
                    exc,
                )
                time.sleep(0.8)
                break
    detail = f" ({last_err})" if last_err else ""
    raise RuntimeError(f"未找到搜索输入框，无法输入「{keyword}」{detail}")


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


_DEFAULT_START_PLAY_TEXTS = ("开始玩", "玩玩看")


def _resolve_start_play_texts(
    button_text: str,
    alternate_texts: Optional[Iterable[str]] = None,
) -> list[str]:
    texts: list[str] = []
    for raw in [button_text, *(alternate_texts or ()), *_DEFAULT_START_PLAY_TEXTS]:
        token = str(raw).strip()
        if token and token not in texts:
            texts.append(token)
    return texts


def click_start_play_button(
    button_text: str,
    result_wait_sec: float,
    step_wait_sec: float,
    *,
    alternate_texts: Optional[Iterable[str]] = None,
    click_ratio: Optional[Tuple[float, float]] = None,
    click_point: Optional[Tuple[int, int]] = None,
    device_id: str = "",
) -> None:
    """点击游戏详情页右侧的「开始玩」/「玩玩看」等入口按钮。"""
    from auto_engine_client.api.by import By

    time.sleep(result_wait_sec)
    button_texts = _resolve_start_play_texts(button_text, alternate_texts)

    play_selectors = [By.res("com.uc108.mobile.gamecenter:id/btn_open")]
    for text in button_texts:
        play_selectors.extend(
            [
                By.text(text),
                By.text_contains(text),
                By.desc_contains(text),
            ]
        )

    if _click_first(play_selectors, timeout=8.0):
        logger.info("[flow] clicked start play button texts=%s", button_texts)
        time.sleep(step_wait_sec)
        return

    for text in button_texts:
        if _click_by_ocr(text):
            logger.info("[flow] clicked start play button via OCR text=%s", text)
            time.sleep(step_wait_sec)
            return

    if click_point or click_ratio:
        if click_point:
            x, y = click_point
            via = "click_point"
        else:
            assert click_ratio is not None
            from startup_verify.rpa.ocr_helper import get_device_display_size

            width, height = get_device_display_size(device_id)
            x = max(1, min(width - 1, int(width * click_ratio[0])))
            y = max(1, min(height - 1, int(height * click_ratio[1])))
            via = "click_ratio"
        _adb_tap(device_id, x, y)
        logger.info("[flow] clicked start play button via=%s (%s,%s)", via, x, y)
        time.sleep(step_wait_sec)
        return

    tried = " / ".join(button_texts)
    raise RuntimeError(f"未找到开始按钮（已尝试：{tried}）")


def run_search_and_open_game(
    *,
    app_package: str,
    app_activity: str,
    search_keyword: str,
    game_match_text: str,
    start_play_button_text: str,
    app_launch_wait_sec: float,
    app_launch_retries: int = 3,
    step_wait_sec: float,
    search_result_wait_sec: float,
    device_label: str = "",
    device_id: str = "",
) -> str:
    """打开同城游 → 搜索 → 选首条结果 → 点击「开始玩」；进入游戏加载即视为完成。"""
    label = device_label or device_id or "device"
    open_tongcheng_app(
        app_package,
        app_activity,
        app_launch_wait_sec,
        max_retries=app_launch_retries,
        device_label=label,
        device_id=device_id,
    )
    open_search_page(
        step_wait_sec,
        device_label=label,
        app_package=app_package,
        device_id=device_id,
    )
    input_search_keyword(search_keyword, step_wait_sec)
    click_first_search_result(search_keyword, game_match_text, search_result_wait_sec, step_wait_sec)
    click_start_play_button(start_play_button_text, search_result_wait_sec, step_wait_sec)
    from auto_engine_client.api.appium.automator import get_page

    activity = get_page() or ""
    logger.info("[flow][%s] search+open_game done activity=%s", label, activity or "(empty)")
    return activity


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
    """等待全部设备进入模式选择页后，统一点击指定模式（adb 截屏 OCR + adb tap）。"""
    from startup_verify.rpa.mode_ui_config import resolve_mode_click_point
    from startup_verify.rpa.ocr_helper import (
        capture_screen_png,
        find_text_center,
        get_device_display_size,
        ocr_image,
    )
    from startup_verify.server.mode_sync import (
        load_mode_click_point,
        mark_mode_screen_ready,
        save_mode_click_point,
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
    saved_click_center: Optional[Tuple[int, int]] = None

    logger.info("[flow][%s] 等待进入模式选择页 mode=%s timeout=%ss ...", label, mode_name, mode_screen_timeout_sec)
    while time.time() < deadline:
        attempt += 1
        png = capture_screen_png(device_id)
        try:
            if artifact_dir and attempt <= 12:
                target = artifact_dir / "mode_screen" / f"poll_{attempt:03d}.png"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(png.read_bytes())

            results = ocr_image(png)
            if can_mark_mode_screen_ready(results, all_modes):
                center = find_text_center(results, mode_name)
                if center:
                    saved_click_center = center
                else:
                    width, height = get_device_display_size(device_id)
                    saved_click_center = resolve_mode_click_point(mode_name, width, height)
                mode_screen_ready = True
                logger.info(
                    "[flow][%s] adb OCR 检测到模式选择页 (attempt=%s center=%s)",
                    label,
                    attempt,
                    saved_click_center,
                )
                mark_mode_screen_ready(sync_path, device_id, label)
                if saved_click_center:
                    save_mode_click_point(sync_path, device_id, *saved_click_center)
                break
        finally:
            _release_png(png)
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

    def _resolve_click_point(results: list[Dict[str, Any]]) -> Tuple[int, int, str]:
        loaded = load_mode_click_point(sync_path, device_id)
        if loaded:
            return loaded[0], loaded[1], "saved"
        center = find_text_center(results, mode_name) or saved_click_center
        if center:
            return center[0], center[1], "ocr"
        width, height = get_device_display_size(device_id)
        x, y = resolve_mode_click_point(mode_name, width, height)
        return x, y, "coordinate"

    png = capture_screen_png(device_id)
    try:
        results = ocr_image(png)
        x, y, via = _resolve_click_point(results)
        _adb_tap(device_id, x, y)
        logger.info(
            "[flow][%s] synchronized adb tap mode=%s via %s (%s,%s)",
            label,
            mode_name,
            via,
            x,
            y,
        )
    finally:
        _release_png(png)

    time.sleep(step_wait_sec)

    verify_png = capture_screen_png(device_id)
    try:
        verify_results = ocr_image(verify_png)
        if can_mark_mode_screen_ready(verify_results, all_modes):
            x, y, via = _resolve_click_point(verify_results)
            logger.warning(
                "[flow][%s] 首次 adb tap 后仍在模式页，重试 mode=%s via=%s (%s,%s)",
                label,
                mode_name,
                via,
                x,
                y,
            )
            _adb_tap(device_id, x, y)
            time.sleep(step_wait_sec)
    finally:
        _release_png(verify_png)


def capture_artifacts(out_dir: Path, tag: str, device_id: str = "") -> None:
    from auto_engine_client.api.appium.automator import dump, snapshot
    from startup_verify.rpa.ocr_helper import capture_device_png

    out_dir.mkdir(parents=True, exist_ok=True)
    dump(str(out_dir / f"{tag}.xml"))
    png_path = out_dir / f"{tag}.png"
    if device_id:
        png = capture_device_png(device_id)
        try:
            png_path.write_bytes(png.read_bytes())
        finally:
            _release_png(png)
    else:
        snapshot(str(png_path))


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
        device_id=device_id,
    )
    if artifact_dir:
        capture_artifacts(artifact_dir, "01_after_launch", device_id)
    assert_game_foreground(app_package, device_label, device_id)
    open_search_page(
        step_wait_sec,
        device_label=device_label,
        app_package=app_package,
        device_id=device_id,
    )
    if artifact_dir:
        capture_artifacts(artifact_dir, "02_search_open", device_id)
    input_search_keyword(search_keyword, step_wait_sec)
    if artifact_dir:
        capture_artifacts(artifact_dir, "03_after_input", device_id)
    click_first_search_result(search_keyword, game_match_text, search_result_wait_sec, step_wait_sec)
    if artifact_dir:
        capture_artifacts(artifact_dir, "04_after_click_result", device_id)
    click_start_play_button(start_play_button_text, search_result_wait_sec, step_wait_sec)
    if artifact_dir:
        capture_artifacts(artifact_dir, "05_after_start_play", device_id)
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
        capture_artifacts(artifact_dir, "06_after_select_mode", device_id)

    game_cfg = load_game_verify_config(game_name, game_config_path)
    room_result = wait_for_room_ready(
        cfg=game_cfg,
        artifact_dir=artifact_dir,
        device_label=device_label or game_mode,
        device_id=device_id,
    )
    if artifact_dir:
        capture_artifacts(artifact_dir, "07_after_room_verify", device_id)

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
