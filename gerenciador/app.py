"""Ciclo de vida: bandeja, WMI, hook e encerramento das threads."""

from __future__ import annotations

import logging
import queue
import sys
import threading
from logging.handlers import RotatingFileHandler

import flet as ft

from gerenciador.actions import hotkey_for, send_hotkey
from gerenciador.config_store import AppConfig, load, save
from gerenciador.device_monitor import DeviceMonitor, find_mouse
from gerenciador.gui import configure_page, open_installer_and_guide_dialog, show_window
from gerenciador.installer import is_system_installed, perform_system_uninstall, register_windows_uninstaller
from gerenciador.matching import describe_match
from gerenciador.mouse_hook import MouseHook
from gerenciador.paths import assets_dir, config_file, log_file
from gerenciador.single_instance import become_primary
from gerenciador.startup import apply as apply_startup
from gerenciador.tray import TrayIcon

log = logging.getLogger(__name__)


class ActionWorker(threading.Thread):
    def __init__(self) -> None:
        super().__init__(name="HotkeyWorker", daemon=False)
        self.queue: queue.Queue[str | None] = queue.Queue()

    def run(self) -> None:
        while True:
            hotkey = self.queue.get()
            if hotkey is None:
                return
            try:
                send_hotkey(hotkey)
            except Exception:
                log.exception("Falha ao enviar o atalho %s", hotkey)

    def stop(self) -> None:
        self.queue.put(None)


