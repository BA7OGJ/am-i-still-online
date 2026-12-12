"""开机自启：向当前用户「启动」文件夹写入一个启动脚本（无需管理员、不用计划任务）。

- 目录：``%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Startup``（shell:startup）；
- 只写一个 ``presence-client.bat``，不碰注册表、不调用需提权的接口；
- 打包版（PyInstaller frozen）用自身 exe，源码版用 ``python -m presence_win run``。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

SCRIPT_NAME = "presence-client.bat"


def startup_dir() -> Path:
    """当前用户「启动」文件夹。"""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    return Path.home() / "Startup"


def _command() -> str:
    """启动命令：源码运行需要先切到包所在目录，打包后直接执行自身。"""
    if getattr(sys, "frozen", False):
        return f'start "" "{sys.executable}" run'
    package_root = Path(__file__).resolve().parent.parent
    return f'cd /d "{package_root}" && start "" "{sys.executable}" -m presence_win run'


def enable(*, directory: Path | None = None, command: str | None = None) -> Path:
    """写入启动脚本，返回脚本路径。"""
    target = (directory or startup_dir()) / SCRIPT_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"@echo off\r\n{command or _command()}\r\n", encoding="utf-8")
    return target


def disable(*, directory: Path | None = None) -> bool:
    """移除启动脚本；原本不存在返回 ``False``。"""
    target = (directory or startup_dir()) / SCRIPT_NAME
    if target.exists():
        target.unlink()
        return True
    return False


def status(*, directory: Path | None = None) -> bool:
    """开机自启是否已启用。"""
    base = directory if directory is not None else startup_dir()
    return (base / SCRIPT_NAME).exists()
