"""托盘/命令行 → 采集主循环的**本地控制通道**（文件队列，不联网）。

为什么需要它：托盘现在是独立的 .NET 进程，拿不到 Python 里的 ``Runtime`` 对象。
两者之间用「一个 JSON 行文件」传话，比开本地端口简单得多，也不会引入新依赖：

    托盘菜单点击 → ``pythonw -m presence_win control pause``
    → 往 ``control.jsonl`` 追加一行
    → 采集主循环每个 tick 调 :func:`drain`，读到就执行并清空

约定：
- 只接受白名单命令（:data:`COMMANDS`），其它内容忽略；
- 每条带时间戳，超过 ``max_age_seconds`` 的陈旧命令丢弃（避免很久以后才生效）；
- 读取是「先读全量再截断」，同一秒内的多条命令也不会丢；
- 文件位置与配置/日志同一套可写回退策略（受限环境里 ``%APPDATA%`` 可能不可写）。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

COMMANDS: tuple[str, ...] = ("pause", "resume", "flush", "quit")
CONTROL_FILENAME = "control.jsonl"
MAX_AGE_SECONDS = 300
MAX_LINES = 200


def control_path(config_path: str | Path | None = None) -> Path:
    """控制文件位置：优先配置文件同目录，其次 ``%APPDATA%\\presence``，最后运行目录。"""
    candidates: list[Path] = []
    if config_path is not None:
        candidates.append(Path(config_path).resolve().parent)
    base = os.environ.get("APPDATA")
    if base:
        candidates.append(Path(base) / "presence")
    candidates.append(Path.cwd())
    for directory in candidates:
        probe = directory / ".control-probe"
        try:
            directory.mkdir(parents=True, exist_ok=True)
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return directory / CONTROL_FILENAME
        except OSError:
            continue
    return candidates[0] / CONTROL_FILENAME


def send(command: str, config_path: str | Path | None = None) -> bool:
    """追加一条命令；非法命令或写盘失败返回 ``False``。"""
    if command not in COMMANDS:
        return False
    path = control_path(config_path)
    line = json.dumps({"cmd": command, "ts": int(time.time())}, ensure_ascii=False) + "\n"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)
        return True
    except OSError:
        return False


def drain(
    config_path: str | Path | None = None, *, max_age_seconds: int = MAX_AGE_SECONDS
) -> list[str]:
    """取出并清空待处理命令（按写入顺序，过滤未知命令与过期命令）。"""
    path = control_path(config_path)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError:
        return []
    if raw.strip():
        # 先截断再返回：读失败时宁可不执行，也不要重复执行同一条命令。
        try:
            path.write_text("", encoding="utf-8")
        except OSError:
            return []
    now = int(time.time())
    commands: list[str] = []
    for line in raw.splitlines()[:MAX_LINES]:
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        command = payload.get("cmd")
        stamp = payload.get("ts")
        if command not in COMMANDS:
            continue
        if isinstance(stamp, (int, float)) and now - int(stamp) > max_age_seconds:
            continue
        commands.append(str(command))
    return commands


__all__ = ["COMMANDS", "CONTROL_FILENAME", "control_path", "drain", "send"]
