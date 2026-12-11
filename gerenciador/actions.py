"""Atalhos oferecidos na interface e o envio deles pelo teclado."""

from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Action:
    id: str
    label: str
    hotkey: str | None


ACTIONS: dict[str, Action] = {
    "disabled": Action("disabled", "Desativado", None),
    "copy": Action("copy", "Copiar (Ctrl+C)", "ctrl+c"),
    "paste": Action("paste", "Colar (Ctrl+V)", "ctrl+v"),
    "cut": Action("cut", "Recortar (Ctrl+X)", "ctrl+x"),
    "undo": Action("undo", "Desfazer (Ctrl+Z)", "ctrl+z"),
    "alt_tab": Action("alt_tab", "Alt+Tab (Alternar janela)", "alt+tab"),
    "task_view": Action("task_view", "Visão de Tarefas (Win+Tab)", "windows+tab"),
    "desktop_next": Action("desktop_next", "Próxima Área de Trabalho (Ctrl+Win+Dir)", "ctrl+windows+right"),
    "desktop_prev": Action("desktop_prev", "Área de Trabalho Anterior (Ctrl+Win+Esq)", "ctrl+windows+left"),
    "forward": Action("forward", "Avançar (Alt+Seta Direita)", "alt+right"),
    "back": Action("back", "Voltar (Alt+Seta Esquerda)", "alt+left"),
    "close_tab": Action("close_tab", "Fechar Aba (Ctrl+W)", "ctrl+w"),
    "reopen_tab": Action("reopen_tab", "Reabrir Aba (Ctrl+Shift+T)", "ctrl+shift+t"),
    "custom": Action("custom", "Atalho Personalizado...", None),
}


def normalize_action(action_id: str | None) -> str:
    if action_id in ACTIONS:
        return action_id
    return "disabled"


def sanitize_hotkey(custom_hotkey: str | None) -> str:
    if not custom_hotkey:
        return ""
    cleaned = custom_hotkey.strip().lower()
    # Normaliza nomes comuns para o formato aceito pela biblioteca keyboard
    replacements = {
        "control": "ctrl",
        "win": "windows",
        "super": "windows",
        "meta": "windows",
        "return": "enter",
        "escape": "esc",
        "del": "delete",
        "ins": "insert",
        "pgup": "page up",
        "pgdn": "page down",
        "seta direita": "right",
        "seta esquerda": "left",
        "seta cima": "up",
        "seta baixo": "down",
    }
    parts = [p.strip() for p in cleaned.split("+") if p.strip()]
    normalized_parts = [replacements.get(p, p) for p in parts]
    return "+".join(normalized_parts)


def hotkey_for(action_id: str, custom_hotkey: str = "") -> str | None:
    action_key = normalize_action(action_id)
    if action_key == "custom":
        cleaned = sanitize_hotkey(custom_hotkey)
        return cleaned if cleaned else None
    return ACTIONS[action_key].hotkey


def record_shortcut(timeout: float = 8.0) -> str:
    """Captura uma combinação de teclas pressionada pelo usuário."""
    import keyboard

    pressed: list[str] = []
    active: set[str] = set()
    done = False

    modifier_order = {"ctrl": 0, "shift": 1, "alt": 2, "windows": 3}

    def normalize_name(name: str) -> str:
        n = name.strip().lower()
        if n in ("left ctrl", "right ctrl", "control"):
            return "ctrl"
        if n in ("left shift", "right shift"):
            return "shift"
        if n in ("left alt", "right alt", "alt gr"):
            return "alt"
        if n in ("left windows", "right windows", "win"):
            return "windows"
        return n

    def on_event(event) -> None:
        nonlocal done
        if done or not event.name:
            return
        key = normalize_name(event.name)
        if event.event_type == keyboard.KEY_DOWN:
            active.add(key)
            if key not in pressed:
                pressed.append(key)
            # Se apertou uma tecla que não é modificadora, finaliza na hora
            if key not in modifier_order:
                done = True
        elif event.event_type == keyboard.KEY_UP:
            active.discard(key)
            if pressed and not active:
                done = True

    hook = keyboard.hook(on_event)
    try:
        deadline = time.monotonic() + timeout
        while not done and time.monotonic() < deadline:
            time.sleep(0.03)
    finally:
        keyboard.unhook(hook)

    if not pressed:
        return ""
    mods = sorted([k for k in pressed if k in modifier_order], key=lambda k: modifier_order[k])
    others = [k for k in pressed if k not in modifier_order]
    return "+".join(mods + others)


def send_hotkey(hotkey: str) -> None:
    """Injeta o atalho fora do hook do mouse.

    Alt+Tab precisa do Alt pressionado enquanto o Tab chega, senão o Windows
    troca de janela e solta o alternador no mesmo instante.
    """
    import keyboard

    time.sleep(0.03)
    if hotkey == "alt+tab":
        keyboard.press("alt")
        try:
            keyboard.press_and_release("tab")
            time.sleep(0.12)
        finally:
            keyboard.release("alt")
        return
    keyboard.send(hotkey)
