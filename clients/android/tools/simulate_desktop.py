#!/usr/bin/env python3
"""模拟一台「电脑」客户端上报，用于联调多设备与活动判定。

为什么不直接用 `clients/windows` 客户端：本次只验证 Android 端，桌面客户端需要
Windows 桌面会话与 pywin32；这里用同一套上报契约发合成数据即可（docs/clients/README.md）。

行为：每 `--interval` 秒发一次 heartbeat + fields（两者各用独立 seq），字段全部是
`BUILTIN_FIELDS` 里已注册的公开/私有键。`--mode` 决定合成数据的性格：

- `active`：最近输入、键盘活跃，CPU/内存有波动 → 公开页应判为「正在使用」；
- `idle`：窗口在线但最近输入已过期 → 判为「在线但无明显操作」。

用法：

    python clients/android/tools/simulate_desktop.py --token pst_xxx --device-id dev_xxx
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import time
import urllib.error
import urllib.request

AGENT = "presence-android-devtools/1.0"


class Client:
    def __init__(self, base: str, device_id: str, token: str) -> None:
        self.base = base.rstrip("/")
        self.device_id = device_id
        self.token = token
        self.seq = int(time.time()) * 10 % 2_000_000_000
        self.server_offset = 0

    def _next_seq(self) -> int:
        self.seq += 1
        return self.seq

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "X-Timestamp": str(int(time.time()) + self.server_offset),
            "X-Nonce": os.urandom(16).hex(),
            "User-Agent": AGENT,
        }

    def post(self, path: str, body: dict) -> tuple[int, dict]:
        data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base}/api/v1/devices/{self.device_id}/{path}", data=data, method="POST"
        )
        for key, value in self._headers().items():
            request.add_header(key, value)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", "replace")
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                parsed = {"raw": text}
            return exc.code, parsed
        except OSError as exc:  # 网络不可用：等下一轮，不阻塞
            return 0, {"error": type(exc).__name__}

    def sync(self, now: int) -> None:
        code, body = self.post("heartbeat", {"seq": self._next_seq(), "client_version": "sim"})
        if code == 200 and isinstance(body.get("server_time"), int):
            self.server_offset = body["server_time"] - now
        fields = self.build_fields(now)
        self.post("fields", {"seq": self._next_seq(), "observed_at": now, "fields": fields})

    def build_fields(self, now: int) -> dict:
        mode = MODE
        wave = (math.sin(now / 37.0) + 1) / 2
        fields: dict = {
            "cpu_percent": round(8 + wave * 34 + random.random() * 4, 1),
            "memory_percent": round(41 + wave * 9, 1),
            "memory_used_mb": 6900 + int(wave * 800),
            "disk_percent": 62.4,
            "screen_locked": False,
            "power_mode": "balanced",
            "network_type": "wired",
            "uptime_seconds": 128_000 + int(time.time()) % 10_000,
            "keyboard_active": mode == "active",
            "keyboard_last_1m": 42 if mode == "active" else 0,
            "keyboard_last_5m": 180 if mode == "active" else 2,
            "keyboard_last_15m": 640 if mode == "active" else 9,
            "keyboard_total_in_window": 640,
            "keyboard_rate_kpm": 11.5 if mode == "active" else 0.0,
            "keyboard_avg_kpm": round(48 + wave * 90, 1) if mode == "active" else 3.2,
            "foreground": {
                "category": "work",
                "display_name": "编辑器" if mode == "active" else "文档",
                "title": "森林status · 客户端契约",
            },
        }
        if mode == "active":
            fields["last_user_input_at"] = now - 12
        else:
            fields["last_user_input_at"] = now - 2_400
        return fields


MODE = "active"


def main() -> int:
    global MODE
    parser = argparse.ArgumentParser(description="模拟电脑客户端上报")
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    parser.add_argument("--device-id", required=False)
    parser.add_argument("--token", required=False)
    parser.add_argument("--env-file", default=os.path.join(os.path.dirname(__file__), ".dev-env.json"))
    parser.add_argument("--interval", type=float, default=20.0)
    parser.add_argument("--mode", choices=["active", "idle"], default="active")
    parser.add_argument("--once", action="store_true", help="只发一轮，便于脚本化验证")
    args = parser.parse_args()

    device_id, token, base_url = args.device_id, args.token, args.base_url
    if (not device_id or not token) and os.path.exists(args.env_file):
        payload = json.loads(open(args.env_file, encoding="utf-8").read())
        desktop = payload.get("devices", {}).get("desktop-main", {})
        device_id = device_id or desktop.get("device_id")
        token = token or desktop.get("token")
        base_url = base_url or payload.get("base_url", base_url)
    if not device_id or not token:
        raise SystemExit("缺少 device_id/token：先跑 dev_env.py，或显式传入")

    MODE = args.mode
    client = Client(base_url, device_id, token)
    print(f"[sim] device={device_id} mode={MODE} interval={args.interval}s")
    while True:
        now = int(time.time())
        client.sync(now)
        print(f"[sim] {time.strftime('%H:%M:%S')} seq={client.seq} mode={MODE}", flush=True)
        if args.once:
            return 0
        time.sleep(max(1.0, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
