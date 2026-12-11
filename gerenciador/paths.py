"""Caminhos estáveis ao lado do .exe (ou da pasta do projeto, em desenvolvimento)."""

from __future__ import annotations

import sys
from pathlib import Path


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def bundle_root() -> Path:
    """Diretório onde recursos empacotados (assets) ficam em execução congelada ou dev."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()
    return project_root()


def assets_dir() -> Path:
    for base in (bundle_root(), project_root(), project_root().parent):
        candidate = base / "assets"
        if candidate.exists():
            return candidate
    return bundle_root() / "assets"


def icon_ico_file() -> Path:
    return assets_dir() / "icon.ico"


def icon_png_file() -> Path:
    return assets_dir() / "icon.png"


def tray_icon_png_file() -> Path:
    return assets_dir() / "tray_icon.png"


def config_file() -> Path:
    return project_root() / "config.json"


def log_file() -> Path:
    return project_root() / "gerenciador.log"


def main_script() -> Path:
    return project_root() / "main.py"
