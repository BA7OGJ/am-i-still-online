"""打一个「服务器不需要访问 GitHub」的部署包。

用途：目标服务器访问 GitHub / Docker Hub / PyPI 不顺畅时，在开发机生成
`presence-deploy-<commit>.tar.gz`，`scp` 过去解包即可构建与部署。

包含：
- `docker-compose.yml`、`backend/`（含 Dockerfile 与 migrations）、`deploy/`（OpenResty 站点）、
  `.env.example`、`README.md`、`agent.md`、`docs/`；
- `frontend-dist/`：**已构建好的前端产物**，服务器不需要 Node/npm；
- `COMMIT`、`SHA256SUMS`。

前置：先在 `frontend/` 里构建产物（`npm ci && npm run build`）。
用法：
    python scripts/make_deploy_bundle.py --out ../deploy-out
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

# 不进包的东西：本地环境、测试产物、缓存、依赖目录。
_SKIP_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    "node_modules",
    ".pytest_cache",
    ".pytest_data",
    ".pytest-tmp",
    ".ruff_cache",
    ".mypy_cache",
    "tests",
}
_SKIP_SUFFIXES = {".pyc", ".pyo"}
# 只带这些顶层条目（白名单），避免把 data/、.env、备份之类误打包。
_TOP_LEVEL = (
    "docker-compose.yml",
    "backend",
    "deploy",
    ".env.example",
    "README.md",
    "agent.md",
    "docs",
)


def _git_commit(root: Path) -> str:
    try:
        return subprocess.run(  # noqa: S603 - 固定参数调用本机 git
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _ignore(directory: str, names: list[str]) -> set[str]:
    dropped = set()
    for name in names:
        path = Path(directory) / name
        if path.is_dir() and name in _SKIP_DIRS:
            dropped.add(name)
        elif path.suffix in _SKIP_SUFFIXES:
            dropped.add(name)
    return dropped


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_bundle(root: Path, out_dir: Path, *, commit: str | None = None) -> Path:
    """在 out_dir 生成 tar.gz 并返回路径。"""
    root = root.resolve()
    dist = root / "frontend" / "dist"
    if not (dist / "index.html").is_file():
        raise SystemExit(
            "缺少前端产物：先在 frontend/ 里执行 `npm ci && npm run build`，"
            "再重新打包。"
        )
    resolved = commit or _git_commit(root)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"presence-deploy-{resolved[:7] if resolved != 'unknown' else 'nocommit'}"

    with tempfile.TemporaryDirectory(prefix="presence-bundle-") as work:
        stage = Path(work) / "presence"
        stage.mkdir()
        for name in _TOP_LEVEL:
            source = root / name
            if not source.exists():
                print(f"跳过不存在的条目：{name}", file=sys.stderr)
                continue
            if source.is_dir():
                shutil.copytree(source, stage / name, ignore=_ignore)
            else:
                shutil.copy2(source, stage / name)
        # 已构建的前端产物单独放一层，服务器上 cp 到 /srv/presence/dist 即可。
        shutil.copytree(dist, stage / "frontend-dist")

        (stage / "COMMIT").write_text(
            f"commit={resolved}\n"
            f"packed_at={datetime.now(timezone.utc).isoformat(timespec='seconds')}\n",
            encoding="utf-8",
        )
        # 追加到服务器的 .env 后，镜像构建期会把它注入，`/api/v1/public/version` 即可回报。
        packed_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        (stage / "BUILD_INFO").write_text(
            f"PRESENCE_BUILD_COMMIT={resolved}\n"
            f"PRESENCE_BUILD_TIME={packed_at}\n",
            encoding="utf-8",
        )
        checksums = []
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                checksums.append(f"{_sha256(path)}  {path.relative_to(stage).as_posix()}")
        (stage / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="utf-8")

        archive = out_dir.resolve() / f"{stem}.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(stage, arcname="presence")
        print(f"已生成：{archive}")
        print(f"大小：{archive.stat().st_size / 1024 / 1024:.1f} MB")
        print(f"sha256：{_sha256(archive)}")
        print(f"commit：{resolved}")
        return archive


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="打包离线部署包（含已构建的前端产物）")
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parents[1]),
        help="仓库根目录（默认本脚本上一级）",
    )
    parser.add_argument("--out", default="./deploy-out", help="输出目录")
    parser.add_argument("--commit", default=None, help="覆盖 COMMIT 记录（默认取 git HEAD）")
    args = parser.parse_args(argv)
    build_bundle(Path(args.root), Path(args.out), commit=args.commit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
