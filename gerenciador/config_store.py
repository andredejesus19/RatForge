"""Leitura e gravação de config.json, incluindo perfis por aplicativo e onboarding."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path

from gerenciador.actions import normalize_action, sanitize_hotkey

log = logging.getLogger(__name__)


@dataclass
class AppProfile:
    app_name: str
    exe_name: str
    x1_action: str = "disabled"
    x2_action: str = "disabled"
    chord_action: str = "disabled"
    x1_custom_hotkey: str = ""
    x2_custom_hotkey: str = ""
    chord_custom_hotkey: str = ""

    def sanitized(self) -> AppProfile:
        exe = self.exe_name.strip().lower()
        if exe and not exe.endswith(".exe"):
            exe = f"{exe}.exe"
        return AppProfile(
            app_name=self.app_name.strip() or exe,
            exe_name=exe,
            x1_action=normalize_action(self.x1_action),
            x2_action=normalize_action(self.x2_action),
            chord_action=normalize_action(self.chord_action),
            x1_custom_hotkey=sanitize_hotkey(self.x1_custom_hotkey),
            x2_custom_hotkey=sanitize_hotkey(self.x2_custom_hotkey),
            chord_custom_hotkey=sanitize_hotkey(self.chord_custom_hotkey),
        )


@dataclass
class AppConfig:
    mouse_identifier: str = ""
    mouse_label: str = ""
    saved_devices: dict[str, str] = field(default_factory=dict)
    x1_action: str = "disabled"
    x2_action: str = "disabled"
    chord_action: str = "disabled"
    x1_custom_hotkey: str = ""
    x2_custom_hotkey: str = ""
    chord_custom_hotkey: str = ""
    app_profiles: list[AppProfile] = field(default_factory=list)
    start_with_windows: bool = True
    setup_completed: bool = False

    def sanitized(self) -> AppConfig:
        clean_saved: dict[str, str] = {}
        if isinstance(self.saved_devices, dict):
            for k, v in self.saved_devices.items():
                key_s = str(k).strip()
                val_s = str(v).strip()
                if key_s and val_s:
                    clean_saved[key_s] = val_s

        clean_profiles: list[AppProfile] = []
        seen_exes: set[str] = set()
        for prof in self.app_profiles or []:
            if isinstance(prof, dict):
                prof_obj = AppProfile(
                    app_name=str(prof.get("app_name", "")),
                    exe_name=str(prof.get("exe_name", "")),
                    x1_action=str(prof.get("x1_action", "disabled")),
                    x2_action=str(prof.get("x2_action", "disabled")),
                    chord_action=str(prof.get("chord_action", "disabled")),
                    x1_custom_hotkey=str(prof.get("x1_custom_hotkey", "")),
                    x2_custom_hotkey=str(prof.get("x2_custom_hotkey", "")),
                    chord_custom_hotkey=str(prof.get("chord_custom_hotkey", "")),
                ).sanitized()
            elif isinstance(prof, AppProfile):
                prof_obj = prof.sanitized()
            else:
                continue
            if prof_obj.exe_name and prof_obj.exe_name not in seen_exes:
                seen_exes.add(prof_obj.exe_name)
                clean_profiles.append(prof_obj)

        return AppConfig(
            mouse_identifier=self.mouse_identifier.strip(),
            mouse_label=self.mouse_label.strip(),
            saved_devices=clean_saved,
            x1_action=normalize_action(self.x1_action),
            x2_action=normalize_action(self.x2_action),
            chord_action=normalize_action(self.chord_action),
            x1_custom_hotkey=sanitize_hotkey(self.x1_custom_hotkey),
            x2_custom_hotkey=sanitize_hotkey(self.x2_custom_hotkey),
            chord_custom_hotkey=sanitize_hotkey(self.chord_custom_hotkey),
            app_profiles=clean_profiles,
            start_with_windows=bool(self.start_with_windows),
            setup_completed=bool(self.setup_completed),
        )


def load(path: Path) -> AppConfig:
    if not path.exists():
        config = AppConfig()
        save(path, config)
        return config

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        log.exception("config.json ilegível; um backup foi criado e a configuração voltou ao padrão")
        backup = path.with_suffix(".json.bak")
        try:
            path.replace(backup)
        except OSError:
            log.exception("Não foi possível renomear o config.json corrompido")
        config = AppConfig()
        save(path, config)
        return config

    if not isinstance(raw, dict):
        return AppConfig()

    saved_raw = raw.get("saved_devices")
    saved_dict = saved_raw if isinstance(saved_raw, dict) else {}
    profiles_raw = raw.get("app_profiles")
    profiles_list = profiles_raw if isinstance(profiles_raw, list) else []

    config = AppConfig(
        mouse_identifier=str(raw.get("mouse_identifier", "")),
        mouse_label=str(raw.get("mouse_label", "")),
        saved_devices=saved_dict,
        x1_action=str(raw.get("x1_action", "disabled")),
        x2_action=str(raw.get("x2_action", "disabled")),
        chord_action=str(raw.get("chord_action", "disabled")),
        x1_custom_hotkey=str(raw.get("x1_custom_hotkey", "")),
        x2_custom_hotkey=str(raw.get("x2_custom_hotkey", "")),
        chord_custom_hotkey=str(raw.get("chord_custom_hotkey", "")),
        app_profiles=profiles_list,
        start_with_windows=bool(raw.get("start_with_windows", True)),
        setup_completed=bool(raw.get("setup_completed", False)),
    ).sanitized()
    return config


def save(path: Path, config: AppConfig) -> None:
    config = config.sanitized()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(asdict(config), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)
