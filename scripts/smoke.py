"""端到端冒烟测试（真进程 + 真 HTTP + 真 SQLite，不依赖 pytest）。

跑法：
    python scripts/smoke.py            # 默认在 127.0.0.1:8123 起一个临时实例
    python scripts/smoke.py --port 8124 --keep    # 保留数据目录便于排查

它做的事：
1. 用**干净的数据目录**起一个 uvicorn 子进程（不碰本地演示库）；
2. 逐项走一遍真实契约：健康检查 / 版本回报 / 公开页 / 访客自述 / 管理员鉴权 /
   设备注册 / 心跳 / 字段上报 / 条件状态文案 / 主题与外观设置 / 字段 registry /
   离线声明 / 隐私模式；
3. 每一步打印 `✅`/`❌`，最后给出汇总，任何一项失败返回非零退出码。

只用标准库（urllib），不需要额外依赖；Windows / Linux 行为一致。
注意：这里**故意**只用公开接口与文档里写的请求头，不 import 后端代码——
这样它验证的是「外部客户端能不能按文档跑通」，而不是内部函数。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

# Windows 控制台默认 GBK，打不出 ✅/❌；显式切 UTF-8，实在不行用 ASCII 兜底。
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except (AttributeError, OSError):
        pass

ROOT = Path(__file__).resolve().parent.parent
ADMIN_TOKEN = "smoke-admin-token-" + uuid.uuid4().hex[:12]
RESULTS: list[tuple[bool, str]] = []


# --------------------------------------------------------------------------- 工具


def call(
    base: str,
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
) -> tuple[int, dict[str, Any] | str]:
    """发一个请求，返回 (状态码, JSON 或纯文本)。不抛异常，失败由调用方断言。"""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(base + path, data=data, method=method)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            try:
                return response.status, json.loads(raw)
            except json.JSONDecodeError:
                return response.status, raw
    except urllib.error.HTTPError as exc:  # 4xx/5xx 也是「有响应」
        raw = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw
    except urllib.error.URLError as exc:  # 连不上
        return 0, str(exc.reason)


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((ok, name))
    mark = "✅" if ok else "❌"
    line = f"  {mark} {name}" + (f"  —— {detail}" if detail and not ok else "")
    try:
        print(line)
    except UnicodeEncodeError:  # 极端情况下退回 ASCII
        print(line.replace("✅", "[OK]").replace("❌", "[FAIL]"))
    return ok


def admin_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_TOKEN}"}


def device_headers(token: str) -> dict[str, str]:
    """设备上报要带防重放三件套：Bearer + X-Timestamp + X-Nonce（每次换）。"""
    return {
        "Authorization": f"Bearer {token}",
        "X-Timestamp": str(int(time.time())),
        "X-Nonce": uuid.uuid4().hex,
    }


def wait_ready(base: str, timeout: float = 60.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        code, _ = call(base, "GET", "/readyz", timeout=2.0)
        if code == 200:
            return True
        time.sleep(0.3)
    return False


# ----------------------------------------------------------------------- 冒烟流程


def run(base: str) -> None:
    print("\n[1] 健康检查与版本回报")
    code, payload = call(base, "GET", "/healthz")
    check("GET /healthz 200", code == 200, str(payload))
    check(
        "healthz 带 version",
        isinstance(payload, dict) and isinstance(payload.get("version"), str),
        str(payload),
    )
    code, version = call(base, "GET", "/api/v1/public/version")
    check("GET /public/version 200", code == 200, str(version))
    if isinstance(version, dict):
        check(
            "version 字段齐全",
            {"ok", "name", "version", "api", "commit", "built_at"} <= set(version),
            str(version),
        )

    print("\n[2] 公开页初始状态")
    code, public = call(base, "GET", "/api/v1/public/presence")
    check("GET /public/presence 200", code == 200, str(public)[:200])
    if isinstance(public, dict):
        theme = public.get("theme") or {}
        check("theme.mode 是 light/dark", theme.get("mode") in {"light", "dark"}, str(theme))
        check("theme 默认是浅色蓝粉白", theme.get("mode") == "light", str(theme.get("mode")))
        check("ui 配置块存在", isinstance(public.get("ui"), dict), str(public.get("ui")))
        check("初始没有设备", public.get("devices") == [], str(public.get("devices")))

    print("\n[3] 访客自述（whoami）")
    code, who = call(
        base,
        "GET",
        "/api/v1/public/whoami",
        headers={
            "CF-Connecting-IP": "203.0.113.9",
            "X-Forwarded-For": "198.51.100.7",
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                "Mobile/15E148 Safari/604.1"
            ),
        },
    )
    check("GET /public/whoami 200", code == 200, str(who))
    if isinstance(who, dict):
        check("whoami 取到 Cloudflare 传的 IP", who.get("ip") == "203.0.113.9", str(who.get("ip")))
        device = who.get("device") or {}
        check("UA 识别为手机 + iOS", device.get("type") == "mobile" and device.get("os") == "iOS", str(device))

    print("\n[4] 管理鉴权")
    code, _ = call(base, "GET", "/api/v1/admin/session")
    check("无 Token 访问管理接口 401", code == 401, str(code))
    code, session = call(base, "GET", "/api/v1/admin/session", headers=admin_headers())
    check("有 Token 访问 200", code == 200, str(session)[:120])

    print("\n[5] 设备注册与上报")
    slug = "smoke-" + uuid.uuid4().hex[:8]
    code, created = call(
        base,
        "POST",
        "/api/v1/admin/devices",
        body={"slug": slug, "display_name": "冒烟设备", "kind": "desktop", "platform": "windows"},
        headers=admin_headers(),
    )
    check("POST /admin/devices 201", code == 201, str(created)[:200])
    if not isinstance(created, dict):
        return
    device_id = created["device"]["id"]
    token = created["token"]
    check("注册返回一次性明文 Token", isinstance(token, str) and len(token) > 10, "token 缺失")

    code, beat = call(
        base, "POST", f"/api/v1/devices/{device_id}/heartbeat", body={"seq": 1}, headers=device_headers(token)
    )
    check("POST /heartbeat 200", code == 200, str(beat)[:160])

    code, fields = call(
        base,
        "POST",
        f"/api/v1/devices/{device_id}/fields",
        body={
            "seq": 2,
            "observed_at": int(time.time()),
            "fields": {
                "cpu_percent": 12.5,
                "memory_percent": 41.0,
                "keyboard_avg_kpm": 200.0,
                "keyboard_active": True,
                "screen_locked": False,
                "last_user_input_at": int(time.time()),
            },
        },
        headers=device_headers(token),
    )
    check("POST /fields 201", code == 201, str(fields)[:200])

    print("\n[6] 公开页读到设备 + 条件状态文案")
    code, public = call(base, "GET", "/api/v1/public/presence")
    devices = public.get("devices") if isinstance(public, dict) else None
    check("公开页出现 1 台设备", isinstance(devices, list) and len(devices) == 1, str(devices)[:200])
    if isinstance(devices, list) and devices:
        item = devices[0]
        check("设备在线", item.get("online") is True, str(item.get("online")))
        check(
            "平均敲击速度 200 → 状态文案「奋笔疾书」",
            item.get("state_label") == "奋笔疾书",
            str(item.get("state_label")),
        )
        check(
            "私有字段 keyboard_avg_kpm 不出现在公开 payload",
            "keyboard_avg_kpm" not in (item.get("fields") or {}),
            str(sorted((item.get("fields") or {}))),
        )
        check(
            "公开字段有 keyboard_active",
            "keyboard_active" in (item.get("fields") or {}),
            str(sorted((item.get("fields") or {}))),
        )

    print("\n[7] 自定义状态文案规则")
    code, _ = call(
        base,
        "PUT",
        "/api/v1/admin/settings/status_rules",
        body={
            "value": {
                "enabled": True,
                "rules": [
                    {"field": "cpu_percent", "op": ">", "value": 0, "text": "冒烟文案", "tone": "ok"}
                ],
            }
        },
        headers=admin_headers(),
    )
    check("PUT /settings/status_rules 200", code == 200, str(code))
    code, public = call(base, "GET", "/api/v1/public/presence")
    label = (public.get("devices") or [{}])[0].get("state_label") if isinstance(public, dict) else None
    check("自定义规则立刻生效", label == "冒烟文案", str(label))
    code, _ = call(
        base,
        "PUT",
        "/api/v1/admin/settings/status_rules",
        body={"value": {"enabled": True, "rules": [{"field": "evil", "op": ">", "value": 1, "text": "x", "tone": "ok"}]}},
        headers=admin_headers(),
    )
    check("非法规则字段被拒（422）", code == 422, str(code))

    print("\n[8] 主题与外观设置")
    code, _ = call(
        base,
        "PUT",
        "/api/v1/admin/settings/theme",
        body={"value": {"mode": "dark", "accent": "#7c9cff"}},
        headers=admin_headers(),
    )
    check("PUT /settings/theme 200", code == 200, str(code))
    code, public = call(base, "GET", "/api/v1/public/presence")
    check("公开页 theme.mode 跟随变成 dark", (public.get("theme") or {}).get("mode") == "dark", str(public.get("theme")))
    code, _ = call(
        base, "PUT", "/api/v1/admin/settings/theme", body={"value": {"mode": "sepia"}}, headers=admin_headers()
    )
    check("非法 theme.mode 被拒（422）", code == 422, str(code))
    code, _ = call(
        base,
        "PUT",
        "/api/v1/admin/settings/ui",
        body={
            "value": {
                "glass": True,
                "background_image": "",
                "custom_css": "body{--smoke:1}",
                "custom_js": "",
                "footer_text": "冒烟页脚",
                "pskreport": {"enabled": True, "title": "PSK", "note": "", "link": "https://pskreporter.info"},
                "visitor_card": {"enabled": True, "probe_url": ""},
            }
        },
        headers=admin_headers(),
    )
    check("PUT /settings/ui 200", code == 200, str(code))
    code, public = call(base, "GET", "/api/v1/public/presence")
    ui = public.get("ui") or {}
    check(
        "ui 配置下发（glass/页脚/PSK）",
        ui.get("glass") is True and ui.get("footer_text") == "冒烟页脚" and (ui.get("pskreport") or {}).get("enabled") is True,
        str(ui)[:200],
    )

    print("\n[9] 字段 registry")
    code, registry = call(base, "GET", "/api/v1/admin/fields", headers=admin_headers())
    fields = registry.get("fields") if isinstance(registry, dict) else None
    check("GET /admin/fields 200", code == 200, str(code))
    check("字段数 22", isinstance(fields, list) and len(fields) == 22, str(len(fields or [])))
    entry = next((f for f in (fields or []) if f.get("key") == "keyboard_avg_kpm"), None)
    check(
        "keyboard_avg_kpm 已注册（float/private/60s）",
        entry is not None
        and entry.get("value_type") == "float"
        and entry.get("privacy") == "private"
        and entry.get("min_interval_seconds") == 60,
        str(entry),
    )

    print("\n[10] 离线声明")
    code, offline = call(
        base, "POST", f"/api/v1/devices/{device_id}/offline", body={"seq": 3}, headers=device_headers(token)
    )
    check("POST /offline 200", code == 200, str(offline)[:160])
    code, public = call(base, "GET", "/api/v1/public/presence")
    online = (public.get("devices") or [{}])[0].get("online") if isinstance(public, dict) else None
    check("公开页显示离线", online is False, str(online))

    print("\n[11] 隐私模式")
    code, _ = call(
        base,
        "POST",
        "/api/v1/admin/controls/privacy-mode",
        body={"enabled": True},
        headers=admin_headers(),
    )
    check("POST /controls/privacy-mode 200", code == 200, str(code))
    code, public = call(base, "GET", "/api/v1/public/presence")
    check("隐私模式下 privacy_mode=true", public.get("privacy_mode") is True, str(public)[:200])
    check("隐私模式下 devices 为空数组", public.get("devices") == [], str(public.get("devices")))
    check("隐私模式下没有 profile", "profile" not in public, str(sorted(public)))
    code, _ = call(
        base,
        "POST",
        "/api/v1/admin/controls/privacy-mode",
        body={"enabled": False},
        headers=admin_headers(),
    )
    check("关闭隐私模式 200", code == 200, str(code))


# ------------------------------------------------------------------------ 主流程


def main() -> int:
    parser = argparse.ArgumentParser(description="端到端冒烟测试")
    parser.add_argument("--port", type=int, default=8123)
    parser.add_argument("--keep", action="store_true", help="保留临时数据目录")
    parser.add_argument(
        "--python",
        default=os.environ.get("PRESENCE_SMOKE_PYTHON"),
        help="后端解释器（默认找 backend/.venv；也可用 PRESENCE_SMOKE_PYTHON 指定）",
    )
    args = parser.parse_args()

    if args.python:
        backend_python = Path(args.python)
    else:
        backend_python = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
        if not backend_python.exists():
            backend_python = ROOT / "backend" / ".venv" / "bin" / "python"
    if not backend_python.exists():
        print("找不到后端解释器：先建 backend/.venv，或用 --python 指定（也可设 PRESENCE_SMOKE_PYTHON）")
        return 1

    data_dir = ROOT / "data" / f"smoke-{uuid.uuid4().hex[:8]}"
    env = {
        **os.environ,
        "PRESENCE_DATA_DIR": str(data_dir),
        "PRESENCE_ADMIN_TOKEN": ADMIN_TOKEN,
        "PRESENCE_LOG_LEVEL": "warning",
    }
    data_dir.mkdir(parents=True, exist_ok=True)
    base = f"http://127.0.0.1:{args.port}"
    print(f"启动临时实例：{base}  数据目录：{data_dir}")
    process = subprocess.Popen(
        [
            str(backend_python),
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(args.port),
            "--log-level",
            "warning",
        ],
        cwd=str(ROOT / "backend"),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not wait_ready(base):
            print("实例没起来（/readyz 60 秒内未就绪）")
            return 1
        run(base)
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
        if not args.keep:
            # Windows 上 SQLite 的 -wal/-shm 句柄可能比进程晚一拍释放，重试几次。
            for attempt in range(5):
                try:
                    shutil.rmtree(data_dir)
                    break
                except OSError:
                    if attempt == 4:
                        print(f"临时目录没删干净（可手动删）：{data_dir}")
                    time.sleep(0.4)

    failed = [name for ok, name in RESULTS if not ok]
    print("\n" + "=" * 60)
    print(f"通过 {len(RESULTS) - len(failed)}/{len(RESULTS)} 项")
    if failed:
        print("失败项：")
        for name in failed:
            print("  -", name)
        return 1
    print("冒烟测试全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
