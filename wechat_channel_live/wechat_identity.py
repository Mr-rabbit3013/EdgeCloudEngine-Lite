# -*- coding: utf-8 -*-
"""账号 ↔ 微信身份（主微信 / 微信分身）解析与 adb 启动。"""

from __future__ import annotations

import logging
import re
import subprocess
import time
from dataclasses import dataclass, replace
from typing import Any, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from wechat_channel_live.rpa.wechat_live_ui_config import WeChatLiveUIConfig
    from wechat_channel_live.scheduling_config import AccountConfig, DeviceConfig, SchedulingConfig

logger = logging.getLogger(__name__)

WECHAT_IDENTITY_MAIN = "main"
WECHAT_IDENTITY_CLONE = "clone"
VALID_WECHAT_IDENTITIES = frozenset({WECHAT_IDENTITY_MAIN, WECHAT_IDENTITY_CLONE})

DEFAULT_WECHAT_PACKAGE = "com.tencent.mm"
DEFAULT_WECHAT_ACTIVITY = "com.tencent.mm.ui.LauncherUI"


@dataclass(frozen=True)
class WeChatInstanceSpec:
    """单个账号实际使用的微信安装实例。"""

    identity: str
    wechat_package: str
    main_launcher_activity: str
    android_user: Optional[int] = None

    @property
    def is_clone(self) -> bool:
        return self.identity == WECHAT_IDENTITY_CLONE

    def matches(self, other: Optional["WeChatInstanceSpec"]) -> bool:
        if other is None:
            return False
        return (
            self.identity == other.identity
            and self.wechat_package == other.wechat_package
            and self.main_launcher_activity == other.main_launcher_activity
            and self.android_user == other.android_user
        )

    def to_log_label(self) -> str:
        user = self.android_user if self.android_user is not None else "default"
        return f"{self.identity} pkg={self.wechat_package} user={user}"


def normalize_wechat_identity(raw: Any, *, default: str = WECHAT_IDENTITY_MAIN) -> str:
    value = str(raw or default).strip().lower()
    if value not in VALID_WECHAT_IDENTITIES:
        raise ValueError(
            f"wechat_identity 必须是 {sorted(VALID_WECHAT_IDENTITIES)!r}，实际: {raw!r}"
        )
    return value


def _run_adb(cmd: list[str], *, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def _activity_component(app_package: str, app_activity: str) -> str:
    activity = (app_activity or DEFAULT_WECHAT_ACTIVITY).strip()
    if activity.startswith("."):
        return f"{app_package}/{activity}"
    if "/" in activity:
        return activity
    return f"{app_package}/{activity}"


def _parse_optional_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    return int(value)


def adb_list_android_users(device_id: str) -> list[str]:
    result = _run_adb(["adb", "-s", device_id, "shell", "pm", "list", "users"])
    return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]


def adb_guess_clone_android_user(device_id: str) -> Optional[int]:
    """推断系统「应用分身 / 双开」user id（排除无 shell 权限的平行空间 user）。"""
    candidates: list[tuple[int, int, str]] = []
    for line in adb_list_android_users(device_id):
        match = re.search(r"UserInfo\{(\d+):([^:}]+)", line)
        if not match:
            continue
        user_id = int(match.group(1))
        name = match.group(2).strip()
        if user_id == 0:
            continue
        if "分身" in name or "双开" in name:
            candidates.append((1, user_id, name))
        elif "dual" in name.lower() or "clone" in name.lower():
            candidates.append((2, user_id, name))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]))
    _, user_id, name = candidates[0]
    logger.info("[wechat_identity] 自动识别分身 user=%s name=%s device=%s", user_id, name, device_id)
    return user_id


