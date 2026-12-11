"""Garante uma instância só. A segunda apenas avisa que o app já está na bandeja."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

_mutex_handle: int | None = None

ERROR_ALREADY_EXISTS = 183
MB_ICONINFORMATION = 0x00000040

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32 = ctypes.WinDLL("user32", use_last_error=True)

_kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL

_user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
_user32.MessageBoxW.restype = ctypes.c_int


def become_primary() -> bool:
    """Retorna True na primeira instância. O handle fica vivo até o processo sair."""
    global _mutex_handle
    handle = _kernel32.CreateMutexW(None, False, "Local\\GerenciadorDoMouse")
    already_running = ctypes.get_last_error() == ERROR_ALREADY_EXISTS
    if already_running:
        if handle:
            _kernel32.CloseHandle(handle)
        _user32.MessageBoxW(
            None,
            "O RatForge já está em execução. Abra as configurações pelo ícone da bandeja.",
            "RatForge",
            MB_ICONINFORMATION,
        )
        return False
    _mutex_handle = handle
    return True
