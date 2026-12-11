"""Hook WH_MOUSE_LL que cancela o clique lateral, suporta X1+X2 simultâneo, perfis por App e identifica botões."""

from __future__ import annotations

import ctypes
import logging
import queue
import threading
import time
from collections.abc import Callable
from ctypes import wintypes

from gerenciador.active_window import get_foreground_exe

log = logging.getLogger(__name__)

WH_MOUSE_LL = 14
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
WM_QUIT = 0x0012
HC_ACTION = 0
PM_NOREMOVE = 0x0000
XBUTTON1 = 0x0001
XBUTTON2 = 0x0002
LLMHF_INJECTED = 0x00000001

CHORD_WINDOW_SECONDS = 0.085

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", POINT),
    ]


LPMSG = ctypes.POINTER(MSG)

user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HANDLE
user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.GetMessageW.argtypes = [LPMSG, wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int
user32.PeekMessageW.argtypes = [LPMSG, wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
user32.PeekMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [LPMSG]
user32.TranslateMessage.restype = wintypes.BOOL
user32.DispatchMessageW.argtypes = [LPMSG]
user32.DispatchMessageW.restype = LRESULT
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL

kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD


class MouseHook:
    def __init__(
        self,
        actions: queue.Queue[str | None],
        on_button_event: Callable[[str], None] | None = None,
    ) -> None:
        self._actions_queue = actions
        self._on_button_event = on_button_event
        self._lock = threading.Lock()
        self._hotkeys: dict[str, str] = {}
        self._app_hotkeys: dict[str, dict[str, str]] = {}
        self._identifying = False
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._tid = 0
        self._hook: int | None = None
        self._proc = HOOKPROC(self._callback)
        self._last_down: dict[str, float] = {}
        self._pressed: set[str] = set()
        self._chord_latched = False
        self._pending_timer: threading.Timer | None = None
        self._pending_key: str | None = None
        self._pending_hotkey: str | None = None

    def update_hotkeys(
        self,
        hotkeys: dict[str, str | None],
        app_hotkeys: dict[str, dict[str, str | None]] | None = None,
    ) -> None:
        cleaned = {button: hotkey for button, hotkey in hotkeys.items() if hotkey}
        cleaned_apps: dict[str, dict[str, str]] = {}
        if app_hotkeys:
            for exe_name, mapping in app_hotkeys.items():
                sub = {btn: hk for btn, hk in mapping.items() if hk}
                if sub:
                    cleaned_apps[exe_name.strip().lower()] = sub
        with self._lock:
            self._hotkeys = cleaned
            self._app_hotkeys = cleaned_apps
        self._reconcile_thread()

    def set_identifying(self, active: bool) -> None:
        with self._lock:
            self._identifying = bool(active)
        self._reconcile_thread()

    def _reconcile_thread(self) -> None:
        with self._lock:
            should_run = bool(self._hotkeys) or bool(self._app_hotkeys) or self._identifying
            running = self._thread is not None and self._thread.is_alive()
        if should_run and not running:
            self._start()
        elif not should_run and running:
            self._stop_thread()

    def stop(self) -> None:
        with self._lock:
            self._hotkeys = {}
            self._app_hotkeys = {}
            self._identifying = False
            self._cancel_pending_locked()
        self._stop_thread()

    def join(self, timeout: float | None = None) -> None:
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def _cancel_pending_locked(self) -> None:
        if self._pending_timer is not None:
            self._pending_timer.cancel()
            self._pending_timer = None
        self._pending_key = None
        self._pending_hotkey = None

    def _start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._ready.clear()
            self._tid = 0
            thread = threading.Thread(target=self._loop, name="MouseHook", daemon=False)
            self._thread = thread
            thread.start()
        if not self._ready.wait(timeout=3):
            log.error("A thread do hook não ficou pronta")
            return
        if not self._hook:
            log.error("O Windows recusou o hook do mouse (erro %s)", ctypes.get_last_error())

    def _stop_thread(self) -> None:
        with self._lock:
            thread = self._thread
            self._cancel_pending_locked()
            self._pressed.clear()
            self._chord_latched = False
        if thread is None or not thread.is_alive():
            return
        self._ready.wait(timeout=3)
        tid = self._tid
        if tid:
            user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
        thread.join(timeout=3)
        if thread.is_alive():
            log.warning("A thread do hook não encerrou no tempo esperado")
            return
        with self._lock:
            if self._thread is thread:
                self._thread = None
                self._tid = 0
                self._hook = None

    def _loop(self) -> None:
        message = MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, PM_NOREMOVE)
        self._tid = kernel32.GetCurrentThreadId()
        hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._proc, None, 0)
        self._hook = hook or None
        self._ready.set()
        if not hook:
            log.error("SetWindowsHookExW falhou: %s", ctypes.get_last_error())
            return

        log.info("Hook dos botões laterais instalado")
        try:
            while True:
                result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
                if result == 0:
                    break
                if result == -1:
                    log.error("GetMessageW falhou: %s", ctypes.get_last_error())
                    break
                user32.TranslateMessage(ctypes.byref(message))
                user32.DispatchMessageW(ctypes.byref(message))
        finally:
            user32.UnhookWindowsHookEx(hook)
            self._hook = None
            log.info("Hook dos botões laterais removido")

    def _callback(self, n_code: int, w_param: int, l_param: int) -> int:
        try:
            if n_code == HC_ACTION and w_param in (WM_XBUTTONDOWN, WM_XBUTTONUP):
                info = ctypes.cast(l_param, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                if not (info.flags & LLMHF_INJECTED):
                    button = (info.mouseData >> 16) & 0xFFFF
                    key = "x1" if button == XBUTTON1 else "x2" if button == XBUTTON2 else ""
                    if key:
                        should_suppress = self._handle_xbutton(key, w_param == WM_XBUTTONDOWN)
                        if should_suppress:
                            return 1
        except Exception:
            log.exception("Erro no hook do mouse; o clique foi repassado")
        return int(user32.CallNextHookEx(None, n_code, w_param, l_param))

    def _resolve_effective_hotkeys(self) -> tuple[dict[str, str], bool]:
        with self._lock:
            effective = dict(self._hotkeys)
            app_map = dict(self._app_hotkeys)
            identifying = self._identifying

        if app_map and not identifying:
            fg_exe = get_foreground_exe()
            if fg_exe and fg_exe in app_map:
                # Sobrescreve apenas os botões configurados para este aplicativo; mantém o Geral nos demais
                for btn_key, hk in app_map[fg_exe].items():
                    if hk:
                        effective[btn_key] = hk

        return effective, identifying

    def _handle_xbutton(self, key: str, is_down: bool) -> bool:
        hotkeys, identifying = self._resolve_effective_hotkeys()

        has_chord = bool(hotkeys.get("chord"))
        has_single = bool(hotkeys.get(key))
        should_suppress = identifying or has_single or has_chord

        if is_down:
            now = time.monotonic()
            if now - self._last_down.get(key, 0.0) < 0.05:
                return should_suppress
            self._last_down[key] = now

            other = "x2" if key == "x1" else "x1"
            with self._lock:
                self._pressed.add(key)
                both_down = other in self._pressed or self._pending_key == other
                if both_down and (has_chord or identifying):
                    self._cancel_pending_locked()
                    self._chord_latched = True
                    fire_chord = True
                else:
                    fire_chord = False

            if fire_chord:
                self._notify_ui("chord")
                if not identifying and hotkeys.get("chord"):
                    self._actions_queue.put(hotkeys["chord"])
                return True

            if has_chord or identifying:
                with self._lock:
                    self._cancel_pending_locked()
                    self._pending_key = key
                    self._pending_hotkey = hotkeys.get(key, "")
                    timer = threading.Timer(CHORD_WINDOW_SECONDS, self._flush_pending, args=(key,))
                    timer.daemon = True
                    self._pending_timer = timer
                    timer.start()
                return should_suppress

            self._notify_ui(key)
            if has_single:
                self._actions_queue.put(hotkeys[key])
            return should_suppress

        else:
            with self._lock:
                self._pressed.discard(key)
                was_chord = self._chord_latched
                if not self._pressed:
                    self._chord_latched = False
                pending_same = self._pending_key == key
                pending_hk = self._pending_hotkey
                if pending_same and not was_chord:
                    self._cancel_pending_locked()

            if pending_same and not was_chord:
                self._notify_ui(key)
                if not identifying and pending_hk:
                    self._actions_queue.put(pending_hk)

            return should_suppress or was_chord

    def _flush_pending(self, key: str) -> None:
        with self._lock:
            if self._pending_key != key or self._chord_latched:
                return
            pending_hk = self._pending_hotkey
            self._pending_key = None
            self._pending_timer = None
            self._pending_hotkey = None
            identifying = self._identifying

        self._notify_ui(key)
        if not identifying and pending_hk:
            self._actions_queue.put(pending_hk)

    def _notify_ui(self, detected_key: str) -> None:
        callback = self._on_button_event
        if callback is None:
            return
        try:
            callback(detected_key)
        except Exception:
            log.debug("Falha ao notificar UI sobre botão detectado", exc_info=True)
