"""실행 중인 OOTP 27을 읽기 권한으로만 연다. Windows 전용."""
import ctypes

from .memory import Memory
from .reader import GameError

VM_READ, QUERY_INFORMATION = 0x0010, 0x0400
STILL_ACTIVE, ACCESS_DENIED = 259, 5


def open_game() -> tuple[Memory, int, int]:
    """(메모리, 실행 파일 시작 주소, 프로세스 ID)"""
    from ctypes import wintypes as w

    class Entry(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD), ("heap", ctypes.c_size_t),
                    ("module", w.DWORD), ("threads", w.DWORD), ("parent", w.DWORD), ("priority", w.LONG),
                    ("flags", w.DWORD), ("exe", w.WCHAR * 260)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
    kernel.CreateToolhelp32Snapshot.restype = w.HANDLE
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
    kernel.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
    kernel.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                         ctypes.POINTER(ctypes.c_size_t)]
    psapi.EnumProcessModules.argtypes = [w.HANDLE, ctypes.POINTER(ctypes.c_void_p), w.DWORD,
                                         ctypes.POINTER(w.DWORD)]

    listing = kernel.CreateToolhelp32Snapshot(2, 0)
    if listing == ctypes.c_void_p(-1).value:
        raise GameError("not_running", "실행 중인 프로그램 목록을 읽지 못했습니다.")
    entry, pid = Entry(), 0
    entry.size = ctypes.sizeof(Entry)
    more = kernel.Process32FirstW(listing, ctypes.byref(entry))
    while more and not pid:
        exe = entry.exe.lower()
        if exe.startswith("ootp27") and exe.endswith(".exe"):
            pid = entry.pid
        more = kernel.Process32NextW(listing, ctypes.byref(entry))
    kernel.CloseHandle(listing)
    if not pid:
        raise GameError("not_running", "OOTP 27이 실행 중이 아닙니다.")

    handle = kernel.OpenProcess(VM_READ | QUERY_INFORMATION, False, pid)
    if not handle:
        if ctypes.get_last_error() == ACCESS_DENIED:
            raise GameError("no_access", "게임을 읽을 권한이 없습니다. 이 앱을 관리자 권한으로 실행해 주세요.", pid)
        raise GameError("not_running", "OOTP 27에 연결하지 못했습니다.")
    base, needed = ctypes.c_void_p(), w.DWORD()
    if not psapi.EnumProcessModules(handle, ctypes.byref(base), ctypes.sizeof(base), ctypes.byref(needed)):
        kernel.CloseHandle(handle)
        raise GameError("not_running", "OOTP 27이 아직 시작되는 중입니다.")

    def read(addr: int, size: int) -> bytes | None:
        buffer, got = ctypes.create_string_buffer(size), ctypes.c_size_t()
        ok = kernel.ReadProcessMemory(handle, addr, buffer, size, ctypes.byref(got))
        return buffer.raw if ok and got.value == size else None

    def alive() -> bool:
        code = w.DWORD()
        return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == STILL_ACTIVE

    return Memory(read, alive, lambda: kernel.CloseHandle(handle)), base.value, pid
