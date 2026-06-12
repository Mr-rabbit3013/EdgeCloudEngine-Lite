from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import List

logger = logging.getLogger(__name__)

CLICK_AT_FILENAME = "mode_click_at.txt"
READY_SUFFIX = ".mode_ready"
CLICK_POINT_SUFFIX = ".mode_click.txt"


def safe_device_name(device_id: str) -> str:
    return device_id.replace(":", "_").replace("/", "_")


def make_mode_sync_dir(base_dir: Path) -> Path:
    sync_dir = base_dir / "_mode_sync" / str(int(time.time() * 1000))
    sync_dir.mkdir(parents=True, exist_ok=True)
    logger.info("[mode_sync] sync_dir=%s", sync_dir)
    return sync_dir


def mark_mode_screen_ready(sync_dir: Path, device_id: str, device_label: str = "") -> None:
    path = sync_dir / f"{safe_device_name(device_id)}{READY_SUFFIX}"
    path.write_text(str(time.time()), encoding="utf-8")
    logger.info("[mode_sync][%s] 已就绪，等待其他设备 mode_screen ready", device_label or device_id)


def save_mode_click_point(sync_dir: Path, device_id: str, x: int, y: int) -> None:
    path = sync_dir / f"{safe_device_name(device_id)}{CLICK_POINT_SUFFIX}"
    path.write_text(f"{x},{y}", encoding="utf-8")
    logger.info("[mode_sync][%s] 保存模式点击坐标 (%s,%s)", device_id, x, y)


def load_mode_click_point(sync_dir: Path, device_id: str) -> tuple[int, int] | None:
    path = sync_dir / f"{safe_device_name(device_id)}{CLICK_POINT_SUFFIX}"
    if not path.exists():
        return None
    parts = path.read_text(encoding="utf-8").strip().split(",")
    if len(parts) != 2:
        return None
    try:
        return int(parts[0]), int(parts[1])
    except ValueError:
        return None


def _all_ready(sync_dir: Path, device_ids: List[str]) -> bool:
    return all((sync_dir / f"{safe_device_name(did)}{READY_SUFFIX}").exists() for did in device_ids)


def wait_for_synchronized_mode_click(
    sync_dir: Path,
    device_id: str,
    all_device_ids: List[str],
    *,
    device_label: str = "",
    post_ready_delay_sec: float = 2.0,
    timeout_sec: float = 120.0,
) -> float:
    """
    等待全部设备进入模式选择页，再统一返回 click_at 时间戳。
    """
    label = device_label or device_id
    deadline = time.time() + timeout_sec

    while time.time() < deadline:
        ready_count = sum(
            1
            for did in all_device_ids
            if (sync_dir / f"{safe_device_name(did)}{READY_SUFFIX}").exists()
        )
        if ready_count < len(all_device_ids):
            logger.info(
                "[mode_sync][%s] 同步等待 %s/%s 台已进入模式选择页 ...",
                label,
                ready_count,
                len(all_device_ids),
            )
        if _all_ready(sync_dir, all_device_ids):
            break
        time.sleep(0.5)
    else:
        missing = [
            did
            for did in all_device_ids
            if not (sync_dir / f"{safe_device_name(did)}{READY_SUFFIX}").exists()
        ]
        raise TimeoutError(f"模式选择页同步超时，未就绪设备: {missing}")

    click_at_file = sync_dir / CLICK_AT_FILENAME
    if not click_at_file.exists():
        click_at = time.time() + post_ready_delay_sec
        click_at_file.write_text(f"{click_at:.6f}", encoding="utf-8")
        logger.info("[mode_sync] 全部就绪，设定统一点击时间 click_at=%.3f", click_at)
    else:
        click_at = float(click_at_file.read_text(encoding="utf-8").strip())

    remaining = click_at - time.time()
    if remaining > 0:
        logger.info("[mode_sync][%s] 等待 %.2fs 后与全体设备一起点击模式", label, remaining)
        time.sleep(remaining)
    return click_at


def cleanup_mode_sync_dir(sync_dir: Path) -> None:
    try:
        for path in sync_dir.glob("*"):
            path.unlink(missing_ok=True)
        sync_dir.rmdir()
    except OSError:
        pass
