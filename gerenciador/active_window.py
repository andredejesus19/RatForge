"""Detecção da janela ativa (foreground), varredura de apps instalados e extração do ícone (.exe -> base64 PNG)."""

from __future__ import annotations

import base64
import ctypes
import io
import logging
import os
import re
import winreg
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

log = logging.getLogger(__name__)

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
DI_NORMAL = 0x0003

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

_user32.GetForegroundWindow.argtypes = []
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.IsWindowVisible.restype = wintypes.BOOL
_user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
_user32.GetWindowTextLengthW.restype = ctypes.c_int
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.restype = ctypes.c_int
_user32.GetDC.argtypes = [wintypes.HWND]
_user32.GetDC.restype = wintypes.HDC
_user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
_user32.ReleaseDC.restype = ctypes.c_int
_user32.DrawIconEx.argtypes = [
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HICON,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
    wintypes.HBRUSH,
    wintypes.UINT,
]
_user32.DrawIconEx.restype = wintypes.BOOL
_user32.DestroyIcon.argtypes = [wintypes.HICON]
_user32.DestroyIcon.restype = wintypes.BOOL

_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
_kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL

_shell32.ExtractIconExW.argtypes = [
    wintypes.LPCWSTR,
    ctypes.c_int,
    ctypes.POINTER(wintypes.HICON),
    ctypes.POINTER(wintypes.HICON),
    wintypes.UINT,
]
_shell32.ExtractIconExW.restype = wintypes.UINT


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


_gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
_gdi32.CreateCompatibleDC.restype = wintypes.HDC
_gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC,
    ctypes.POINTER(BITMAPINFOHEADER),
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE,
    wintypes.DWORD,
]
_gdi32.CreateDIBSection.restype = wintypes.HBITMAP
_gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
_gdi32.SelectObject.restype = wintypes.HGDIOBJ
_gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
_gdi32.DeleteObject.restype = wintypes.BOOL
_gdi32.DeleteDC.argtypes = [wintypes.HDC]
_gdi32.DeleteDC.restype = wintypes.BOOL

_EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_EnumWindowsProc, wintypes.LPARAM]
_user32.EnumWindows.restype = wintypes.BOOL

_RE_EXE_NAME = re.compile(r"([A-Za-z0-9_.\- ()]+\.exe)", re.IGNORECASE)

SHGFI_ICON = 0x00000100
SHGFI_LARGEICON = 0x00000000


class SHFILEINFOW(ctypes.Structure):
    _fields_ = [
        ("hIcon", wintypes.HICON),
        ("iIcon", ctypes.c_int),
        ("dwAttributes", wintypes.DWORD),
        ("szDisplayName", wintypes.WCHAR * 260),
        ("szTypeName", wintypes.WCHAR * 80),
    ]


_shell32.SHGetFileInfoW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.POINTER(SHFILEINFOW),
    wintypes.UINT,
    wintypes.UINT,
]
_shell32.SHGetFileInfoW.restype = ctypes.c_size_t

_IGNORED_PROCESSES = {
    "applicationframehost.exe",
    "shellexperiencehost.exe",
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "textinputhost.exe",
    "systemsettings.exe",
    "lockapp.exe",
    "ratforge.exe",
    "kratforge.exe",
    "gerenciadormouse.exe",
    "flet.exe",
    "dwm.exe",
    "csrss.exe",
    "svchost.exe",
    "nvidia share.exe",
    "nvidia overlay.exe",
}

