"""Win32 调用集中入口：懒加载、可注入、非 Windows 也可正常 import。

隐私红线（agent.md §6，任何情况不得违反）：

- 窗口标题只在配置 ``show_window_title: true`` 时才读（``GetWindowTextW``）；
  默认关，读到后也必须经 core 的 ``sanitize_window_title`` 清洗（docs/08 §4）；
- 进程信息只返回可执行文件名（basename），**绝不**返回完整路径；
- **不安装任何键盘钩子**（``SetWindowsHookEx`` / pynput 等），不读取按键内容；
- 网络类型只看网卡类型与链路状态，**不读 SSID/BSSID**。

设计说明：

- ``ctypes.windll`` 的解析全部放在真正调用的路径里（懒加载），因此本模块在
  Linux CI 上可以正常 import，只有真正调用时才抛 :class:`Win32UnavailableError`；
- 构造函数允许注入 DLL 替身（``Win32API(dlls={"user32": fake, ...})``），
  也可以直接子类覆盖公开方法，便于测试伪造返回值。
"""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Mapping
from typing import Any

from presence_client_core.sanitizer import basename

# --------------------------------------------------------------------- 常量
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

# iphlpapi ifType（IANA），只识别常见的物理网卡类型。
IF_TYPE_SOFTWARE_LOOPBACK = 24
IF_TYPE_ETHERNET = 6
IF_TYPE_IEEE80211 = 71
IF_TYPE_TUNNEL = 131
# 链路可用的 oper status：1=Up（标准）；5=Dormant。
# 实测说明：本机 GetIfTable 对系统其它组件（netsh/.NET/Get-NetAdapter）一致报告为
# 「已连接」的网卡返回 5，因此这里把 1 与 5 都视为链路可用；0/2/6/7 视为不可用。
# 该取值差异已记入交付报告的「待所有者确认」事项。
IF_OPER_STATUS_CONNECTED = frozenset({1, 5})

# MIB_IFTABLE 结构尺寸上限：防止异常返回值导致大块内存分配。
MAX_IF_TABLE_BYTES = 1 << 20
MAX_IF_ROWS = 256

NETWORK_TYPES: tuple[str, ...] = ("wifi", "wired", "none", "unknown")


class Win32Error(RuntimeError):
    """Win32 调用失败的基类。"""


class Win32UnavailableError(Win32Error):
    """非 Windows 环境，或所需 DLL/API 不可用。"""


class Win32PermissionError(Win32Error):
    """没有权限打开目标进程（例如提权窗口）。"""


# ------------------------------------------------------------------ ctypes 结构
class LASTINPUTINFO(ctypes.Structure):
    """``GetLastInputInfo`` 的入参结构。"""

    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("dwTime", ctypes.c_uint32),
    ]


class CREDENTIALW(ctypes.Structure):
    """``CREDENTIALW``（Windows 凭据库），字段顺序与 wincred.h 一致。"""

    _fields_ = [
        ("Flags", ctypes.c_uint32),
        ("Type", ctypes.c_uint32),
        ("TargetName", ctypes.c_wchar_p),
        ("Comment", ctypes.c_wchar_p),
        ("LastWrittenLow", ctypes.c_uint32),
        ("LastWrittenHigh", ctypes.c_uint32),
        ("CredentialBlobSize", ctypes.c_uint32),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", ctypes.c_uint32),
        ("AttributeCount", ctypes.c_uint32),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", ctypes.c_wchar_p),
        ("UserName", ctypes.c_wchar_p),
    ]


class MIB_IFROW(ctypes.Structure):
    """``MIB_IFROW``：单个网卡的类型与链路状态（不含 SSID）。

    布局按本机 ``GetIfTable`` 实测校正：``wszName`` 为 256 个 WCHAR（512 字节），
    整行 860 字节。该结构只在真正调用 ``GetIfTable`` 时才会被使用。
    """

    _fields_ = [
        ("wszName", ctypes.c_uint16 * 256),
        ("dwIndex", ctypes.c_uint32),
        ("dwType", ctypes.c_uint32),
        ("dwMtu", ctypes.c_uint32),
        ("dwSpeed", ctypes.c_uint32),
        ("dwPhysAddrLen", ctypes.c_uint32),
        ("bPhysAddr", ctypes.c_uint8 * 8),
        ("dwAdminStatus", ctypes.c_uint32),
        ("dwOperStatus", ctypes.c_uint32),
        ("dwLastChange", ctypes.c_uint32),
        ("dwInOctets", ctypes.c_uint32),
        ("dwInUcastPkts", ctypes.c_uint32),
        ("dwInNUcastPkts", ctypes.c_uint32),
        ("dwInDiscards", ctypes.c_uint32),
        ("dwInErrors", ctypes.c_uint32),
        ("dwInUnknownProtos", ctypes.c_uint32),
        ("dwOutOctets", ctypes.c_uint32),
        ("dwOutUcastPkts", ctypes.c_uint32),
        ("dwOutNUcastPkts", ctypes.c_uint32),
        ("dwOutDiscards", ctypes.c_uint32),
        ("dwOutErrors", ctypes.c_uint32),
        ("dwOutQLen", ctypes.c_uint32),
        ("dwDescrLen", ctypes.c_uint32),
        ("bDescr", ctypes.c_uint8 * 256),
    ]


