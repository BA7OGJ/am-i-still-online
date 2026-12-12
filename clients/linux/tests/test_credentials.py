"""凭据测试：keyring 优先 → 0600 文件回退，日志与返回值都不得泄漏 Token。"""

from __future__ import annotations

import logging
import os
import stat
from pathlib import Path

import pytest

from presence_linux import credentials

TOKEN = "pst_secret_do_not_leak_0123456789"


class FakeKeyring:
    """最小的 keyring 替身：只实现用到的三个方法。"""

    def __init__(
        self,
        *,
        stored: dict[tuple[str, str], str] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.stored = dict(stored or {})
        self.error = error
        self.calls: list[tuple[str, str, str]] = []

    def _maybe_raise(self) -> None:
        if self.error is not None:
            raise self.error

    def get_password(self, service: str, username: str) -> str | None:
        self.calls.append(("get", service, username))
        self._maybe_raise()
        return self.stored.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.calls.append(("set", service, username))
        self._maybe_raise()
        self.stored[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        self.calls.append(("delete", service, username))
        self._maybe_raise()
        del self.stored[(service, username)]


# --------------------------------------------------------------------- load
def test_load_prefers_keyring(tmp_path: Path) -> None:
    keyring = FakeKeyring(stored={(credentials.SERVICE_NAME, "dev1"): TOKEN})
    assert credentials.load_token("dev1", keyring_module=keyring) == TOKEN
    assert keyring.calls == [("get", credentials.SERVICE_NAME, "dev1")]


def test_load_falls_back_to_file_when_keyring_empty(tmp_path: Path) -> None:
    token_file = tmp_path / "token"
    token_file.write_text(TOKEN + "\n", encoding="utf-8")
    assert (
        credentials.load_token("dev1", keyring_module=FakeKeyring(), file_path=token_file)
        == TOKEN
    )


def test_load_falls_back_to_file_when_keyring_raises(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    token_file = tmp_path / "token"
    token_file.write_text(TOKEN, encoding="utf-8")
    broken = FakeKeyring(error=RuntimeError("no secret service"))
    with caplog.at_level(logging.WARNING, logger="presence.credentials"):
        token = credentials.load_token("dev1", keyring_module=broken, file_path=token_file)
    assert token == TOKEN
    assert any("Secret Service 不可用" in record.getMessage() for record in caplog.records)
    assert TOKEN not in caplog.text


def test_load_missing_file_returns_none(tmp_path: Path) -> None:
    assert (
        credentials.load_token("dev1", keyring_module=FakeKeyring(), file_path=tmp_path / "nope")
        is None
    )


def test_load_empty_file_returns_none(tmp_path: Path) -> None:
    token_file = tmp_path / "token"
    token_file.write_text("   \n", encoding="utf-8")
    assert (
        credentials.load_token("dev1", keyring_module=FakeKeyring(), file_path=token_file) is None
    )


def test_load_strips_whitespace(tmp_path: Path) -> None:
    token_file = tmp_path / "token"
    token_file.write_text(f"  {TOKEN}  \n\n", encoding="utf-8")
    assert (
        credentials.load_token("dev1", keyring_module=FakeKeyring(), file_path=token_file)
        == TOKEN
    )


# --------------------------------------------------------------------- save
def test_save_uses_keyring_first(tmp_path: Path) -> None:
    keyring = FakeKeyring()
    token_file = tmp_path / "token"
    backend = credentials.save_token(
        "dev1", TOKEN, keyring_module=keyring, file_path=token_file
    )
    assert backend == "keyring"
    assert keyring.stored[(credentials.SERVICE_NAME, "dev1")] == TOKEN
    assert not token_file.exists()


def test_save_falls_back_to_0600_file(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    token_file = tmp_path / "token"
    broken = FakeKeyring(error=RuntimeError("no secret service"))
    with caplog.at_level(logging.WARNING, logger="presence.credentials"):
        backend = credentials.save_token(
            "dev1", TOKEN, keyring_module=broken, file_path=token_file
        )
    assert backend == "file"
    assert token_file.read_text(encoding="utf-8").strip() == TOKEN
    assert stat.S_IMODE(token_file.stat().st_mode) == 0o600
    assert TOKEN not in caplog.text


@pytest.mark.skipif(os.name != "posix", reason="POSIX 权限位语义")
def test_saved_file_is_not_group_or_world_readable(tmp_path: Path) -> None:
    token_file = tmp_path / "sub" / "token"
    broken = FakeKeyring(error=RuntimeError("no secret service"))
    credentials.save_token("dev1", TOKEN, keyring_module=broken, file_path=token_file)
    mode = stat.S_IMODE(token_file.stat().st_mode)
    assert mode & 0o077 == 0
    assert token_file.parent.is_dir()


def test_save_rejects_empty_token(tmp_path: Path) -> None:
    with pytest.raises(credentials.CredentialError, match="不能为空"):
        credentials.save_token(
            "dev1", "   ", keyring_module=FakeKeyring(), file_path=tmp_path / "token"
        )


@pytest.mark.parametrize("token", ["pst_a\nb", "pst_a\rb"])
def test_save_rejects_newline_in_token(tmp_path: Path, token: str) -> None:
    with pytest.raises(credentials.CredentialError, match="换行"):
        credentials.save_token(
            "dev1", token, keyring_module=FakeKeyring(), file_path=tmp_path / "token"
        )


@pytest.mark.skipif(os.name != "posix", reason="权限位语义仅 POSIX 有效")
def test_save_refuses_too_permissive_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """权限收紧失败时必须报错，绝不留下组可读的 Token 文件。"""
    token_file = tmp_path / "token"
    token_file.write_text("old\n", encoding="utf-8")
    os.chmod(token_file, 0o644)
    monkeypatch.setattr(credentials.os, "chmod", lambda *a, **k: None)
    with pytest.raises(credentials.CredentialError, match="权限过宽"):
        credentials._write_file(token_file, TOKEN)  # noqa: SLF001 - 直接测底层写入


# ------------------------------------------------------------------- delete
def test_delete_removes_both_backends(tmp_path: Path) -> None:
    keyring = FakeKeyring(stored={(credentials.SERVICE_NAME, "dev1"): TOKEN})
    token_file = tmp_path / "token"
    token_file.write_text(TOKEN, encoding="utf-8")

    assert credentials.delete_token("dev1", keyring_module=keyring, file_path=token_file) is True
    assert not token_file.exists()
    assert (credentials.SERVICE_NAME, "dev1") not in keyring.stored


def test_delete_tolerates_missing_entry_and_file(tmp_path: Path) -> None:
    keyring = FakeKeyring(error=KeyError("no entry"))
    removed = credentials.delete_token(
        "dev1", keyring_module=keyring, file_path=tmp_path / "nope"
    )
    assert removed is False


# --------------------------------------------------------------------- paths
def test_presence_home_overrides_default_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PRESENCE_HOME", str(tmp_path / "ph"))
    assert credentials.default_dir() == (tmp_path / "ph").resolve()
    assert credentials.default_token_path() == (tmp_path / "ph").resolve() / "token"
    assert credentials.default_config_path() == (tmp_path / "ph").resolve() / "config.yaml"


def test_default_dir_without_override_uses_config_home(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PRESENCE_HOME", raising=False)
    assert credentials.default_dir() == Path(os.path.expanduser("~/.config/presence")).resolve()


def test_token_file_name_is_not_a_secret_constant() -> None:
    """文件名常量本身不含凭据内容（防止有人把它当 Token 用）。"""
    assert credentials.TOKEN_FILE_NAME == "token"
    assert TOKEN not in credentials.TOKEN_FILE_NAME


def test_roundtrip_without_keyring(tmp_path: Path) -> None:
    """keyring 模块缺失（返回 None）时，文件后端必须能完整回环。"""
    token_file = tmp_path / "token"
    backend = credentials.save_token("dev1", TOKEN, file_path=token_file)
    assert backend == "file"
    assert credentials.load_token("dev1", file_path=token_file) == TOKEN