_NOISE_EXE_SUBSTRINGS = (
    "unins",
    "uninstall",
    "setup",
    "install",
    "updater",
    "update.exe",
    "upgrader",
    "helper",
    "crash",
    "errorreporter",
    "charmap",
    "cleanmgr",
    "dfrgui",
    "iscsicpl",
    "magnify",
    "mdsched",
    "narrator",
    "odbcad32",
    "osk.exe",
    "psr.exe",
    "recoverydrive",
    "msinfo32",
    "msconfig",
    "perfmon",
    "regedit",
    "mstsc",
    "taskmgr",
    "cmd.exe",
    "powershell",
    "conhost",
    "ratforge",
    "gerenciadormouse",
    "idle.exe",
    "python.exe",
    "pythonw.exe",
    "git-cmd",
    "git-gui",
    "nvm.exe",
    "node.exe",
    "dsaservice",
    "iediag",
    "iexplore",
    "tabtip",
    "wab.exe",
    "wabmig",
    "licensemanager",
    "shellmcpservers",
    "acrobatinfo",
    "vcredist",
    "vc_redist",
    "dotnet-",
    "windowsdesktop-runtime",
    "aspnetcoreshared",
    "webview2",
    "arpproducticon",
    "livecaptions",
    "voiceaccess",
    "application.ndi",
    "application.network",
    "figma_agent",
    "gethelp",
)

_NOISE_APP_NAMES = (
    "redistributable",
    "runtime",
    ".net sdk",
    "shared framework",
    "installer",
    "driver",
    "assistente de instalação",
    "license support",
    "update",
    "desinstalar",
    "geforce overlay",
    "figma agent",
    "gethelp",
)

_NOISE_LNK_WORDS = (
    "uninstall",
    "desinstalar",
    "readme",
    "help",
    "manual",
    "website",
    "license",
    "module docs",
    "command prompt",
    "create new project",
    "reset position",
    "reset configuration",
    "factory defaults",
    "safe mode",
)

_icon_b64_cache: dict[str, str] = {}


@dataclass(frozen=True)
class AppEntry:
    exe_name: str
    display_name: str
    is_running: bool = False
    icon_b64: str = ""


