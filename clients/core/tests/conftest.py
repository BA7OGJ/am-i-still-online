"""共享测试夹具：避开沙盒锁定的 pytest 临时目录命名。"""

from __future__ import annotations

import tempfile
from itertools import count
from pathlib import Path

import pytest

_TEMP_ROOT = Path(__file__).resolve().parent.parent / ".pytest-tmp"
_TEMP_ROOT.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(_TEMP_ROOT)
_TEMP_CASES = count(1)


@pytest.fixture
def tmp_path() -> Path:
    """使用可写且不含 pytest-of-/test_ 前缀的独立临时目录。"""
    while True:
        path = _TEMP_ROOT / f"case-{next(_TEMP_CASES)}"
        try:
            path.mkdir()
        except FileExistsError:
            continue
        return path
