#!/usr/bin/env python3
"""本地联调环境准备：创建/复用演示设备，输出 Android 客户端需要的配对信息。

只在开发机使用，不参与生产部署。做两件事：

1. 通过管理接口创建（或复用）两台设备：
   - `android-phone`（kind=phone, platform=android）—— 就是被测的 APK 自己；
   - `desktop-main`（kind=desktop, platform=windows）—— 由 `simulate_desktop.py` 喂数据，
     让公开页/App 的「概览」不是只有一台设备，能验证多设备与活动判定。
2. 为这两台设备各签发一个**新** Token（管理接口每次调用都会生成新的，旧的不撤销），
   把 `base_url / device_id / token` 写进 `tools/.dev-env.json`（.gitignore 已忽略）。

用法（在 presence/ 根目录）：

    $env:PRESENCE_ADMIN_TOKEN = "..."
    python clients/android/tools/dev_env.py --base-url http://127.0.0.1:8765

注意：Token 是凭据，不要提交、不要贴进聊天记录以外的任何文件。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEVICES = (
    {
        "slug": "android-phone",
        "display_name": "手机",
        "kind": "phone",
        "platform": "android",
        "sort_order": 1,
    },
    {
        "slug": "desktop-main",
        "display_name": "工作站",
        "kind": "desktop",
        "platform": "windows",
        "sort_order": 0,
    },
)


def call(method: str, url: str, token: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # 打印服务端错误体，便于排查
        detail = exc.read().decode("utf-8", "replace")
        raise SystemExit(f"{method} {url} -> HTTP {exc.code}: {detail}") from exc


def find_device(base: str, admin: str, slug: str) -> dict | None:
    payload = call("GET", f"{base}/api/v1/admin/devices", admin)
    for device in payload.get("devices", []):
        if device.get("slug") == slug:
            return device
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="准备 Android 联调设备与 Token")
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    parser.add_argument(
        "--admin-token",
        default=os.environ.get("PRESENCE_ADMIN_TOKEN", ""),
        help="管理 Token；也可用环境变量 PRESENCE_ADMIN_TOKEN",
    )
    parser.add_argument(
        "--out",
        default=str(Path(__file__).with_name(".dev-env.json")),
        help="输出文件（默认 tools/.dev-env.json）",
    )
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    admin = args.admin_token.strip()
    if not admin:
        return int(bool(sys.stderr.write("缺少管理 Token：--admin-token 或 PRESENCE_ADMIN_TOKEN\n")))

    result: dict[str, dict[str, str]] = {}
    for spec in DEVICES:
        device = find_device(base, admin, spec["slug"])
        if device is None:
            created = call("POST", f"{base}/api/v1/admin/devices", admin, spec)
            device = created["device"]
            token = created["token"]
        else:
            issued = call(
                "POST", f"{base}/api/v1/admin/devices/{device['id']}/tokens", admin
            )
            token = issued["token"]
        result[spec["slug"]] = {
            "device_id": device["id"],
            "display_name": device["display_name"],
            "token": token,
        }

    payload = {"base_url": base, "devices": result}
    Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"base_url = {base}")
    for slug, item in result.items():
        print(f"{slug}: device_id={item['device_id']} token={item['token']}")
    print(f"已写入 {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
