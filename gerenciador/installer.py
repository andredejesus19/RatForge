"""Instalação e Desinstalação completas do RatForge no Windows (Registro Uninstall, Atalhos e Limpeza)."""

from __future__ import annotations

import ctypes
import logging
import os
import shutil
import subprocess
import sys
import winreg
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from gerenciador.paths import icon_ico_file
from gerenciador.startup import apply as apply_startup

log = logging.getLogger(__name__)

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\RatForge"
MB_YESNO = 0x00000004
MB_ICONQUESTION = 0x00000020
MB_ICONINFORMATION = 0x00000040
IDYES = 6

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
_user32.MessageBoxW.restype = ctypes.c_int


def get_install_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / "RatForge"


def _get_known_folder(folder_name: str, fallback: Path) -> Path:
    """Obtém o caminho real da pasta Desktop ou Start Menu do usuário (mesmo com OneDrive ativo)."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as key:
            raw_val, _ = winreg.QueryValueEx(key, folder_name)
            expanded = Path(os.path.expandvars(str(raw_val)))
            if expanded.exists():
                return expanded
    except OSError:
        pass
    return fallback


def _desktop_shortcut_path() -> Path:
    default_desktop = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
    return _get_known_folder("Desktop", default_desktop) / "RatForge.lnk"


def _start_menu_dir() -> Path:
    default_programs = (
        Path(os.environ.get("APPDATA", str(Path.home())))
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
    )
    return _get_known_folder("Programs", default_programs)


def _create_windows_shortcut(
    shortcut_path: Path,
    target_exe: Path,
    work_dir: Path,
    icon_path: Path,
    arguments: str = "",
) -> None:
    """Cria atalho .lnk nativo no Windows via WScript.Shell."""
    args_line = f'$s.Arguments = "{arguments}"; ' if arguments else ""
    ps_cmd = (
        f'$ws = New-Object -ComObject WScript.Shell; '
        f'$s = $ws.CreateShortcut("{shortcut_path}"); '
        f'$s.TargetPath = "{target_exe}"; '
        f'{args_line}'
        f'$s.WorkingDirectory = "{work_dir}"; '
        f'$s.IconLocation = "{icon_path}"; '
        f'$s.Save()'
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
        check=False,
        creationflags=0x08000000,
    )


def is_system_installed() -> bool:
    """Retorna True somente se o RatForge estiver instalado e registrado no Windows."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0, winreg.KEY_READ):
            pass
    except OSError:
        return False
    return (get_install_dir() / "RatForge.exe").exists()


def register_windows_uninstaller(target_exe: Path | None = None) -> None:
    """Registra o RatForge em 'Aplicativos Instalados' do Windows (HKCU\\...\\Uninstall\\RatForge)."""
    try:
        if target_exe is None:
            install_exe = get_install_dir() / "RatForge.exe"
            if install_exe.exists():
                target_exe = install_exe
            elif getattr(sys, "frozen", False):
                target_exe = Path(sys.executable).resolve()
            else:
                return

        target_exe = target_exe.resolve()
        install_folder = target_exe.parent
        ico_candidate = install_folder / "icon.ico"
        display_icon = str(ico_candidate if ico_candidate.exists() else target_exe)
        uninstall_cmd = f'"{target_exe}" --uninstall'
        size_kb = max(1024, int(target_exe.stat().st_size // 1024)) if target_exe.exists() else 65000

        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            UNINSTALL_KEY,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "RatForge")
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, "1.0.0")
            winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, "RatForge")
            winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, display_icon)
            winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_folder))
            winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, uninstall_cmd)
            winreg.SetValueEx(key, "QuietUninstallString", 0, winreg.REG_SZ, f'{uninstall_cmd} --quiet')
            winreg.SetValueEx(key, "InstallDate", 0, winreg.REG_SZ, datetime.now().strftime("%Y%m%d"))
            winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, size_kb)
            winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
    except Exception:
        log.debug("Não foi possível registrar chave de Uninstall no Windows", exc_info=True)


