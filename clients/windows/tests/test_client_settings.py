"""客户端连接配置与连通性检查的单元测试（不联网、不建窗口）。"""

from __future__ import annotations

import urllib.error

import pytest

from presence_win.client_settings import (
    DEFAULT_BASE_URL,
    ClientDraft,
    ClientSettingsError,
    check_connection,
    load_client_draft,
    save_client_draft,
    validate_client_draft,
)
from presence_win.keyboard_settings import KeyboardSettingsDraft

CONFIG = """# 既有配置：保存客户端设置时，这些段必须原样保留。
server:
  base_url: http://10.0.0.5:8000/api/v1
  device_id: dev_abc123
  token_file: null
  verify_tls: true
  timeout_seconds: 8

collect_interval_seconds: 10
log_level: info

modules:
  cpu: true
  keyboard: true

keyboard:
  enabled: true
  source: keystats
  source_path: 'C:\\Keys\\daily.json'
  active_threshold_per_minute: 50
  active_window_seconds: 60
  sample_seconds: 60

app_map:
  Code.exe:
    display: VS Code
"""


def _write(path, text: str = CONFIG):
    path.write_text(text, encoding="utf-8")
    return path


def _no_store(monkeypatch) -> None:
    """所有用例统一屏蔽真实凭据库（读写都不碰本机）。"""
    monkeypatch.setattr("presence_win.client_settings.save_token", lambda *a, **k: None)


def _draft(**overrides) -> ClientDraft:
    base = ClientDraft(
        base_url="http://127.0.0.1:8000/api/v1",
        device_id="dev_b08d5a5a",
        keyboard=KeyboardSettingsDraft(enabled=True, source="keystats"),
    )
    for key, value in overrides.items():
        setattr(base, key, value)
    return base


# ------------------------------------------------------------------ 读取


def test_load_missing_file_uses_defaults(tmp_path) -> None:
    draft = load_client_draft(tmp_path / "nope.yaml")
    assert draft.base_url == DEFAULT_BASE_URL
    assert draft.device_id == ""
    assert draft.keyboard_draft().source == "http"  # core 的默认来源


def test_load_reads_server_and_keyboard(tmp_path) -> None:
    path = _write(tmp_path / "config.yaml")
    draft = load_client_draft(path)
    assert draft.base_url == "http://10.0.0.5:8000/api/v1"
    assert draft.device_id == "dev_abc123"
    assert draft.keyboard_draft().sample_seconds == 60
    assert draft.keyboard_draft().enabled is True


def test_load_rejects_non_mapping_top_level(tmp_path) -> None:
    path = _write(tmp_path / "config.yaml", "- a\n- b\n")
    with pytest.raises(ClientSettingsError):
        load_client_draft(path)


def test_load_rejects_non_string_base_url(tmp_path) -> None:
    path = _write(tmp_path / "config.yaml", "server:\n  base_url: 123\n")
    with pytest.raises(ClientSettingsError):
        load_client_draft(path)


# ------------------------------------------------------------------ 校验


@pytest.mark.parametrize(
    "base_url",
    [
        "",
        "   ",
        "127.0.0.1:8000/api/v1",
        "ftp://example.com/api/v1",
        "http://",
        "http://127.0.0.1:8000/api/v1?x=1",
        "http://127.0.0.1:8000/api/v1#frag",
    ],
)
def test_invalid_base_url_rejected(base_url: str) -> None:
    with pytest.raises(ClientSettingsError):
        validate_client_draft(_draft(base_url=base_url))


@pytest.mark.parametrize("device_id", ["", " ", "has space", "中文设备", "x" * 41, "a/b"])
def test_invalid_device_id_rejected(device_id: str) -> None:
    with pytest.raises(ClientSettingsError):
        validate_client_draft(_draft(device_id=device_id))


@pytest.mark.parametrize("token", ["short", "has space inside", "x" * 600])
def test_invalid_token_rejected(token: str) -> None:
    with pytest.raises(ClientSettingsError):
        validate_client_draft(_draft(token=token))


def test_valid_draft_passes() -> None:
    validate_client_draft(_draft(token="pst_" + "a" * 37))


def test_keyboard_sample_seconds_bounds() -> None:
    from presence_win.keyboard_settings import KeyboardSettingsError

    for bad in (29, 601):
        with pytest.raises(KeyboardSettingsError):
            validate_client_draft(
                _draft(keyboard=KeyboardSettingsDraft(source="keystats", sample_seconds=bad))
            )
    for good in (30, 600):
        validate_client_draft(
            _draft(keyboard=KeyboardSettingsDraft(source="keystats", sample_seconds=good))
        )


# ------------------------------------------------------------------ 保存


def test_save_writes_server_and_keyboard_but_keeps_other_sections(tmp_path) -> None:
    path = _write(tmp_path / "config.yaml")
    draft = _draft(base_url="http://192.0.2.10:9000/api/v1", device_id="dev_new")
    draft.keyboard = KeyboardSettingsDraft(
        enabled=True,
        source="keystats",
        source_path="C:\\Keys\\daily.json",
        active_threshold_per_minute=80,
        active_window_seconds=120,
        sample_seconds=120,
    )
    changes = save_client_draft(path, draft)

    assert "server.base_url" in changes
    assert "server.device_id" in changes
    assert "keyboard.sample_seconds" in changes

    import yaml

    after = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert after["server"]["base_url"] == "http://192.0.2.10:9000/api/v1"
    assert after["server"]["device_id"] == "dev_new"
    assert after["server"]["verify_tls"] is True  # 其它 server 键原样保留
    assert after["keyboard"]["sample_seconds"] == 120
    assert after["log_level"] == "info"  # 无关段落不丢
    assert after["app_map"]["Code.exe"]["display"] == "VS Code"
    # 文件头注释保留
    assert path.read_text(encoding="utf-8").startswith("# 既有配置")


