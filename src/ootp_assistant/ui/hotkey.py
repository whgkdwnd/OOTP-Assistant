"""단축키와 창 위치에 필요한 Windows 호출. 게임이나 이 앱이 앞에 있을 때만 단축키를 잡는다."""
import ctypes
import re
from collections.abc import Callable
from typing import Protocol

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication

WM_HOTKEY, HOTKEY_ID, MOD_NOREPEAT = 0x0312, 1, 0x4000
HWND_TOPMOST, SWP_NOSIZE, SWP_NOACTIVATE = -1, 0x0001, 0x0010


def vk_code(name: str) -> int:
    match = re.fullmatch(r"F([1-9]|1[0-2])", name.strip().upper())
    if not match:
        raise ValueError(f"지원하지 않는 단축키: {name!r} (F1~F12만 가능)")
    return 0x6F + int(match[1])


class HotkeyApi(Protocol):
    on_press: Callable[[], None]

    def foreground_pid(self) -> int: ...
    def register(self, vk: int) -> bool: ...
    def unregister(self) -> None: ...


class FocusHotkey:
    def __init__(self, api: HotkeyApi, vk: int, pids: Callable[[], set[int]], on_press: Callable[[], None]):
        self._api, self._vk, self._pids = api, vk, pids
        self._held = False
        self.failed = False
        api.on_press = on_press

    def tick(self) -> None:
        wanted = self._api.foreground_pid() in self._pids()
        if wanted and not self._held:
            self._held = self._api.register(self._vk)
            self.failed = not self._held
        elif not wanted and self._held:
            self._api.unregister()
            self._held = False


class WindowsDesktop(QAbstractNativeEventFilter):
    """HotkeyApi의 실제 구현과 게임 창 찾기."""

    def __init__(self):
        super().__init__()
        from ctypes import wintypes as w
        self._w = w
        self._user = u = ctypes.WinDLL("user32", use_last_error=True)
        self._enum_type = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        u.GetForegroundWindow.restype = w.HWND
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        u.RegisterHotKey.argtypes = [w.HWND, ctypes.c_int, w.UINT, w.UINT]
        u.UnregisterHotKey.argtypes = [w.HWND, ctypes.c_int]
        u.EnumWindows.argtypes = [self._enum_type, w.LPARAM]
        u.IsWindowVisible.argtypes = u.SetForegroundWindow.argtypes = [w.HWND]
        u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.SetWindowPos.argtypes = [w.HWND, w.HWND] + [ctypes.c_int] * 4 + [w.UINT]
        self.on_press: Callable[[], None] = lambda: None
        QCoreApplication.instance().installNativeEventFilter(self)

    def nativeEventFilter(self, kind, message):
        if bytes(kind) == b"windows_generic_MSG" or bytes(kind) == b"windows_dispatcher_MSG":
            msg = self._w.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.on_press()
                return True, 0
        return False, 0

    def _pid(self, hwnd) -> int:
        pid = self._w.DWORD()
        self._user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def foreground_pid(self) -> int:
        hwnd = self._user.GetForegroundWindow()
        return self._pid(hwnd) if hwnd else 0

    def register(self, vk: int) -> bool:
        return bool(self._user.RegisterHotKey(None, HOTKEY_ID, MOD_NOREPEAT, vk))

    def unregister(self) -> None:
        self._user.UnregisterHotKey(None, HOTKEY_ID)

    def _rect(self, hwnd):
        rect = self._w.RECT()
        self._user.GetWindowRect(hwnd, ctypes.byref(rect))
        return rect

    def _game_window(self, pid: int) -> int:
        """게임의 보이는 창 중 가장 큰 것."""
        found = []

        def visit(hwnd, _):
            if self._user.IsWindowVisible(hwnd) and self._pid(hwnd) == pid:
                r = self._rect(hwnd)
                found.append(((r.right - r.left) * (r.bottom - r.top), hwnd))
            return True

        self._user.EnumWindows(self._enum_type(visit), 0)
        return max(found)[1] if found else 0

    def center_over_game(self, own: int, pid: int) -> None:
        game = self._game_window(pid)
        if not game:
            return
        g, o = self._rect(game), self._rect(own)
        x = (g.left + g.right - (o.right - o.left)) // 2
        y = (g.top + g.bottom - (o.bottom - o.top)) // 2
        self._user.SetWindowPos(own, HWND_TOPMOST, x, y, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE)

    def focus_game(self, pid: int) -> None:
        game = self._game_window(pid)
        if game:
            self._user.SetForegroundWindow(game)
