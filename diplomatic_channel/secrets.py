"""Windows user-bound DPAPI storage; never export credentials with the project."""
import ctypes
import os
from ctypes import wintypes

from .core import Rejected


class Blob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]


def _convert(data, decrypt=False):
    if os.name != 'nt':
        raise Rejected('key_windows')
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    out = Blob()
    if decrypt:
        func = crypt.CryptUnprotectData
    else:
        func = crypt.CryptProtectData
    func.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                     ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    func.restype = wintypes.BOOL
    if not func(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(out)):
        raise Rejected('key_failed')
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        kernel.LocalFree(out.data)


def protect(text):
    return _convert(text.encode('utf-8'))


def unprotect(data):
    try:
        return _convert(data, True).decode('utf-8')
    except (UnicodeError, OSError):
        raise Rejected('key_failed') from None


def save_key(settings, text):
    path = settings.root / 'provider.dpapi'
    temp = path.with_suffix('.tmp')
    temp.write_bytes(protect(text))
    os.replace(temp, path)


def load_key(settings):
    try:
        return unprotect((settings.root / 'provider.dpapi').read_bytes())
    except OSError:
        raise Rejected('api_config') from None