def test_save_never_writes_token_into_yaml(tmp_path, monkeypatch) -> None:
    """Token 只能进凭据库：配置文件里出现它就是 bug。

    这里必须替换掉凭据库：否则测试会把假 Token 写进**本机真实凭据库**，
    覆盖正在使用的设备 Token（本机踩过这个坑）。
    """
    saved: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "presence_win.client_settings.save_token",
        lambda device_id, token: saved.append((device_id, token)),
    )
    path = _write(tmp_path / "config.yaml")
    secret = "pst_" + "b" * 37
    draft = _draft(token=secret)
    changes = save_client_draft(path, draft)
    assert secret not in path.read_text(encoding="utf-8")
    assert saved == [("dev_b08d5a5a", secret)]  # _draft() 的默认设备
    assert any("token" in item for item in changes)


def test_save_rejects_invalid_before_writing(tmp_path) -> None:
    path = _write(tmp_path / "config.yaml")
    raw_before = path.read_bytes()
    with pytest.raises(ClientSettingsError):
        save_client_draft(path, _draft(base_url="ftp://x"))
    assert path.read_bytes() == raw_before


# ------------------------------------------------------------------ 连通性


class _FakeGet:
    """按 URL 返回预置结果；记录调用次数，便于断言「探测了哪几步」。"""

    def __init__(self, responses):
        self._responses = responses
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers)))
        if url not in self._responses:
            raise AssertionError(f"未预置的 URL：{url}")
        value = self._responses[url]
        if isinstance(value, Exception):
            raise value
        return value


def test_check_ok_reports_version_and_latency() -> None:
    fake = _FakeGet(
        {
            "http://127.0.0.1:8000/healthz": (200, {"status": "ok", "version": "0.2.0"}),
            "http://127.0.0.1:8000/api/v1/devices/dev_a/server-time": (
                200,
                {"ok": True, "server_time": 1765420011},
            ),
        }
    )
    report = check_connection(
        "http://127.0.0.1:8000/api/v1", "dev_a", "pst_" + "c" * 37, http_get=fake
    )
    assert report.ok is True
    assert report.version == "0.2.0"
    assert "已连接" in report.detail
    assert report.http_status == 200
    # 第一次无鉴权探活，第二次带 Bearer
    assert fake.calls[0][1] == {}
    assert fake.calls[1][1]["Authorization"].startswith("Bearer pst_")


def test_check_without_token_says_so() -> None:
    fake = _FakeGet({"http://127.0.0.1:8000/healthz": (200, {"version": "0.2.0"})})
    report = check_connection("http://127.0.0.1:8000/api/v1", "dev_a", None, http_get=fake)
    assert report.ok is False
    assert "没有 Token" in report.detail


def test_check_401_maps_to_readable_hint() -> None:
    fake = _FakeGet(
        {
            "http://127.0.0.1:8000/healthz": (200, {}),
            "http://127.0.0.1:8000/api/v1/devices/dev_a/server-time": (401, {}),
        }
    )
    report = check_connection(
        "http://127.0.0.1:8000/api/v1", "dev_a", "pst_" + "d" * 37, http_get=fake
    )
    assert report.ok is False
    assert report.http_status == 401
    assert "Token" in report.detail


def test_check_404_means_unknown_device() -> None:
    fake = _FakeGet(
        {
            "http://127.0.0.1:8000/healthz": (200, {}),
            "http://127.0.0.1:8000/api/v1/devices/dev_a/server-time": (404, {}),
        }
    )
    report = check_connection(
        "http://127.0.0.1:8000/api/v1", "dev_a", "pst_" + "e" * 37, http_get=fake
    )
    assert report.ok is False
    assert "设备不存在" in report.detail


def test_check_unreachable_server() -> None:
    fake = _FakeGet(
        {"http://10.0.0.9:8000/healthz": urllib.error.URLError("Connection refused")}
    )
    report = check_connection("http://10.0.0.9:8000/api/v1", "dev_a", None, http_get=fake)
    assert report.ok is False
    assert "连不上服务器" in report.detail


def test_check_rejects_bad_device_id_before_requesting() -> None:
    fake = _FakeGet({"http://127.0.0.1:8000/healthz": (200, {"version": "0.2.0"})})
    report = check_connection(
        "http://127.0.0.1:8000/api/v1", "bad id", "pst_" + "f" * 37, http_get=fake
    )
    assert report.ok is False
    assert "设备 ID" in report.detail
    assert len(fake.calls) == 1  # 只探了活，没发鉴权请求


def test_check_accepts_base_url_without_api_suffix() -> None:
    fake = _FakeGet({"http://127.0.0.1:8000/healthz": (200, {"version": "0.2.0"})})
    report = check_connection("http://127.0.0.1:8000", "dev_a", None, http_get=fake)
    assert report.http_status == 200
    assert fake.calls[0][0] == "http://127.0.0.1:8000/healthz"
