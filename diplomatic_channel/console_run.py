"""One-shot console delivery: types the published command into the game window.

The worker never retries: a failed or unverified delivery leaves the reply file
in place for a manual `run dc_reply.txt` and is reported once.
"""
import ctypes
import os
import time
from ctypes import wintypes

from .bridge import Input, KeyboardInput
from .core import Rejected


TITLE = 'Hearts of Iron IV'
COMMAND = 'run dc_reply.txt'
KEYUP, UNICODE = 2, 4
VK_CONSOLE, SCAN_CONSOLE = 0xC0, 0x29
VK_CONTROL, SCAN_CONTROL = 0x11, 0x1D
VK_A, SCAN_A = 0x41, 0x1E
VK_BACK, SCAN_BACK = 0x08, 0x0E
VK_RETURN, SCAN_RETURN = 0x0D, 0x1C
ALPHABET = frozenset('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ._-/')
LIMIT = 64


def user32():
    if os.name != 'nt':
        raise Rejected('console_unavailable')
    api = ctypes.WinDLL('user32', use_last_error=True)
    api.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    api.FindWindowW.restype = wintypes.HWND
    api.GetForegroundWindow.restype = wintypes.HWND
    api.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    api.GetWindowThreadProcessId.restype = wintypes.DWORD
    api.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]
    api.SendInput.restype = wintypes.UINT
    api.IsWindowVisible.argtypes = [wintypes.HWND]
    api.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    api.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM),
                                wintypes.LPARAM]
    api.EnumWindows.restype = wintypes.BOOL
    return api


class ConsoleRun:
    """Types one fixed console command; requires the game window in the foreground."""

    def __init__(self, user, *, pid=None, command=COMMAND, pause=None):
        if not command or len(command) > LIMIT or set(command) - ALPHABET:
            raise Rejected('unsafe_input')
        self.user = user
        self.pid = pid
        self.command = command
        self.pause = pause or time.sleep

    def _owner(self, hwnd):
        pid = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def _titled(self):
        # 1.20.2 appends the renderer, e.g. 'Hearts of Iron IV (DirectX 11)'.
        matches = []
        prototype = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        @prototype
        def visit(hwnd, _):
            if self.user.IsWindowVisible(hwnd):
                text = ctypes.create_unicode_buffer(256)
                self.user.GetWindowTextW(hwnd, text, len(text))
                if text.value.startswith(TITLE):
                    owner = self._owner(hwnd)
                    if owner:
                        matches.append((hwnd, owner))
            return True

        self.user.EnumWindows(visit, 0)
        return matches

    def _find(self):
        hwnd = self.user.FindWindowW(None, TITLE)
        if hwnd:
            owner = self._owner(hwnd)
            if owner and (self.pid is None or self.pid == owner):
                return hwnd, owner
        matches = self._titled()
        if self.pid is not None:
            matches = [m for m in matches if m[1] == self.pid]
        if len(matches) > 1:
            foreground = self.user.GetForegroundWindow()
            matches = [m for m in matches if m[0] == foreground]
        if not matches:
            raise Rejected('console_unavailable')
        return matches[0]

    def window(self):
        hwnd, pid = self._find()
        self.pid = pid
        if self.user.GetForegroundWindow() != hwnd:
            raise Rejected('not_foreground')
        return hwnd

    def _guard(self, hwnd):
        # Never type into whatever window may have taken the focus.
        if self.user.GetForegroundWindow() != hwnd:
            raise Rejected('not_foreground')

    def _key(self, hwnd, vk, scan, down=True, flags=0):
        self._guard(hwnd)
        event = Input(type=1, ki=KeyboardInput(vk, scan, flags | (0 if down else KEYUP), 0, 0))
        if self.user.SendInput(1, ctypes.byref(event), ctypes.sizeof(Input)) != 1:
            raise Rejected('bridge_missing')

    def _tap(self, hwnd, vk, scan):
        self._key(hwnd, vk, scan)
        self._key(hwnd, vk, scan, False)

    def _clear(self, hwnd):
        self._key(hwnd, VK_CONTROL, SCAN_CONTROL)
        self._tap(hwnd, VK_A, SCAN_A)
        self._key(hwnd, VK_CONTROL, SCAN_CONTROL, False)
        self._tap(hwnd, VK_BACK, SCAN_BACK)

    def send(self):
        hwnd = self.window()
        try:
            self._tap(hwnd, VK_CONSOLE, SCAN_CONSOLE)
            self.pause(.2)
            self._clear(hwnd)
            for char in self.command:
                self._key(hwnd, 0, ord(char), flags=UNICODE)
                self._key(hwnd, 0, ord(char), False, flags=UNICODE)
                self.pause(.01)
            self._guard(hwnd)
            self._tap(hwnd, VK_RETURN, SCAN_RETURN)
            self.pause(.2)
            self._tap(hwnd, VK_CONSOLE, SCAN_CONSOLE)
        except Rejected:
            if self.user.GetForegroundWindow() == hwnd:
                try:
                    self._clear(hwnd)
                    self._tap(hwnd, VK_CONSOLE, SCAN_CONSOLE)
                except Rejected:
                    pass
            raise
        return hwnd
