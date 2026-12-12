"""系统托盘（可选）：``pystray`` / Pillow 不可用时自动降级为无托盘。

菜单（docs/09 §6 精简版）：状态（只读）/ 暂停上报 15 分钟 / 立即上报 / 退出。
- 「暂停上报」是**本地暂停**，不调用服务端；
- 「退出」在队列非空时打 warning 提示（无对话框依赖），退出后下次启动自动补传。
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

from .runtime import Runtime

TRAY_INTERVAL_SECONDS = 15 * 60


def build_tray(
    runtime: Runtime,
    *,
    stop_event: threading.Event,
    config_path: Path | None = None,
    logger: logging.Logger | None = None,
) -> Any | None:
    """启动托盘线程；依赖缺失时返回 ``None`` 并打 info 日志（不影响 run）。"""
    log = logger or logging.getLogger("presence.tray")
    try:
        import pystray  # noqa: PLC0415 - 托盘依赖必须延迟导入，缺失时降级
        from PIL import Image  # noqa: PLC0415 - Pillow 随 pystray 一起可选
    except Exception as error:  # noqa: BLE001 - 任何依赖问题都降级为无托盘
        log.info("托盘不可用（%s），以无托盘模式运行", type(error).__name__)
        return None

    def status_text(item: Any = None) -> str:  # noqa: ARG001 - pystray 回调签名
        state = runtime.status()
        queue_size = state.get("queue_size", 0)
        paused = state["local_pause"]["active"]
        if paused:
            return f"已暂停（本地，队列 {queue_size} 条）"
        return f"已连接（队列 {queue_size} 条）"

    def on_quit(icon: Any = None) -> None:  # noqa: ARG001 - pystray 回调签名
        queue_size = int(runtime.status().get("queue_size", 0) or 0)
        if queue_size > 0:
            log.warning("队列还有 %s 条待上报，退出后将在下次启动补传", queue_size)
        stop_event.set()
        if icon is not None:
            icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem(status_text, None, enabled=False),
        # pystray 会以 (icon, item) 调用动作，这里用 *_args 兼容。
        pystray.MenuItem("暂停上报 15 分钟", lambda *_args: runtime.pause(TRAY_INTERVAL_SECONDS)),
        pystray.MenuItem("立即上报", lambda *_args: runtime.flush_now()),
        pystray.MenuItem("退出", on_quit),
    )
    image = Image.new("RGB", (16, 16), (124, 156, 255))
    icon = pystray.Icon("presence", image, "Presence", menu)

    def run_icon() -> None:
        """托盘线程入口。

        pystray 建窗口时会调用 ``ChangeWindowMessageFilterEx`` 等 API，
        在受限环境（无桌面会话、权限被拒）会抛 ``PermissionError``。
        那只是「没有托盘」，不该让整个进程打出一段 traceback —— 降级并继续。
        """
        try:
            icon.run()
        except Exception as error:  # noqa: BLE001 - 任何托盘问题都降级
            log.warning("托盘启动失败（%s: %s），以无托盘模式运行", type(error).__name__, error)

    thread = threading.Thread(target=run_icon, name="presence-tray", daemon=True)
    thread.start()
    log.info("托盘已启动%s", f"（配置：{config_path}）" if config_path else "")
    return icon