def launch_wechat_instance(device_id: str, spec: WeChatInstanceSpec, *, stop_before_launch: bool = True) -> None:
    if stop_before_launch:
        _run_adb(["adb", "-s", device_id, "shell", "am", "force-stop", spec.wechat_package])
        if spec.is_clone and spec.wechat_package != DEFAULT_WECHAT_PACKAGE:
            _run_adb(["adb", "-s", device_id, "shell", "am", "force-stop", DEFAULT_WECHAT_PACKAGE])

    component = _activity_component(spec.wechat_package, spec.main_launcher_activity)
    cmd = ["adb", "-s", device_id, "shell", "am", "start"]
    if spec.android_user is not None:
        cmd.extend(["--user", str(spec.android_user)])
    cmd.extend(["-n", component])

    result = _run_adb(cmd)
    output = (result.stderr or result.stdout or "").strip()
    if result.returncode != 0 or "Error:" in output:
        raise RuntimeError(
            f"adb 启动微信失败 device={device_id} identity={spec.identity} "
            f"component={component} user={spec.android_user} output={output}"
        )
    logger.info(
        "[wechat_identity] adb 已启动 identity=%s device=%s %s",
        spec.identity,
        device_id,
        spec.to_log_label(),
    )


def apply_instance_to_ui(ui: "WeChatLiveUIConfig", spec: WeChatInstanceSpec) -> "WeChatLiveUIConfig":
    return replace(
        ui,
        wechat_package=spec.wechat_package,
        main_launcher_activity=spec.main_launcher_activity,
    )


def resolve_account_wechat_instance(
    account: Optional["AccountConfig"],
    cfg: "SchedulingConfig",
    device: Optional["DeviceConfig"],
    base_ui: "WeChatLiveUIConfig",
    *,
    device_id: str = "",
) -> WeChatInstanceSpec:
    from wechat_channel_live.scheduling_config import merge_wechat_ui_raw

    identity = normalize_wechat_identity(
        getattr(account, "wechat_identity", WECHAT_IDENTITY_MAIN) if account else WECHAT_IDENTITY_MAIN
    )
    merged_ui = merge_wechat_ui_raw(cfg, device)
    package = (getattr(account, "wechat_package", "") or "").strip() or base_ui.wechat_package
    activity = base_ui.main_launcher_activity

    android_user: Optional[int] = None
    account_user = getattr(account, "wechat_android_user", None) if account else None
    if account_user is not None:
        android_user = int(account_user)

    if identity == WECHAT_IDENTITY_CLONE:
        package = (
            (getattr(account, "wechat_package", "") or "").strip()
            or str(merged_ui.get("clone_wechat_package") or "").strip()
            or package
        )
        activity = (
            str(merged_ui.get("clone_main_launcher_activity") or "").strip()
            or activity
        )
        if android_user is None:
            android_user = _parse_optional_int(merged_ui.get("clone_android_user"))
        if android_user is None and device_id:
            android_user = adb_guess_clone_android_user(device_id)
        if package == DEFAULT_WECHAT_PACKAGE and android_user is None:
            raise ValueError(
                f"账号 {getattr(account, 'account_id', '?')} 配置为微信分身，"
                "但未指定 wechat_android_user / clone_android_user，且无法自动识别分身 user"
            )

    return WeChatInstanceSpec(
        identity=identity,
        wechat_package=package or DEFAULT_WECHAT_PACKAGE,
        main_launcher_activity=activity or DEFAULT_WECHAT_ACTIVITY,
        android_user=android_user if identity == WECHAT_IDENTITY_CLONE else None,
    )


def resolve_account_wechat_instance_by_id(
    cfg: "SchedulingConfig",
    device: Optional["DeviceConfig"],
    base_ui: "WeChatLiveUIConfig",
    account_id: str,
) -> WeChatInstanceSpec:
    from wechat_channel_live.scheduling_config import find_account

    account = find_account(cfg, account_id)
    device_id = (device.device_id if device else "") or ""
    return resolve_account_wechat_instance(account, cfg, device, base_ui, device_id=device_id)


def prepare_wechat_launch(
    device_id: str,
    spec: WeChatInstanceSpec,
    *,
    resume_in_live_room: bool = False,
) -> bool:
    """
    分身且非续播：adb 先拉起，返回 True 表示后续 Appium 应 skip start_app。
    主微信：返回 False，由 Appium start_app 负责。
    """
    if spec.is_clone and not resume_in_live_room:
        launch_wechat_instance(device_id, spec)
        time.sleep(2.0)
        return True
    return resume_in_live_room