class MIB_IFTABLE(ctypes.Structure):
    """``MIB_IFTABLE``：网卡表头 + 变长数组。"""

    _fields_ = [
        ("dwNumEntries", ctypes.c_uint32),
        ("table", MIB_IFROW * 1),
    ]


# ------------------------------------------------------------------ DLL 加载
def _is_windows() -> bool:
    return sys.platform.startswith("win")


def load_dll(name: str) -> Any:
    """按需解析 ``ctypes.windll.<name>``；非 Windows 抛 :class:`Win32UnavailableError`。"""
    if not _is_windows():
        raise Win32UnavailableError(f"非 Windows 环境，无法加载 {name}")
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        raise Win32UnavailableError("ctypes.windll 不可用")
    try:
        return getattr(windll, name)
    except (AttributeError, OSError) as error:
        raise Win32UnavailableError(f"无法加载 DLL {name}：{error}") from error


def _configure_user32(dll: Any) -> None:
    dll.GetForegroundWindow.argtypes = []
    dll.GetForegroundWindow.restype = ctypes.c_void_p
    dll.GetWindowThreadProcessId.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    dll.GetWindowThreadProcessId.restype = ctypes.c_uint32
    dll.OpenInputDesktop.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    dll.OpenInputDesktop.restype = ctypes.c_void_p
    dll.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
    dll.GetLastInputInfo.restype = ctypes.c_int
    dll.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    dll.GetWindowTextW.restype = ctypes.c_int
    dll.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
    dll.GetWindowTextLengthW.restype = ctypes.c_int


def _configure_kernel32(dll: Any) -> None:
    dll.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    dll.OpenProcess.restype = ctypes.c_void_p
    dll.QueryFullProcessImageNameW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_wchar_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    dll.QueryFullProcessImageNameW.restype = ctypes.c_int
    dll.CloseHandle.argtypes = [ctypes.c_void_p]
    dll.CloseHandle.restype = ctypes.c_int
    dll.GetTickCount.argtypes = []
    dll.GetTickCount.restype = ctypes.c_uint32
    dll.GetTickCount64.argtypes = []
    dll.GetTickCount64.restype = ctypes.c_uint64


def _configure_iphlpapi(dll: Any) -> None:
    # 表指针用 c_void_p：实际缓冲按查询到的大小动态决定行数。
    dll.GetIfTable.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_int,
    ]
    dll.GetIfTable.restype = ctypes.c_uint32


_CONFIGURERS: dict[str, Any] = {
    "user32": _configure_user32,
    "kernel32": _configure_kernel32,
    "iphlpapi": _configure_iphlpapi,
}


