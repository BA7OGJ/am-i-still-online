"""③ 凭据存储：CredWrite/CredRead 失败 → 文件回退且权限 0600；正常路径读写删。"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import stat
from pathlib import Path

import pytest

from presence_win.credentials import (
    CREDENTIALW,
    CredentialError,
    CredentialStore,
    FileCredentialBackend,
    WindowsCredentialBackend,
    load_token,
    save_token,
    target_name,
)

DEVICE = "dev_test"
TOKEN = "pst_faketoken_for_test_only"


class BrokenCredBackend:
    """伪造的系统凭据库：所有操作都失败（模拟非 Windows / API 不可用）。"""

    def __init__(self, message: str = "CredWriteW 失败") -> None:
        self.message = message
        self.attempts = 0

    def write(self, target: str, token: str) -> None:
        self.attempts += 1
        raise CredentialError(self.message)

    def read(self, target: str) -> str | None:
        self.attempts += 1
        raise CredentialError(self.message)

    def delete(self, target: str) -> bool:
        self.attempts += 1
        raise CredentialError(self.message)


class OkCredBackend:
    """伪造的正常系统凭据库。"""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    def write(self, target: str, token: str) -> None:
        self.store[target] = token

    def read(self, target: str) -> str | None:
        return self.store.get(target)

    def delete(self, target: str) -> bool:
        return self.store.pop(target, None) is not None


class FakeAdvapiDll:
    """伪造 advapi32：验证 WindowsCredentialBackend 的 ctypes 编解码。"""

    def __init__(self) -> None:
        self.creds: dict[str, tuple[str, str]] = {}
        self.fail_write = False
        self._blobs: list[object] = []
        self._alive: list[object] = []

    def CredWriteW(self, cred_ptr: object, flags: int) -> int:
        if self.fail_write:
            return 0
        cred = cred_ptr.contents
        blob = ctypes.string_at(cred.CredentialBlob, int(cred.CredentialBlobSize))
        self.creds[str(cred.TargetName)] = (str(cred.UserName), blob.decode("utf-16-le"))
        return 1

    def CredReadW(self, target: str, cred_type: int, flags: int, out: object) -> int:
        if target not in self.creds:
            return 0
        user, secret = self.creds[target]
        blob = secret.encode("utf-16-le")
        array = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        self._blobs.append(array)  # 缓冲必须在调用后继续存活
        cred = CREDENTIALW()
        cred.Type = cred_type
        cred.TargetName = target
        cred.UserName = user
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(array, ctypes.POINTER(ctypes.c_ubyte))
        cred.Persist = 2
        self._alive.append(cred)
        out[0] = ctypes.pointer(cred)
        return 1

    def CredDeleteW(self, target: str, cred_type: int, flags: int) -> int:
        return 1 if self.creds.pop(target, None) is not None else 0

    def CredFree(self, pointer: object) -> None:
        return None


def _fallback(path: Path, logger: logging.Logger | None = None) -> FileCredentialBackend:
    return FileCredentialBackend(path, logger=logger)


def test_target_name_format() -> None:
    assert target_name("dev_1") == "presence:dev_1"


# ------------------------------------------------------- 文件回退（0600）
def test_credential_failure_falls_back_to_file_with_0600(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    token_file = tmp_path / "token"
    store = CredentialStore(
        primary=BrokenCredBackend(),
        fallback=_fallback(token_file, logging.getLogger("presence.test")),
        logger=logging.getLogger("presence.test"),
    )
    with caplog.at_level(logging.WARNING, logger="presence.test"):
        store.save(DEVICE, TOKEN)

    assert token_file.exists()
    assert json.loads(token_file.read_text(encoding="utf-8")) == {DEVICE: TOKEN}
    assert store.load(DEVICE) == TOKEN
    # warning 必须出现（提示用户 Token 落到了文件），且日志里不含 Token 明文。
    assert any("凭据库" in record.message for record in caplog.records)
    assert TOKEN not in caplog.text

    mode = stat.S_IMODE(os.stat(token_file).st_mode)
    if os.name == "posix":
        assert mode == 0o600
    else:
        # Windows 上 os.chmod 只能控制只读位（尽力而为），至少不能变成只读。
        assert mode & stat.S_IWRITE


def test_file_fallback_roundtrip_and_delete(tmp_path: Path) -> None:
    token_file = tmp_path / "nested" / "token"
    backend = _fallback(token_file)
    backend.write(target_name(DEVICE), TOKEN)
    assert backend.read(target_name(DEVICE)) == TOKEN
    assert backend.delete(target_name(DEVICE)) is True
    assert backend.read(target_name(DEVICE)) is None
    assert backend.delete(target_name(DEVICE)) is False


def test_file_fallback_ignores_corrupt_content(tmp_path: Path) -> None:
    token_file = tmp_path / "token"
    token_file.write_text("不是 JSON", encoding="utf-8")
    backend = _fallback(token_file)
    assert backend.read(target_name(DEVICE)) is None


# ---------------------------------------------------------- 正常凭据路径
def test_store_uses_primary_when_healthy(tmp_path: Path) -> None:
    primary = OkCredBackend()
    token_file = tmp_path / "token"
    store = CredentialStore(primary=primary, fallback=_fallback(token_file))
    store.save(DEVICE, TOKEN)

    assert primary.store[target_name(DEVICE)] == TOKEN
    assert not token_file.exists()  # 主库成功就不写文件
    assert store.load(DEVICE) == TOKEN
    assert store.delete(DEVICE) is True
    assert store.load(DEVICE) is None


def test_store_load_falls_back_when_primary_empty(tmp_path: Path) -> None:
    """主库读不到（如换机）时继续查文件，保证旧文件里的 Token 仍可用。"""
    token_file = tmp_path / "token"
    _fallback(token_file).write(target_name(DEVICE), TOKEN)
    store = CredentialStore(primary=OkCredBackend(), fallback=_fallback(token_file))
    assert store.load(DEVICE) == TOKEN


# ---------------------------------------------- ctypes 编解码（假 DLL）
def test_windows_backend_write_read_delete_with_fake_dll() -> None:
    dll = FakeAdvapiDll()
    backend = WindowsCredentialBackend(dll=dll)
    backend.write(target_name(DEVICE), TOKEN)
    assert dll.creds[target_name(DEVICE)] == (target_name(DEVICE), TOKEN)
    assert backend.read(target_name(DEVICE)) == TOKEN
    assert backend.delete(target_name(DEVICE)) is True
    assert backend.read(target_name(DEVICE)) is None


def test_windows_backend_write_failure_raises(tmp_path: Path) -> None:
    dll = FakeAdvapiDll()
    dll.fail_write = True
    backend = WindowsCredentialBackend(dll=dll)
    with pytest.raises(CredentialError):
        backend.write(target_name(DEVICE), TOKEN)

    # 经过 store 后应回退到文件。
    store = CredentialStore(primary=backend, fallback=_fallback(tmp_path / "token"))
    store.save(DEVICE, TOKEN)
    assert store.load(DEVICE) == TOKEN


# --------------------------------------------------------- 模块级便捷函数
def test_module_level_helpers_use_injected_store(tmp_path: Path) -> None:
    store = CredentialStore(primary=OkCredBackend(), fallback=_fallback(tmp_path / "token"))
    save_token(DEVICE, TOKEN, store=store)
    assert load_token(DEVICE, store=store) == TOKEN
