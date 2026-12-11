"""Registro em HKCU para o aplicativo abrir com o Windows, sem pedir administrador."""

from __future__ import annotations

import logging
import sys
import winreg
from pathlib import Path

from gerenciador.paths import main_script

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "RatForge"
LEGACY_VALUE_NAME = "GerenciadorDoMouse"


def launch_command(target_exe: Path | None = None) -> str:
    if target_exe is not None and target_exe.exists():
        return f'"{target_exe.resolve()}"'
    if getattr(sys, "frozen", False):
        installed_exe = (
            Path(sys.executable).resolve().parent.parent / "RatForge" / "RatForge.exe"
        )
        local_installed = (
            Path.home() / "AppData" / "Local" / "Programs" / "RatForge" / "RatForge.exe"
        )
        if local_installed.exists():
            return f'"{local_installed.resolve()}"'
        return f'"{Path(sys.executable).resolve()}"'

    python = Path(sys.executable).resolve()
    pythonw = python.with_name("pythonw.exe")
    interpreter = pythonw if pythonw.exists() else python
    return f'"{interpreter}" "{main_script()}"'


def apply(enabled: bool, target_exe: Path | None = None) -> None:
    command = launch_command(target_exe)
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY,
            0,
            winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE,
        ) as key:
            # Remove a chave com o nome antigo (GerenciadorDoMouse), se existir
            try:
                winreg.DeleteValue(key, LEGACY_VALUE_NAME)
            except FileNotFoundError:
                pass

            if not enabled:
                try:
                    winreg.DeleteValue(key, VALUE_NAME)
                    log.info("Entrada de inicialização removida")
                except FileNotFoundError:
                    pass
                return
            try:
                current_val, _ = winreg.QueryValueEx(key, VALUE_NAME)
                if current_val == command:
                    return
            except FileNotFoundError:
                pass
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)
            log.info("Inicialização registrada: %s", command)
    except OSError:
        log.exception("Falha ao atualizar a inicialização do Windows")