class Win32API:
    """全部 Win32 调用的唯一入口（可注入、可子类覆盖）。

    注入示例::

        api = Win32API(dlls={"user32": fake_user32, "kernel32": fake_kernel32})
    """

    def __init__(self, *, dlls: Mapping[str, Any] | None = None) -> None:
        # 注入的 DLL 替身不再做 argtypes 配置（它们是普通 Python 对象）。
        self._dlls: dict[str, Any] = dict(dlls or {})

    # ---------------------------------------------------------------- DLL 解析
    def _dll(self, name: str) -> Any:
        if name in self._dlls:
            return self._dlls[name]
        dll = load_dll(name)
        configurer = _CONFIGURERS.get(name)
        if configurer is not None:
            configurer(dll)
        self._dlls[name] = dll
        return dll

    # ---------------------------------------------------------------- 采集方法
    def foreground_pid(self) -> int | None:
        """前台窗口所属进程的 pid；拿不到返回 ``None``。

        只用 ``GetForegroundWindow`` + ``GetWindowThreadProcessId``，
        **不读取窗口标题**。
        """
        user32 = self._dll("user32")
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = ctypes.c_uint32(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.pointer(pid))
        return int(pid.value) or None

    def foreground_title(self, *, max_chars: int = 512) -> str | None:
        """前台窗口标题（原始文本）；拿不到返回 ``None``。

        只在 ``show_window_title: true`` 时由采集器调用。返回的是**未清洗**原文，
        必须交给 ``presence_client_core.sanitizer.sanitize_window_title`` 处理后再上报。
        """
        user32 = self._dll("user32")
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        length = int(user32.GetWindowTextLengthW(hwnd))
        if length <= 0:
            return None
        size = min(length, max_chars) + 1
        buffer = ctypes.create_unicode_buffer(size)
        copied = int(user32.GetWindowTextW(hwnd, buffer, size))
        if copied <= 0:
            return None
        return buffer.value or None

    def process_basename(self, pid: int) -> str | None:
        """打开进程并返回**可执行文件名**（basename，绝不含路径）。

        - ``OpenProcess`` 返回 0（提权窗口等）→ 抛 :class:`Win32PermissionError`；
        - 查询失败 → 返回 ``None``。
        """
        kernel32 = self._dll("kernel32")
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            raise Win32PermissionError(f"无法打开进程 pid={pid}（可能是提权窗口）")
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            size = ctypes.c_uint32(len(buffer))
            ok = kernel32.QueryFullProcessImageNameW(
                handle, 0, buffer, ctypes.pointer(size)
            )
            if not ok:
                return None
            # 只保留文件名：路径前缀在这里就被丢掉，不进入任何上层数据结构。
            return basename(buffer.value)
        finally:
            kernel32.CloseHandle(handle)

    def open_input_desktop_ok(self) -> bool:
        """能否打开「输入桌面」：锁屏时失败，返回 ``False``。

        这是 docs/09 §4 的兜底轮询方案（WTS 事件驱动本轮不实现）。
        """
        user32 = self._dll("user32")
        handle = user32.OpenInputDesktop(0, False, 0)
        if not handle:
            return False
        self._dll("kernel32").CloseHandle(handle)
        return True

    def network_connectivity(self) -> str:
        """网络类型：``wifi`` / ``wired`` / ``none`` / ``unknown``。

        通过 ``GetIfTable`` 只看网卡类型（ifType）与链路状态（oper status），
        **不读取 SSID/BSSID/配置信息**。有线优先于无线。
        """
        iphlpapi = self._dll("iphlpapi")
        size = ctypes.c_uint32(0)
        iphlpapi.GetIfTable(None, ctypes.pointer(size), False)
        if not size.value or size.value > MAX_IF_TABLE_BYTES:
            return "unknown"
        buffer = (ctypes.c_ubyte * size.value)()
        # 按分配到的字节数推算能容纳的行数，构造对应尺寸的表结构
        # （注意：必须是全新 Structure，继承 MIB_IFTABLE 会让 ctypes 拼接字段布局）。
        row_bytes = ctypes.sizeof(MIB_IFROW)
        header_bytes = ctypes.sizeof(MIB_IFTABLE) - row_bytes
        rows = (int(size.value) - header_bytes) // row_bytes
        if rows <= 0:
            return "unknown"
        table_type = type(
            "MIB_IFTABLE_BUF",
            (ctypes.Structure,),
            {"_fields_": [("dwNumEntries", ctypes.c_uint32), ("table", MIB_IFROW * rows)]},
        )
        table = ctypes.cast(buffer, ctypes.POINTER(table_type))
        if iphlpapi.GetIfTable(table, ctypes.pointer(size), False) != 0:
            return "unknown"
        return _classify_if_table(table.contents, rows)

    def last_input_idle_ms(self) -> int | None:
        """最近一次用户输入至今的毫秒数（处理了 ``GetTickCount`` 的 32 位回绕）。"""
        user32 = self._dll("user32")
        kernel32 = self._dll("kernel32")
        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not user32.GetLastInputInfo(ctypes.pointer(info)):
            return None
        tick = int(kernel32.GetTickCount()) & 0xFFFFFFFF
        return int((tick - int(info.dwTime)) & 0xFFFFFFFF)

    def uptime_seconds(self) -> int | None:
        """系统开机时长（秒），来自 ``GetTickCount64``。"""
        kernel32 = self._dll("kernel32")
        return int(kernel32.GetTickCount64() // 1000)


def _classify_if_table(table: Any, capacity: int) -> str:
    """把网卡表映射成枚举值（有线 > 无线 > 其他在用网卡 > 无）。"""
    wifi = wired = other_up = False
    count = min(int(table.dwNumEntries), capacity, MAX_IF_ROWS)
    for index in range(count):
        row = table.table[index]
        if int(row.dwOperStatus) not in IF_OPER_STATUS_CONNECTED:
            continue
        if int(row.dwType) in (IF_TYPE_SOFTWARE_LOOPBACK, IF_TYPE_TUNNEL):
            continue
        if int(row.dwType) == IF_TYPE_IEEE80211:
            wifi = True
        elif int(row.dwType) == IF_TYPE_ETHERNET:
            wired = True
        else:
            # 其他在用网卡（如移动宽带）：本轮不细分，如实上报 unknown。
            other_up = True
    if wired:
        return "wired"
    if wifi:
        return "wifi"
    if other_up:
        return "unknown"
    return "none"