def perform_system_install(
    create_desktop_shortcut: bool,
    create_start_menu: bool,
    enable_autostart: bool = True,
) -> tuple[bool, str]:
    """Instala o RatForge em %LOCALAPPDATA%\\Programs\\RatForge, cria atalhos e registra o Desinstalador."""
    try:
        current_exe = (
            Path(sys.executable).resolve()
            if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent.parent / "dist" / "RatForge.exe"
        )
        install_dir = get_install_dir()
        install_dir.mkdir(parents=True, exist_ok=True)

        target_exe = current_exe
        if current_exe.exists() and current_exe.suffix.lower() == ".exe":
            dest_exe = install_dir / "RatForge.exe"
            if current_exe != dest_exe:
                try:
                    shutil.copy2(current_exe, dest_exe)
                    target_exe = dest_exe
                except OSError:
                    target_exe = current_exe

            src_cfg = current_exe.parent / "config.json"
            dest_cfg = install_dir / "config.json"
            if src_cfg.exists() and not dest_cfg.exists():
                try:
                    shutil.copy2(src_cfg, dest_cfg)
                except OSError:
                    pass

        ico = icon_ico_file()
        dest_ico = install_dir / "icon.ico"
        if ico.exists():
            try:
                shutil.copy2(ico, dest_ico)
            except OSError:
                dest_ico = ico
        else:
            dest_ico = target_exe

        if create_desktop_shortcut:
            desktop_lnk = _desktop_shortcut_path()
            if desktop_lnk.parent.exists():
                _create_windows_shortcut(desktop_lnk, target_exe, target_exe.parent, dest_ico)

        if create_start_menu:
            sm_dir = _start_menu_dir()
            if sm_dir.exists():
                _create_windows_shortcut(sm_dir / "RatForge.lnk", target_exe, target_exe.parent, dest_ico)
                _create_windows_shortcut(
                    sm_dir / "Desinstalar RatForge.lnk",
                    target_exe,
                    target_exe.parent,
                    dest_ico,
                    arguments="--uninstall",
                )

        apply_startup(enable_autostart, target_exe)
        register_windows_uninstaller(target_exe)
        return True, "RatForge instalado e registrado no Windows com sucesso!"
    except Exception as exc:
        log.exception("Erro ao instalar o RatForge")
        return False, f"Instalação concluída com aviso: {exc}"


def perform_system_uninstall(quiet: bool = False) -> None:
    """Remove atalhos, chaves de inicialização/desinstalação, encerra instâncias e apaga arquivos instalados."""
    if not quiet:
        answer = _user32.MessageBoxW(
            None,
            "Tem certeza que deseja desinstalar o RatForge do seu computador?\n\n"
            "Isso removerá os atalhos, a inicialização automática com o Windows e a pasta instalada.",
            "Desinstalar RatForge",
            MB_YESNO | MB_ICONQUESTION,
        )
        if answer != IDYES:
            return

    # 1. Remove da inicialização do Windows (HKCU\...\Run)
    try:
        apply_startup(False)
    except Exception:
        pass

    # 2. Remove do painel 'Aplicativos Instalados' do Windows (HKCU\...\Uninstall\RatForge)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except FileNotFoundError:
        pass
    except OSError:
        log.debug("Não foi possível excluir chave Uninstall", exc_info=True)

    # 3. Remove atalhos da Área de Trabalho e do Menu Iniciar
    shortcuts_to_remove = [
        _desktop_shortcut_path(),
        _start_menu_dir() / "RatForge.lnk",
        _start_menu_dir() / "Desinstalar RatForge.lnk",
    ]
    for lnk in shortcuts_to_remove:
        try:
            if lnk.exists():
                lnk.unlink()
        except OSError:
            pass

    # 3.5. Marca setup_completed=False em qualquer config.json local do executável que disparou a desinstalação
    if getattr(sys, "frozen", False):
        local_cfg = Path(sys.executable).resolve().parent / "config.json"
        if local_cfg.exists():
            try:
                import json

                data = json.loads(local_cfg.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    data["setup_completed"] = False
                    local_cfg.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            except Exception:
                pass

    install_dir = get_install_dir()

    if not quiet:
        _user32.MessageBoxW(
            None,
            "O RatForge foi desinstalado com sucesso!",
            "RatForge",
            MB_ICONINFORMATION,
        )

    # 4. Encerra processos em execução e remove a pasta instalada (%LOCALAPPDATA%\Programs\RatForge) em background
    cleanup_cmd = (
        f'ping 127.0.0.1 -n 2 > nul & '
        f'taskkill /F /IM RatForge.exe /T > nul 2>&1 & '
        f'taskkill /F /IM flet.exe /T > nul 2>&1 & '
        f'ping 127.0.0.1 -n 2 > nul & '
        f'rmdir /s /q "{install_dir}" > nul 2>&1'
    )
    subprocess.Popen(
        ["cmd.exe", "/c", cleanup_cmd],
        creationflags=0x08000000,
        close_fds=True,
    )
    sys.exit(0)