def _hicon_to_base64(hicon: int) -> str:
    size = 32
    hdc_screen = _user32.GetDC(0)
    hdc_mem = _gdi32.CreateCompatibleDC(hdc_screen)
    try:
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = size
        bmi.biHeight = -size
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        bits = ctypes.c_void_p(0)
        hbmp = _gdi32.CreateDIBSection(hdc_mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        if not hbmp or not bits.value:
            return ""

        old_obj = _gdi32.SelectObject(hdc_mem, hbmp)
        try:
            _user32.DrawIconEx(hdc_mem, 0, 0, hicon, size, size, 0, None, DI_NORMAL)
            raw_bytes = ctypes.string_at(bits.value, size * size * 4)
            img = Image.frombuffer("RGBA", (size, size), raw_bytes, "raw", "BGRA", 0, 1).copy()
        finally:
            _gdi32.SelectObject(hdc_mem, old_obj)
            _gdi32.DeleteObject(hbmp)

        if not img.getbbox():
            return ""

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")
    finally:
        _gdi32.DeleteDC(hdc_mem)
        _user32.ReleaseDC(0, hdc_screen)


def _extract_icon_base64(file_path: str) -> str:
    """Extrai o ícone oficial de um .exe, .lnk ou .ico via Win32 API e retorna PNG em Base64."""
    if not file_path:
        return ""
    norm = os.path.normcase(os.path.expandvars(file_path.split(",")[0].strip("\"' ")))
    if norm in _icon_b64_cache:
        return _icon_b64_cache[norm]
    if not os.path.exists(norm):
        _icon_b64_cache[norm] = ""
        return ""

    # 1. Tenta SHGetFileInfoW (funciona tanto para .lnk quanto para .exe e .ico)
    sfi = SHFILEINFOW()
    try:
        res = _shell32.SHGetFileInfoW(
            norm,
            0,
            ctypes.byref(sfi),
            ctypes.sizeof(sfi),
            SHGFI_ICON | SHGFI_LARGEICON,
        )
        if res and sfi.hIcon:
            try:
                b64 = _hicon_to_base64(sfi.hIcon)
                if b64:
                    _icon_b64_cache[norm] = b64
                    return b64
            finally:
                _user32.DestroyIcon(sfi.hIcon)
    except Exception:
        pass

    # 2. Fallback para ExtractIconExW
    hbig = wintypes.HICON(0)
    hsmall = wintypes.HICON(0)
    try:
        count = _shell32.ExtractIconExW(norm, 0, ctypes.byref(hbig), ctypes.byref(hsmall), 1)
        hicon = hbig.value or hsmall.value
        if not count or not hicon:
            _icon_b64_cache[norm] = ""
            return ""
        b64 = _hicon_to_base64(hicon)
        _icon_b64_cache[norm] = b64
        return b64
    except Exception:
        return ""
    finally:
        if hbig.value:
            _user32.DestroyIcon(hbig)
        if hsmall.value:
            _user32.DestroyIcon(hsmall)


def _full_path_from_pid(pid: int) -> str:
    if not pid:
        return ""
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf = (wintypes.WCHAR * 512)()
        size = wintypes.DWORD(512)
        if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value.strip()
        return ""
    finally:
        _kernel32.CloseHandle(handle)


def _exe_from_pid(pid: int) -> str:
    full = _full_path_from_pid(pid)
    return os.path.basename(full).lower() if full else ""


def get_foreground_exe() -> str:
    """Retorna o nome do executável em foco (ex: 'chrome.exe') em ~0.05 ms."""
    try:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return _exe_from_pid(pid.value)
    except Exception:
        return ""


def _is_noise_exe(exe_name: str) -> bool:
    low = exe_name.strip().lower()
    if not low.endswith(".exe") or low in _IGNORED_PROCESSES:
        return True
    return any(sub in low for sub in _NOISE_EXE_SUBSTRINGS)


def _discover_installed_apps() -> dict[str, tuple[str, str]]:
    """Retorna {exe_name: (display_name, full_exe_or_icon_path)} dos apps instalados no notebook."""
    win_dir = os.environ.get("SystemRoot", r"C:\Windows")
    installed: dict[str, tuple[str, str]] = {
        "explorer.exe": ("Explorador de Arquivos", os.path.join(win_dir, "explorer.exe")),
    }

    # 1. Atalhos do Menu Iniciar e Área de Trabalho
    shortcut_dirs = [
        Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("USERPROFILE", "")) / "Desktop",
        Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop",
    ]
    for folder in shortcut_dirs:
        try:
            if not folder.exists():
                continue
            lnk_files = list(folder.rglob("*.lnk"))
        except OSError:
            continue
        for lnk in lnk_files:
            stem = lnk.stem.strip()
            stem_low = stem.lower()
            if any(w in stem_low for w in _NOISE_LNK_WORDS) or any(w in stem_low for w in _NOISE_APP_NAMES):
                continue
            try:
                raw_text = lnk.read_bytes().decode("utf-16le", errors="ignore")
                exe_matches = [m.group(1).strip() for m in _RE_EXE_NAME.finditer(raw_text)]
                valid_exes = [e for e in exe_matches if not _is_noise_exe(e)]
                if valid_exes:
                    exe_key = valid_exes[-1].lower()
                    installed.setdefault(exe_key, (stem, str(lnk)))
            except Exception:
                pass

    # 2. Chaves de Uninstall do Registro
    uninstall_roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, subkey in uninstall_roots:
        try:
            with winreg.OpenKey(hive, subkey) as root_key:
                count = winreg.QueryInfoKey(root_key)[0]
                for idx in range(count):
                    try:
                        sk_name = winreg.EnumKey(root_key, idx)
                        with winreg.OpenKey(root_key, sk_name) as sk:
                            disp_name = str(winreg.QueryValueEx(sk, "DisplayName")[0]).strip()
                            disp_icon = str(winreg.QueryValueEx(sk, "DisplayIcon")[0]).strip()
                            if not disp_name or not disp_icon:
                                continue
                            if any(bad in disp_name.lower() for bad in _NOISE_APP_NAMES):
                                continue
                            icon_path = disp_icon.split(",")[0].strip("\"' ")
                            if icon_path.lower().endswith(".exe") and os.path.exists(icon_path):
                                exe_key = os.path.basename(icon_path).lower()
                                if not _is_noise_exe(exe_key):
                                    installed.setdefault(exe_key, (disp_name, icon_path))
                    except OSError:
                        pass
        except OSError:
            pass

    # 3. Chaves de App Paths do Registro
    friendly_overrides = {
        "chrome.exe": "Google Chrome",
        "msedge.exe": "Microsoft Edge",
        "acrobat.exe": "Adobe Acrobat",
        "copilotapp.exe": "Microsoft Copilot",
        "wmplayer.exe": "Windows Media Player",
        "code.exe": "Visual Studio Code",
    }
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths") as k:
                for idx in range(winreg.QueryInfoKey(k)[0]):
                    try:
                        exe_raw = winreg.EnumKey(k, idx)
                        with winreg.OpenKey(k, exe_raw) as sk:
                            full_path = os.path.expandvars(str(winreg.QueryValueEx(sk, "")[0]).strip("\"' "))
                            if full_path.lower().endswith(".exe") and os.path.exists(full_path):
                                exe_key = os.path.basename(full_path).lower()
                                if not _is_noise_exe(exe_key):
                                    label = friendly_overrides.get(
                                        exe_key, os.path.splitext(os.path.basename(full_path))[0]
                                    )
                                    installed.setdefault(exe_key, (label, full_path))
                    except OSError:
                        pass
        except OSError:
            pass

    for exe_k, nice_lbl in friendly_overrides.items():
        if exe_k in installed:
            installed[exe_k] = (nice_lbl, installed[exe_k][1])

    return installed


