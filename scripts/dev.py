"""本地任务入口（跨平台，替代 Makefile）。

用法：
    python scripts/dev.py test        # 跑四套测试 + 静态检查（能跑多少跑多少）
    python scripts/dev.py build       # 构建前端产物到 frontend/dist
    python scripts/dev.py bundle      # 打离线部署包到 ../deploy-out
    python scripts/dev.py check       # 只做静态检查（ruff / tsc / mypy）
    python scripts/dev.py smoke       # 端到端冒烟（临时实例 + 真 HTTP）

为什么不用 Makefile：本项目主要在 Windows 上开发与推送，`make` 不保证存在；
这里只用标准库，Windows / Linux 行为一致。

关于临时目录：某些受限环境（例如带沙箱的自动化）里系统 `%TEMP%` 不可写，
Node 的 `os.tmpdir()` 会直接 EPERM（vitest 会在那里建 worker 目录）。
所以跑 node 系命令时统一把 TEMP/TMP/TMPDIR 指到 `frontend/node_modules/.vite-tmp`，
不依赖宿主的临时目录是否可写。
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run(argv: list[str], cwd: Path, env: dict[str, str] | None = None) -> int:
    print(f"\n$ ({cwd.relative_to(ROOT)}) {' '.join(argv)}")
    merged = {**os.environ, **(env or {})}
    return subprocess.call(argv, cwd=cwd, env=merged)


def _node_env() -> dict[str, str]:
    """给 node 系命令准备一个可写的临时目录（见模块 docstring 最后一段）。"""
    tmp = ROOT / "frontend" / "node_modules" / ".vite-tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    return {"TEMP": str(tmp), "TMP": str(tmp), "TMPDIR": str(tmp)}


def _venv_python(*parts: str) -> str | None:
    """优先用仓库内的虚拟环境解释器；找不到就返回 None（跳过该项）。"""
    candidate = ROOT.joinpath(*parts, ".venv", "Scripts", "python.exe")
    if candidate.exists():
        return str(candidate)
    unix = ROOT.joinpath(*parts, ".venv", "bin", "python")
    return str(unix) if unix.exists() else None


def cmd_test() -> int:
    failures: list[str] = []
    backend_py = _venv_python("backend")
    if backend_py:
        if _run([backend_py, "-m", "pytest", "-q"], ROOT / "backend") != 0:
            failures.append("backend/pytest")
        if _run([backend_py, "-m", "ruff", "check", "."], ROOT / "backend") != 0:
            failures.append("backend/ruff")
    else:
        print("跳过 backend：未找到 backend/.venv")

    core_py = _venv_python("clients")
    if core_py:
        for name in ("core", "windows", "linux"):
            cwd = ROOT / "clients" / name
            env = {"PYTHONPATH": str(ROOT / "clients" / "core")}
            if _run([core_py, "-m", "pytest", "-q"], cwd, env) != 0:
                failures.append(f"clients/{name}/pytest")
            if _run([backend_py or core_py, "-m", "ruff", "check", "."], cwd) != 0:
                failures.append(f"clients/{name}/ruff")
    else:
        print("跳过 clients：未找到 clients/.venv")

    node = shutil.which("node")
    if node:
        fe = ROOT / "frontend"
        if _run([node, "node_modules/typescript/bin/tsc", "--noEmit"], fe, _node_env()) != 0:
            failures.append("frontend/tsc")
        # 限并发：19 个 jsdom 用例文件默认并行会把 16 GB 机器压到 OOM（本机踩到过
        # 「AlignedAlloc Allocation failed」）。两个 worker 慢 1–2 秒，但不再随机器状态崩。
        if (
            _run(
                [node, "node_modules/vitest/vitest.mjs", "run", "--maxWorkers=2"],
                fe,
                _node_env(),
            )
            != 0
        ):
            failures.append("frontend/vitest")
    else:
        print("跳过 frontend：PATH 里没有 node")

    print("\n" + ("全部通过" if not failures else "失败项：" + ", ".join(failures)))
    return 0 if not failures else 1


def cmd_build() -> int:
    node = shutil.which("node")
    if not node:
        print("PATH 里没有 node，无法构建前端")
        return 1
    return _run([node, "node_modules/vite/bin/vite.js", "build"], ROOT / "frontend", _node_env())


def cmd_bundle() -> int:
    py = _venv_python("clients") or sys.executable
    return _run([py, "scripts/make_deploy_bundle.py", "--out", str(ROOT.parent / "deploy-out")], ROOT)


def cmd_smoke() -> int:
    """端到端冒烟：起一个临时实例走完整契约（真 HTTP + 真 SQLite）。"""
    py = _venv_python("clients") or sys.executable
    return _run([py, "scripts/smoke.py"], ROOT)


def cmd_check() -> int:
    failures: list[str] = []
    backend_py = _venv_python("backend")
    if backend_py:
        if _run([backend_py, "-m", "ruff", "check", "."], ROOT / "backend") != 0:
            failures.append("backend/ruff")
        if _run([backend_py, "-m", "mypy", "app"], ROOT / "backend") != 0:
            failures.append("backend/mypy")
    node = shutil.which("node")
    if node:
        if _run([node, "node_modules/typescript/bin/tsc", "--noEmit"], ROOT / "frontend", _node_env()) != 0:
            failures.append("frontend/tsc")
    print("\n" + ("静态检查通过" if not failures else "失败项：" + ", ".join(failures)))
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="背包本地任务入口")
    parser.add_argument("task", choices=["test", "build", "bundle", "check", "smoke"])
    args = parser.parse_args()
    return {
        "test": cmd_test,
        "build": cmd_build,
        "bundle": cmd_bundle,
        "check": cmd_check,
        "smoke": cmd_smoke,
    }[args.task]()


if __name__ == "__main__":
    raise SystemExit(main())