class Application:
    def __init__(self) -> None:
        self.config_path = config_file()
        self.config = load(self.config_path)
        self.status_text = "Iniciando..."
        self._lock = threading.Lock()
        self._shutting_down = False
        self._exit_requested = False
        self._active = False
        self.worker = ActionWorker()
        self.hook = MouseHook(self.worker.queue, self._on_button_detected)
        self.monitor = DeviceMonitor(self.reconcile)
        self.tray = TrayIcon(self.show_settings, self.quit_from_tray, self.show_guide, self.uninstall_app)
        self.page: ft.Page | None = None
        self._status_label = None
        self._refresh_devices = None
        self._ui_button_callback = None
        self._ui_status_callback = None
        self._services_started = False

    @property
    def shutting_down(self) -> bool:
        return self._shutting_down

    def start_background_services(self) -> None:
        if self._services_started:
            return
        self._services_started = True
        if self.config.setup_completed and is_system_installed():
            apply_startup(self.config.start_with_windows)
            register_windows_uninstaller()
        self.worker.start()
        self.tray.start()
        self.monitor.start()

    def attach(self, page: ft.Page) -> None:
        try:
            self.start_background_services()
            configure_page(page, self)
        except Exception:
            log.exception("Falha ao inicializar a interface e os serviços")
            raise

    def bind_ui(
        self,
        page: ft.Page,
        status_label,
        refresh_devices=None,
        on_button_detected=None,
        on_status_changed=None,
    ) -> None:
        self.page = page
        self._status_label = status_label
        self._refresh_devices = refresh_devices
        self._ui_button_callback = on_button_detected
        self._ui_status_callback = on_status_changed
        self._publish(self.status_text, self._active)

    def set_identifying(self, active: bool) -> None:
        self.hook.set_identifying(active)

    def _on_button_detected(self, key: str) -> None:
        cb = self._ui_button_callback
        if cb is not None:
            try:
                cb(key)
            except Exception:
                log.debug("Falha ao atualizar indicador de botão na UI", exc_info=True)

    def show_settings(self) -> None:
        page = self.page
        if page is None:
            return
        if self._status_label is not None:
            self._status_label.value = self.status_text
        show_window(page, self._refresh_devices)

    def show_guide(self) -> None:
        page = self.page
        if page is None:
            return
        show_window(page, self._refresh_devices)
        open_installer_and_guide_dialog(page, self, start_on_guide=True)

    def uninstall_app(self) -> None:
        threading.Thread(target=perform_system_uninstall, name="UninstallWorker", daemon=True).start()

    def save(self, config: AppConfig) -> str:
        config = config.sanitized()
        save(self.config_path, config)
        with self._lock:
            if self._shutting_down:
                return "O aplicativo está encerrando."
            self.config = config
        apply_startup(config.start_with_windows)
        self.reconcile()
        log.info("Configuração aplicada a partir da janela")
        return "Configuração salva e aplicada."

    def reconcile(self) -> None:
        with self._lock:
            if self._shutting_down:
                return
            config = self.config
        try:
            result = find_mouse(config.mouse_identifier)
        except Exception:
            log.exception("Falha ao consultar os dispositivos")
            self._publish("Não foi possível consultar os dispositivos. Os atalhos não foram alterados.", self._active)
            return

        hotkeys: dict[str, str | None] = {"x1": None, "x2": None, "chord": None}
        app_hotkeys: dict[str, dict[str, str | None]] = {}
        active = False
        if result.connected:
            hotkeys = {
                "x1": hotkey_for(config.x1_action, config.x1_custom_hotkey),
                "x2": hotkey_for(config.x2_action, config.x2_custom_hotkey),
                "chord": hotkey_for(config.chord_action, config.chord_custom_hotkey),
            }
            for prof in config.app_profiles:
                p_map = {
                    "x1": hotkey_for(prof.x1_action, prof.x1_custom_hotkey),
                    "x2": hotkey_for(prof.x2_action, prof.x2_custom_hotkey),
                    "chord": hotkey_for(prof.chord_action, prof.chord_custom_hotkey),
                }
                if any(p_map.values()):
                    app_hotkeys[prof.exe_name] = p_map
            active = bool(hotkeys["x1"] or hotkeys["x2"] or hotkeys["chord"] or app_hotkeys)
        status = describe_match(result)
        if result.connected and not active:
            status = status.replace("Atalhos ativos.", "Botões laterais sem atalho.")
        with self._lock:
            if self._shutting_down:
                return
            self.hook.update_hotkeys(hotkeys, app_hotkeys)
        self._publish(status, active)

    def quit_from_tray(self) -> None:
        with self._lock:
            if self._shutting_down:
                return
            self._shutting_down = True
        log.info("Encerrando pela bandeja")
        self.hook.stop()
        self.monitor.stop()
        self.worker.stop()
        self.tray.stop()
        self._destroy_window()

    def finish(self) -> None:
        self._shutting_down = True
        self.hook.stop()
        self.monitor.stop()
        self.worker.stop()
        self.tray.stop()
        if self.monitor.is_alive():
            self.monitor.join(timeout=4)
        self.hook.join(timeout=3)
        if self.worker.is_alive():
            self.worker.join(timeout=2)
        self.tray.join(timeout=2)
        log.info("Threads encerradas")

    def _destroy_window(self) -> None:
        page = self.page
        if page is None:
            return
        try:
            page.window.destroy()
        except Exception:
            log.exception("Falha ao fechar a janela do Flet")

    def _publish(self, status: str, active: bool) -> None:
        changed = status != self.status_text or active != self._active
        self.status_text = status
        self._active = active
        if changed:
            log.info(status)
        self.tray.update(status, active)
        label = self._status_label
        page = self.page
        if label is None or page is None:
            return
        label.value = status
        if self._ui_status_callback is not None:
            try:
                self._ui_status_callback(status, active)
            except Exception:
                pass
        try:
            page.update()
        except Exception:
            log.debug("Janela ainda não pôde ser atualizada", exc_info=True)


def setup_logging() -> None:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_handler = RotatingFileHandler(log_file(), maxBytes=512_000, backupCount=2, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)
    if sys.stderr is not None:
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        root.addHandler(console)

    def thread_exception(args) -> None:
        logging.getLogger("thread").error(
            "A thread %s terminou com erro",
            args.thread.name if args.thread else "?",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    threading.excepthook = thread_exception


def run() -> None:
    if sys.platform != "win32":
        raise SystemExit("Este aplicativo só funciona no Windows.")

    if "--uninstall" in sys.argv:
        perform_system_uninstall(quiet=("--quiet" in sys.argv))
        return

    setup_logging()
    log.info("Iniciando Gerenciador do Mouse")
    if not become_primary():
        log.info("Outra instância já está em execução")
        return

    app = Application()

    try:
        app.start_background_services()
        ft.app(
            target=app.attach,
            view=ft.AppView.FLET_APP_HIDDEN,
            assets_dir=str(assets_dir()),
        )
    finally:
        app.finish()