def friendly_app_name(exe_name: str) -> str:
    clean = exe_name.strip().lower()
    installed = _discover_installed_apps()
    if clean in installed:
        return installed[clean][0]
    base = clean[:-4] if clean.endswith(".exe") else clean
    return base.capitalize()


def get_app_icon_b64(exe_name: str) -> str:
    clean = exe_name.strip().lower()
    installed = _discover_installed_apps()
    if clean in installed:
        return _extract_icon_base64(installed[clean][1])
    return ""


def list_selectable_apps() -> list[AppEntry]:
    """Retorna os aplicativos instalados no notebook com seus ícones reais em Base64."""
    installed = _discover_installed_apps()
    running: dict[str, tuple[str, str]] = {}

    def _cb(hwnd: int, _lparam: int) -> bool:
        try:
            if not _user32.IsWindowVisible(hwnd):
                return True
            length = _user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            pid = wintypes.DWORD(0)
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            full_path = _full_path_from_pid(pid.value)
            if not full_path:
                return True
            exe = os.path.basename(full_path).lower()
            if not exe or _is_noise_exe(exe):
                return True
            if exe not in running:
                title_buf = (wintypes.WCHAR * min(length + 1, 256))()
                _user32.GetWindowTextW(hwnd, title_buf, len(title_buf))
                win_title = title_buf.value.strip()
                if any(bad in win_title.lower() for bad in _NOISE_APP_NAMES):
                    return True
                if exe in installed:
                    running[exe] = (installed[exe][0], full_path)
                else:
                    short_title = win_title.split(" - ")[-1].strip()[:36] if win_title else exe[:-4].capitalize()
                    running[exe] = (short_title, full_path)
        except Exception:
            pass
        return True

    try:
        _user32.EnumWindows(_EnumWindowsProc(_cb), 0)
    except Exception:
        log.debug("Falha ao enumerar janelas abertas", exc_info=True)

    entries: list[AppEntry] = []
    for exe, (name, path) in sorted(running.items(), key=lambda x: x[1][0].casefold()):
        entries.append(
            AppEntry(
                exe_name=exe,
                display_name=name,
                is_running=True,
                icon_b64=_extract_icon_base64(path),
            )
        )

    for exe, (name, path) in sorted(installed.items(), key=lambda x: x[1][0].casefold()):
        if exe not in running:
            entries.append(
                AppEntry(
                    exe_name=exe,
                    display_name=name,
                    is_running=False,
                    icon_b64=_extract_icon_base64(path),
                )
            )

    return entries
