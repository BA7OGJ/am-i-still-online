"""电源模式采集（`power_mode`）：power-profiles-daemon 优先，ACPI platform_profile 兜底。

两种来源的顺序：

1. `powerprofilesctl get` → `performance` / `balanced` / `power-saver`
   （子进程**可注入**，不依赖 dbus-python）；
2. `/sys/firmware/acpi/platform_profile` → `performance` / `balanced` / `low-power`
   （`low-power` 归一为 `power-saver`）。

红线（agent.md §6.3）：两个来源都拿不到、或取值无法识别时返回 `unavailable`，
**绝不猜一个默认模式**。
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from presence_client_core.models import CollectResult

DEFAULT_COMMAND: tuple[str, ...] = ("powerprofilesctl", "get")
DEFAULT_PLATFORM_PROFILE = "/sys/firmware/acpi/platform_profile"

#: 上报给服务端的取值集合（与 power-profiles-daemon 对齐）。
MODE_VALUES: tuple[str, ...] = ("performance", "balanced", "power-saver")

#: 兼容各来源的写法差异，统一归一到 MODE_VALUES。
_ALIASES: dict[str, str] = {
    "performance": "performance",
    "balanced": "balanced",
    "power-saver": "power-saver",
    "power_saver": "power-saver",
    "powersaver": "power-saver",
    "saver": "power-saver",
    "low-power": "power-saver",
    "low_power": "power-saver",
    "lowpower": "power-saver",
}


def _run_command(command: Sequence[str]) -> str:
    """默认子进程实现（不走 shell，超时保护）；测试注入假 runner。"""
    completed = subprocess.run(  # noqa: S603 - 固定参数列表，无 shell、无用户拼接
        list(command),
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"exit {completed.returncode}")
    return completed.stdout


def normalize_mode(value: str | None) -> str | None:
    """把各来源的取值归一为 `MODE_VALUES`；无法识别返回 None。"""
    if value is None:
        return None
    return _ALIASES.get(value.strip().lower())


class PowerModeCollector:
    """`power_mode`：performance / balanced / power-saver。"""

    key = "power_mode"
    module = "mode"
    interval_seconds = 60

    def __init__(
        self,
        *,
        runner: Callable[[Sequence[str]], str] | None = None,
        command: Sequence[str] = DEFAULT_COMMAND,
        platform_profile_path: str | Path = DEFAULT_PLATFORM_PROFILE,
    ) -> None:
        self._runner = runner or _run_command
        self._command = tuple(command)
        self._platform_profile_path = Path(platform_profile_path)

    def collect(self) -> CollectResult:
        reasons: list[str] = []

        mode, reason = self._from_power_profiles()
        if mode is not None:
            return CollectResult.ok(mode)
        if reason:
            reasons.append(reason)

        mode, reason = self._from_platform_profile()
        if mode is not None:
            return CollectResult.ok(mode)
        if reason:
            reasons.append(reason)

        return CollectResult.unavailable("电源模式不可用（" + "；".join(reasons) + "）")

    # ------------------------------------------------- power-profiles-daemon
    def _from_power_profiles(self) -> tuple[str | None, str | None]:
        try:
            output = self._runner(self._command)
        except FileNotFoundError:
            return None, "powerprofilesctl 未安装"
        except Exception as error:  # noqa: BLE001 - 逐个候选降级
            return None, f"powerprofilesctl: {type(error).__name__}"
        text = (output or "").strip()
        if not text:
            return None, "powerprofilesctl 无输出"
        mode = normalize_mode(text)
        if mode is None:
            return None, f"未知的电源模式：{text[:32]}"
        return mode, None

    # ------------------------------------------------------ ACPI 兜底
    def _from_platform_profile(self) -> tuple[str | None, str | None]:
        try:
            text = self._platform_profile_path.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            return None, "platform_profile 不存在"
        except PermissionError:
            return None, "platform_profile 不可读"
        except OSError as error:
            return None, f"platform_profile: {type(error).__name__}"
        stripped = text.strip()
        if not stripped:
            return None, "platform_profile 为空"
        mode = normalize_mode(stripped)
        if mode is None:
            return None, f"未知的电源模式：{stripped[:32]}"
        return mode, None
