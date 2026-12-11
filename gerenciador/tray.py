"""Ícone da bandeja com o rato transparente RatForge. A janela de configuração não abre sozinha."""

from __future__ import annotations

import logging
import threading

from PIL import Image, ImageDraw, ImageEnhance

from gerenciador.paths import icon_png_file, tray_icon_png_file

log = logging.getLogger(__name__)


def build_icon(active: bool) -> Image.Image:
    size = 64
    logo_path = tray_icon_png_file()
    if not logo_path.exists():
        logo_path = icon_png_file()
    if logo_path.exists():
        try:
            base = Image.open(logo_path).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
            if not active:
                # Quando desconectado/inativo, deixa mais escuro/dessaturado mantendo a transparência
                r, g, b, a = base.split()
                rgb = Image.merge("RGB", (r, g, b))
                rgb = ImageEnhance.Color(rgb).enhance(0.2)
                rgb = ImageEnhance.Brightness(rgb).enhance(0.55)
                r2, g2, b2 = rgb.split()
                base = Image.merge("RGBA", (r2, g2, b2, a))
            return base
        except Exception:
            log.debug("Não foi possível carregar tray_icon.png; usando ícone vetorial", exc_info=True)

    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    color = (31, 111, 139, 255) if active else (138, 143, 152, 255)
    draw.ellipse((2, 2, 62, 62), fill=color)
    draw.rounded_rectangle((24, 12, 46, 52), radius=11, fill=(255, 255, 255, 240))
    draw.line((35, 14, 35, 26), fill=color, width=2)
    accent = (47, 158, 98, 255) if active else (210, 214, 220, 255)
    draw.rounded_rectangle((14, 20, 23, 30), radius=2, fill=accent)
    draw.rounded_rectangle((14, 33, 23, 43), radius=2, fill=accent)
    return image


class TrayIcon:
    def __init__(self, on_settings, on_quit, on_guide=None, on_uninstall=None) -> None:
        self._on_settings = on_settings
        self._on_quit = on_quit
        self._on_guide = on_guide
        self._on_uninstall = on_uninstall
        self._icon = None
        self._thread: threading.Thread | None = None
        self._active = False
        self.status_text = "Iniciando..."

    def start(self) -> None:
        import pystray

        menu = pystray.Menu(
            pystray.MenuItem(lambda item: self.status_text, lambda icon, item: None, enabled=False),
            pystray.MenuItem("Configurações", self._settings, default=True),
            pystray.MenuItem("Guia de Como Usar", self._guide),
            pystray.MenuItem("Desinstalar RatForge", self._uninstall),
            pystray.MenuItem("Sair", self._quit),
        )
        self._icon = pystray.Icon(
            "RatForge",
            build_icon(False),
            self.status_text,
            menu,
        )
        self._thread = self._icon.run_detached()
        log.info("Ícone da bandeja criado")

    def update(self, status: str, active: bool) -> None:
        self.status_text = status
        icon = self._icon
        if icon is None:
            return
        try:
            icon.title = status
            if active != self._active:
                self._active = active
                icon.icon = build_icon(active)
            icon.update_menu()
        except Exception:
            log.exception("Falha ao atualizar o ícone da bandeja")

    def stop(self) -> None:
        icon = self._icon
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                log.exception("Falha ao remover o ícone da bandeja")

    def join(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _settings(self, icon, item) -> None:
        try:
            self._on_settings()
        except Exception:
            log.exception("Falha ao abrir as configurações")

    def _guide(self, icon, item) -> None:
        try:
            if self._on_guide is not None:
                self._on_guide()
            else:
                self._on_settings()
        except Exception:
            log.exception("Falha ao abrir o guia")

    def _uninstall(self, icon, item) -> None:
        try:
            if self._on_uninstall is not None:
                self._on_uninstall()
        except Exception:
            log.exception("Falha ao iniciar desinstalação pelo menu da bandeja")

    def _quit(self, icon, item) -> None:
        try:
            self._on_quit()
        except Exception:
            log.exception("Falha ao encerrar pelo menu da bandeja")
