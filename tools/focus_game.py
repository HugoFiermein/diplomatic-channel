"""Focus the game window of one PID. No input, no system changes.

Windows only lets the foreground process hand over activation, so a direct
SetForegroundWindow from a background helper usually fails. The documented
AttachThreadInput route is tried second; both are verified by GetForegroundWindow.
"""
import ctypes
import json
import sys
from ctypes import wintypes as w

TITLE = 'Hearts of Iron IV'
SW_RESTORE = 9

user = ctypes.WinDLL('user32', use_last_error=True)
kernel = ctypes.WinDLL('kernel32', use_last_error=True)
user.FindWindowW.argtypes = [w.LPCWSTR, w.LPCWSTR]
user.FindWindowW.restype = w.HWND
user.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM), w.LPARAM]
user.EnumWindows.restype = w.BOOL
user.IsWindowVisible.argtypes = [w.HWND]
user.IsIconic.argtypes = [w.HWND]
user.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
user.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
user.GetWindowThreadProcessId.restype = w.DWORD
user.GetForegroundWindow.restype = w.HWND
user.BringWindowToTop.argtypes = [w.HWND]
user.SetForegroundWindow.argtypes = [w.HWND]
user.SetForegroundWindow.restype = w.BOOL
user.AttachThreadInput.argtypes = [w.DWORD, w.DWORD, w.BOOL]
user.AttachThreadInput.restype = w.BOOL
kernel.GetCurrentThreadId.restype = w.DWORD


def owner(hwnd):
    pid = w.DWORD()
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def find(pid):
    found = []
    prototype = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    @prototype
    def visit(hwnd, _):
        if user.IsWindowVisible(hwnd):
            text = ctypes.create_unicode_buffer(256)
            user.GetWindowTextW(hwnd, text, len(text))
            if text.value.startswith(TITLE) and owner(hwnd) == pid:
                found.append(hwnd)
        return True

    user.EnumWindows(visit, 0)
    return found[0] if len(found) == 1 else None


def focused(hwnd, pid):
    current = user.GetForegroundWindow()
    return current == hwnd or (current and owner(current) == pid)


def focus(hwnd):
    if user.IsIconic(hwnd):
        user.ShowWindow(hwnd, SW_RESTORE)
    user.BringWindowToTop(hwnd)
    if user.SetForegroundWindow(hwnd):
        return 'direct'
    target = user.GetWindowThreadProcessId(hwnd, None)
    front = user.GetWindowThreadProcessId(user.GetForegroundWindow(), None)
    current = kernel.GetCurrentThreadId()
    attached = False
    try:
        if front and user.AttachThreadInput(current, front, True):
            attached = True
        user.BringWindowToTop(hwnd)
        user.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user.AttachThreadInput(current, front, False)
    return 'attach'


def main():
    pid = int(sys.argv[1])
    hwnd = find(pid)
    if not hwnd:
        print(json.dumps(dict(status='window_not_found', pid=pid)))
        return 1
    method = None if focused(hwnd, pid) else focus(hwnd)
    ok = focused(hwnd, pid)
    print(json.dumps(dict(status='ok' if ok else 'refused', pid=pid, hwnd=hwnd,
                          method=method or 'already', foreground=ok)))
    return 0 if ok else 2


if __name__ == '__main__':
    raise SystemExit(main())
