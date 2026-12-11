"""Interface Flet moderna (Glass/Gradient Dark UI) na paleta RatForge, com Perfis por App e Guia/Instalador."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import flet as ft

from gerenciador.actions import ACTIONS, record_shortcut
from gerenciador.active_window import friendly_app_name, get_app_icon_b64, list_selectable_apps
from gerenciador.config_store import AppConfig, AppProfile
from gerenciador.device_monitor import list_selectable_devices
from gerenciador.installer import is_system_installed, perform_system_install, perform_system_uninstall
from gerenciador.matching import split_identifier
from gerenciador.paths import icon_ico_file, icon_png_file

log = logging.getLogger(__name__)

# Paleta RatForge (Preto Profundo, Vermelho Crimson Elétrico, Branco e Cinza Metálico)
BG_TOP = "#16090D"
BG_MID = "#0B0C10"
BG_BOTTOM = "#070709"

CARD_BG = "#14161D"
CARD_BG_ALT = "#191B24"
INPUT_BG = "#0E1015"
BORDER_SUBTLE = "#262936"
BORDER_GLOW = "#5C1924"

RED_PRIMARY = "#EF233C"
RED_BRIGHT = "#FF334B"
RED_DARK = "#8D0801"
RED_SURFACE = "#2B0B12"

SILVER = "#E2E8F0"
TEXT_PRIMARY = "#F8FAFC"
TEXT_MUTED = "#94A3B8"
GREEN_ACTIVE = "#10B981"


def _glass_card(
    title: str,
    icon_name,
    children: list[ft.Control],
    trailing: ft.Control | None = None,
    glow: bool = False,
) -> ft.Container:
    header_items: list[ft.Control] = [
        ft.Container(
            content=ft.Icon(icon_name, size=16, color=RED_BRIGHT),
            bgcolor=RED_SURFACE,
            border_radius=8,
            padding=6,
        ),
        ft.Text(
            title.upper(),
            size=11,
            weight=ft.FontWeight.W_700,
            color=SILVER,
            style=ft.TextStyle(letter_spacing=1.1),
            expand=True,
        ),
    ]
    if trailing is not None:
        header_items.append(trailing)

    return ft.Container(
        content=ft.Column(
            [
                ft.Row(header_items, spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                *children,
            ],
            spacing=12,
        ),
        gradient=ft.LinearGradient(
            begin=ft.alignment.top_left,
            end=ft.alignment.bottom_right,
            colors=["#1D161B" if glow else "#181A22", "#101218"],
        ),
        border=ft.border.all(1, BORDER_GLOW if glow else BORDER_SUBTLE),
        border_radius=18,
        padding=16,
        shadow=ft.BoxShadow(
            spread_radius=0,
            blur_radius=22,
            color="#22EF233C" if glow else "#44000000",
            offset=ft.Offset(0, 6),
        ),
    )


def _build_shortcut_selector(
    page: ft.Page,
    label: str,
    badge_text: str,
    badge_bg: str,
    badge_border: str,
    initial_action: str,
    initial_custom: str,
    thread_tag: str,
    on_changed_callback=None,
):
    dropdown = ft.Dropdown(
        label=label,
        value=initial_action,
        options=[ft.dropdown.Option(action.id, action.label) for action in ACTIONS.values()],
        dense=True,
        expand=True,
        bgcolor=INPUT_BG,
        border_color=BORDER_SUBTLE,
        focused_border_color=RED_PRIMARY,
        border_radius=12,
        text_size=13,
        label_style=ft.TextStyle(color=TEXT_MUTED, size=12),
    )

    def _notify_change(_e=None) -> None:
        if on_changed_callback is not None:
            on_changed_callback()

    custom_field = ft.TextField(
        label="Combinação de teclas (ex: ctrl+shift+t, win+v, f5)",
        value=initial_custom,
        hint_text="Digite ou clique em Gravar",
        on_change=_notify_change,
        dense=True,
        expand=True,
        bgcolor=INPUT_BG,
        border_color=BORDER_SUBTLE,
        focused_border_color=RED_PRIMARY,
        border_radius=12,
        text_size=13,
        label_style=ft.TextStyle(color=TEXT_MUTED, size=12),
    )

    def on_record(_event) -> None:
        record_btn.text = "Teclando..."
        record_btn.disabled = True
        page.update()

        def _worker() -> None:
            captured = record_shortcut()
            if captured:
                custom_field.value = captured
                _notify_change()
            record_btn.text = "Gravar"
            record_btn.disabled = False
            page.update()

        threading.Thread(target=_worker, name=f"Record_{thread_tag}", daemon=True).start()

    record_btn = ft.OutlinedButton(
        "Gravar",
        icon=ft.Icons.FIBER_MANUAL_RECORD,
        on_click=on_record,
        style=ft.ButtonStyle(
            color=RED_BRIGHT,
            side=ft.BorderSide(1, RED_PRIMARY),
            shape=ft.RoundedRectangleBorder(radius=10),
        ),
    )

    custom_row = ft.Row(
        [custom_field, record_btn],
        spacing=8,
        visible=(initial_action == "custom"),
    )

    def on_change(_event) -> None:
        custom_row.visible = dropdown.value == "custom"
        _notify_change()
        page.update()

    dropdown.on_change = on_change

    badge = ft.Container(
        content=ft.Text(badge_text, size=11, weight=ft.FontWeight.W_700, color=TEXT_PRIMARY),
        bgcolor=badge_bg,
        border=ft.border.all(1, badge_border),
        border_radius=10,
        width=56,
        height=38,
        alignment=ft.alignment.center,
    )

    block = ft.Column(
        [
            ft.Row([badge, dropdown], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            custom_row,
        ],
        spacing=8,
    )
    return block, dropdown, custom_field, custom_row


def open_installer_and_guide_dialog(page: ft.Page, app, start_on_guide: bool = False) -> None:
    """Exibe a tela de Instalação seguida pelo Guia Interativo de Como Usar o RatForge."""
    logo_file = icon_png_file()

    def _responsive_option(chk: ft.Checkbox, text_str: str) -> ft.Container:
        def _toggle(_e) -> None:
            chk.value = not bool(chk.value)
            page.update()

        return ft.Container(
            content=ft.Row(
                [
                    chk,
                    ft.Text(
                        text_str,
                        size=12,
                        color=TEXT_PRIMARY,
                        weight=ft.FontWeight.W_500,
                        expand=True,
                    ),
                ],
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            bgcolor=INPUT_BG,
            border=ft.border.all(1, BORDER_SUBTLE),
            border_radius=12,
            padding=ft.padding.symmetric(horizontal=10, vertical=6),
            on_click=_toggle,
            ink=True,
        )

    chk_desktop = ft.Checkbox(value=True, active_color=RED_PRIMARY)
    chk_startmenu = ft.Checkbox(value=True, active_color=RED_PRIMARY)
    chk_autostart = ft.Checkbox(value=True, active_color=RED_PRIMARY)

    opt_desktop = _responsive_option(chk_desktop, "Criar atalho na Área de Trabalho (Desktop)")
    opt_startmenu = _responsive_option(chk_startmenu, "Adicionar ao Menu Iniciar do Windows")
    opt_autostart = _responsive_option(
        chk_autostart,
        "Iniciar automaticamente com o Windows (oculto na bandeja)",
    )
    install_status = ft.Text("", size=12, color=GREEN_ACTIVE)

    def _guide_step_item(num: str, title: str, desc: str, icon_name) -> ft.Container:
        return ft.Container(
            content=ft.Row(
                [
                    ft.Container(
                        content=ft.Icon(icon_name, color=RED_BRIGHT, size=20),
                        bgcolor=RED_SURFACE,
                        border=ft.border.all(1, BORDER_GLOW),
                        border_radius=12,
                        width=40,
                        height=40,
                        alignment=ft.alignment.center,
                    ),
                    ft.Column(
                        [
                            ft.Text(f"{num}. {title}", size=13, weight=ft.FontWeight.W_700, color=TEXT_PRIMARY),
                            ft.Text(desc, size=11, color=TEXT_MUTED),
                        ],
                        spacing=2,
                        expand=True,
                    ),
                ],
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.START,
            ),
            bgcolor=INPUT_BG,
            border=ft.border.all(1, BORDER_SUBTLE),
            border_radius=14,
            padding=12,
        )

    install_view = ft.Column(
        [
            ft.Row(
                [
                    ft.Image(src=str(logo_file), width=56, height=56, border_radius=14)
                    if logo_file.exists()
                    else ft.Icon(ft.Icons.MOUSE_ROUNDED, color=RED_BRIGHT, size=48),
                    ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.Text("Bem-vindo ao ", size=18, weight=ft.FontWeight.W_700, color=TEXT_PRIMARY),
                                    ft.Text("RatForge", size=18, weight=ft.FontWeight.W_800, color=RED_PRIMARY),
                                ],
                                spacing=0,
                            ),
                            ft.Text(
                                "Assistente de Instalação e Configuração Rápida",
                                size=12,
                                color=TEXT_MUTED,
                            ),
                        ],
                        spacing=2,
                        expand=True,
                    ),
                ],
                spacing=12,
            ),
            ft.Divider(height=1, color=BORDER_SUBTLE),
            ft.Text(
                "Escolha como deseja integrar o RatForge ao seu Windows:",
                size=12,
                color=SILVER,
                weight=ft.FontWeight.W_600,
            ),
            opt_desktop,
            opt_startmenu,
            opt_autostart,
            install_status,
        ],
        spacing=10,
        tight=True,
        visible=not start_on_guide,
    )

    guide_view = ft.Column(
        [
            ft.Row(
                [
                    ft.Icon(ft.Icons.AUTO_AWESOME_ROUNDED, color=RED_BRIGHT, size=22),
                    ft.Text("Guia Rápido — Como usar o RatForge", size=16, weight=ft.FontWeight.W_800, color=TEXT_PRIMARY),
                ],
                spacing=8,
            ),
            _guide_step_item(
                "1",
                "Escolha o seu Mouse",
                "No card 'Dispositivo Alvo', selecione seu mouse Bluetooth ou USB. A luz ficará VERDE (Conectado) automaticamente.",
                ft.Icons.MOUSE_ROUNDED,
            ),
            _guide_step_item(
                "2",
                "Identifique os Botões Laterais",
                "Clique em 'Testar Botões' e aperte os botões laterais do mouse para ver na tela qual é o X1 (Traseiro), X2 (Dianteiro) ou X1+X2 (Juntos).",
                ft.Icons.BOLT_ROUNDED,
            ),
            _guide_step_item(
                "3",
                "Atalho Geral + Atalhos por Aplicativo",
                "Configure o perfil 'Geral (Todos os Apps)' e clique em '+ App' para criar atalhos exclusivos quando estiver no Chrome, VS Code, Jogos, etc.",
                ft.Icons.APPS_ROUNDED,
            ),
            _guide_step_item(
                "4",
                "Sempre nos Ícones Ocultos (System Tray)",
                "Ao fechar a janela no 'X', o RatForge continua ativo em segundo plano no ícone do rato na bandeja do relógio. Se desconectar o mouse, ele desativa sozinho!",
                ft.Icons.VISIBILITY_OFF_ROUNDED,
            ),
        ],
        spacing=10,
        tight=True,
        visible=start_on_guide,
    )

    def run_install_and_show_guide(_e=None) -> None:
        action_btn.disabled = True
        action_btn.text = "Instalando..."
        page.update()

        def _worker() -> None:
            ok, msg = perform_system_install(
                bool(chk_desktop.value),
                bool(chk_startmenu.value),
                bool(chk_autostart.value),
            )
            app.config.start_with_windows = bool(chk_autostart.value)
            app.config.setup_completed = True
            app.save(app.config)
            install_status.value = msg
            install_view.visible = False
            guide_view.visible = True
            action_btn.disabled = False
            action_btn.text = "Começar a Usar o RatForge"
            action_btn.on_click = finish_guide
            page.update()

        threading.Thread(target=_worker, name="InstallerWizard", daemon=True).start()

    def finish_guide(_e=None) -> None:
        if not app.config.setup_completed:
            app.config.setup_completed = True
            app.save(app.config)
        page.close(dialog)

    action_btn = ft.FilledButton(
        "Começar a Usar o RatForge" if start_on_guide else "Instalar Agora e Ver Guia →",
        on_click=finish_guide if start_on_guide else run_install_and_show_guide,
        style=ft.ButtonStyle(
            bgcolor=RED_PRIMARY,
            color="#FFFFFF",
            text_style=ft.TextStyle(weight=ft.FontWeight.W_700, size=13),
            shape=ft.RoundedRectangleBorder(radius=12),
        ),
    )

    def open_installer_view(_e=None) -> None:
        install_view.visible = True
        guide_view.visible = False
        action_btn.text = "Instalar Agora e Ver Guia →"
        action_btn.on_click = run_install_and_show_guide
        skip_btn.text = "Pular para o Guia"
        skip_btn.on_click = lambda _ev: (
            setattr(install_view, "visible", False),
            setattr(guide_view, "visible", True),
            setattr(action_btn, "text", "Começar a Usar o RatForge"),
            setattr(action_btn, "on_click", finish_guide),
            page.update(),
        )
        page.update()

    skip_btn = ft.TextButton(
        "Ver Tela de Instalação" if start_on_guide else "Pular para o Guia",
        on_click=open_installer_view
        if start_on_guide
        else lambda _e: (
            setattr(install_view, "visible", False),
            setattr(guide_view, "visible", True),
            setattr(action_btn, "text", "Começar a Usar o RatForge"),
            setattr(action_btn, "on_click", finish_guide),
            page.update(),
        ),
        style=ft.ButtonStyle(color=TEXT_MUTED),
    )

    dialog = ft.AlertDialog(
        modal=True,
        bgcolor=CARD_BG,
        content=ft.Container(
            content=ft.Column([install_view, guide_view], tight=True),
            width=420,
        ),
        actions=[skip_btn, action_btn],
    )
    page.open(dialog)


def configure_page(page: ft.Page, app) -> None:
    page.title = "RatForge"
    ico = icon_ico_file()
    if ico.exists():
        page.window.icon = str(ico)
    page.window.width = 485
    page.window.height = 770
    page.window.min_width = 450
    page.window.min_height = 640
    page.window.resizable = True
    page.window.maximizable = False
    page.window.prevent_close = True
    page.window.skip_task_bar = True
    page.window.visible = False
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = BG_BOTTOM
    page.theme = ft.Theme(color_scheme_seed=RED_PRIMARY)
    page.padding = 0

    config = app.config
    selected_identifier = {"value": config.mouse_identifier}
    saved_devices_map: dict[str, str] = dict(config.saved_devices)
    if config.mouse_identifier and config.mouse_label:
        saved_devices_map.setdefault(config.mouse_identifier, config.mouse_label)

    # Estado de Perfis: "GLOBAL" + perfis por aplicativo (exe_name -> AppProfile)
    general_state = {
        "x1_action": config.x1_action,
        "x2_action": config.x2_action,
        "chord_action": config.chord_action,
        "x1_custom": config.x1_custom_hotkey,
        "x2_custom": config.x2_custom_hotkey,
        "chord_custom": config.chord_custom_hotkey,
    }
    app_profiles_map: dict[str, AppProfile] = {
        p.exe_name: AppProfile(
            app_name=p.app_name,
            exe_name=p.exe_name,
            x1_action=p.x1_action,
            x2_action=p.x2_action,
            chord_action=p.chord_action,
            x1_custom_hotkey=p.x1_custom_hotkey,
            x2_custom_hotkey=p.x2_custom_hotkey,
            chord_custom_hotkey=p.chord_custom_hotkey,
        )
        for p in config.app_profiles
    }
    active_profile_state = {"key": "GLOBAL", "loading": False}

    # --- Hero Header no estilo Smart Dashboard ---
    status_dot = ft.Container(
        width=10,
        height=10,
        border_radius=5,
        bgcolor=RED_PRIMARY,
        shadow=ft.BoxShadow(spread_radius=1, blur_radius=8, color=RED_PRIMARY),
    )
    status_badge_text = ft.Text("DESCONECTADO", size=10, weight=ft.FontWeight.W_700, color=TEXT_PRIMARY)
    status_subtitle = ft.Text(app.status_text, size=12, color=TEXT_MUTED)

    status_pill = ft.Container(
        content=ft.Row([status_dot, status_badge_text], spacing=7, tight=True),
        bgcolor="#2B0B12",
        border=ft.border.all(1, RED_PRIMARY),
        border_radius=20,
        padding=ft.padding.symmetric(horizontal=12, vertical=6),
    )

    guide_btn = ft.Container(
        content=ft.IconButton(
            icon=ft.Icons.HELP_OUTLINE_ROUNDED,
            icon_color=SILVER,
            icon_size=18,
            tooltip="Guia de Como Usar / Instalação",
            on_click=lambda _e: open_installer_and_guide_dialog(page, app, start_on_guide=True),
        ),
        bgcolor="#1E202B",
        border=ft.border.all(1, BORDER_SUBTLE),
        border_radius=12,
        width=36,
        height=36,
        alignment=ft.alignment.center,
    )

    logo_file = icon_png_file()
    logo_widget: ft.Control = (
        ft.Container(
            content=ft.Image(src=str(logo_file), width=48, height=48, border_radius=12, fit=ft.ImageFit.COVER),
            border=ft.border.all(1, BORDER_GLOW),
            border_radius=13,
            shadow=ft.BoxShadow(spread_radius=0, blur_radius=16, color="#55EF233C"),
        )
        if logo_file.exists()
        else ft.Container(
            content=ft.Icon(ft.Icons.MOUSE, color=RED_BRIGHT, size=28),
            bgcolor=RED_SURFACE,
            border_radius=12,
            padding=10,
        )
    )

    header = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        logo_widget,
                        ft.Column(
                            [
                                ft.Row(
                                    [
                                        ft.Text("RAT", size=20, weight=ft.FontWeight.W_800, color=TEXT_PRIMARY),
                                        ft.Text("FORGE", size=20, weight=ft.FontWeight.W_800, color=RED_PRIMARY),
                                    ],
                                    spacing=0,
                                ),
                                ft.Text("CONTROLE INTELIGENTE DE BOTÕES", size=10, color=TEXT_MUTED, style=ft.TextStyle(letter_spacing=1.0)),
                            ],
                            spacing=2,
                            expand=True,
                        ),
                        guide_btn,
                        status_pill,
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                status_subtitle,
            ],
            spacing=10,
        ),
        gradient=ft.LinearGradient(
            begin=ft.alignment.top_left,
            end=ft.alignment.bottom_right,
            colors=["#2A0C14", "#14151C"],
        ),
        border=ft.border.all(1, BORDER_GLOW),
        border_radius=18,
        padding=16,
        shadow=ft.BoxShadow(spread_radius=0, blur_radius=24, color="#33EF233C", offset=ft.Offset(0, 6)),
    )

    device_conn_dot = ft.Container(
        width=9,
        height=9,
        border_radius=5,
        bgcolor=RED_PRIMARY,
        shadow=ft.BoxShadow(spread_radius=1, blur_radius=6, color=RED_PRIMARY),
    )
    device_conn_text = ft.Text("Desconectado", size=11, weight=ft.FontWeight.W_700, color=RED_BRIGHT)
    device_conn_badge = ft.Container(
        content=ft.Row([device_conn_dot, device_conn_text], spacing=6, tight=True),
        bgcolor="#2B0B12",
        border=ft.border.all(1, RED_PRIMARY),
        border_radius=14,
        padding=ft.padding.symmetric(horizontal=10, vertical=4),
    )

    def update_status_ui(status_msg: str, is_active: bool) -> None:
        status_subtitle.value = status_msg
        is_connected = is_active or status_msg.startswith("Conectado:")
        if is_connected:
            status_dot.bgcolor = GREEN_ACTIVE
            status_dot.shadow = ft.BoxShadow(spread_radius=1, blur_radius=8, color=GREEN_ACTIVE)
            status_badge_text.value = "CONECTADO"
            status_pill.bgcolor = "#0B261C"
            status_pill.border = ft.border.all(1, GREEN_ACTIVE)

            device_conn_dot.bgcolor = GREEN_ACTIVE
            device_conn_dot.shadow = ft.BoxShadow(spread_radius=1, blur_radius=6, color=GREEN_ACTIVE)
            device_conn_text.value = "Conectado"
            device_conn_text.color = GREEN_ACTIVE
            device_conn_badge.bgcolor = "#0B261C"
            device_conn_badge.border = ft.border.all(1, GREEN_ACTIVE)
        else:
            status_dot.bgcolor = RED_PRIMARY
            status_dot.shadow = ft.BoxShadow(spread_radius=1, blur_radius=8, color=RED_PRIMARY)
            status_badge_text.value = "DESCONECTADO"
            status_pill.bgcolor = "#2B0B12"
            status_pill.border = ft.border.all(1, RED_PRIMARY)

            device_conn_dot.bgcolor = RED_PRIMARY
            device_conn_dot.shadow = ft.BoxShadow(spread_radius=1, blur_radius=6, color=RED_PRIMARY)
            device_conn_text.value = "Desconectado"
            device_conn_text.color = RED_BRIGHT
            device_conn_badge.bgcolor = "#2B0B12"
            device_conn_badge.border = ft.border.all(1, RED_PRIMARY)

    # --- Card 1: Dispositivo Alvo ---
    def _current_option_label(token: str) -> str:
        for opt in device_dropdown.options or []:
            if opt.key == token:
                return (opt.text or token).replace(" (Desconectado)", "")
        return saved_devices_map.get(token, token)

    def on_device_selected(_event) -> None:
        selected_token = (device_dropdown.value or "").strip()
        if selected_token:
            selected_identifier["value"] = selected_token
            saved_devices_map[selected_token] = _current_option_label(selected_token)
            page.update()

    device_dropdown = ft.Dropdown(
        label="Escolha o seu Mouse",
        hint_text="Carregando dispositivos...",
        options=[],
        on_change=on_device_selected,
        dense=True,
        expand=True,
        bgcolor=INPUT_BG,
        border_color=BORDER_SUBTLE,
        focused_border_color=RED_PRIMARY,
        border_radius=12,
        text_size=13,
        label_style=ft.TextStyle(color=TEXT_MUTED, size=12),
    )

    def refresh_devices(_event=None) -> None:
        device_dropdown.hint_text = "Buscando dispositivos..."
        page.update()
        threading.Thread(target=_load_devices_worker, name="DeviceDropdownLoader", daemon=True).start()

    def _load_devices_worker() -> None:
        try:
            items = list_selectable_devices(include_all=False)
            options = [ft.dropdown.Option(item.token, item.label) for item in items]
            present_keys = {item.token.casefold() for item in items}

            for saved_tok, saved_lbl in list(saved_devices_map.items()):
                if saved_tok.casefold() in present_keys:
                    continue
                alias_of_present = any(
                    saved_tok.casefold() in f"{it.token} | {it.device_id}".casefold() for it in items
                )
                if alias_of_present:
                    continue
                clean_lbl = saved_lbl.replace(" (Desconectado)", "")
                options.append(ft.dropdown.Option(saved_tok, clean_lbl))

            current_tokens = split_identifier(selected_identifier["value"] or "")
            matched_key = None
            for item in items:
                hay = f"{item.token} | {item.device_id}".casefold()
                if any(tok.casefold() in hay for tok in current_tokens):
                    matched_key = item.token
                    saved_devices_map[item.token] = item.label
                    break

            if not matched_key and current_tokens:
                for opt in options:
                    if any(opt.key.casefold() == t.casefold() for t in current_tokens):
                        matched_key = opt.key
                        break

            if not matched_key and options:
                matched_key = options[0].key

            device_dropdown.options = options
            device_dropdown.hint_text = (
                "Selecione o mouse na lista..." if options else "Nenhum mouse detectado (use o botão +)"
            )
            device_dropdown.value = matched_key
            selected_identifier["value"] = matched_key or ""
        except Exception:
            log.exception("Falha ao carregar lista suspensa de dispositivos")
            device_dropdown.hint_text = "Erro ao consultar dispositivos"
        try:
            page.update()
        except Exception:
            pass

    def remove_selected_device(_event=None) -> None:
        target = (device_dropdown.value or selected_identifier["value"] or "").strip()
        if not target:
            _snack(page, "Nenhum dispositivo selecionado para remover.")
            return

        for k in list(saved_devices_map.keys()):
            if k.casefold() == target.casefold():
                saved_devices_map.pop(k, None)

        remaining = [o for o in (device_dropdown.options or []) if o.key.casefold() != target.casefold()]
        device_dropdown.options = remaining
        next_val = remaining[0].key if remaining else ""
        device_dropdown.value = next_val or None
        selected_identifier["value"] = next_val

        _sync_current_profile_from_ui()
        updated = _build_app_config_for_save()
        app.save(updated)
        page.update()
        _snack(page, "Dispositivo removido da lista.")

    def open_add_device_dialog(_event=None) -> None:
        other_dropdown = ft.Dropdown(
            label="Dispositivo conectado",
            hint_text="Buscando dispositivos...",
            options=[],
            dense=True,
            expand=True,
            bgcolor=INPUT_BG,
            border_color=BORDER_SUBTLE,
            focused_border_color=RED_PRIMARY,
            border_radius=12,
            text_size=13,
            label_style=ft.TextStyle(color=TEXT_MUTED, size=12),
        )

        def close_dlg(_e=None) -> None:
            page.close(dialog)

        def confirm_add(_e=None) -> None:
            chosen_tok = (other_dropdown.value or "").strip()
            if not chosen_tok:
                _snack(page, "Selecione um dispositivo na lista primeiro.")
                return
            chosen_label = chosen_tok
            for opt in other_dropdown.options or []:
                if opt.key == chosen_tok:
                    chosen_label = opt.text or chosen_tok
                    break

            saved_devices_map[chosen_tok] = chosen_label
            existing_opts = list(device_dropdown.options or [])
            if all(o.key.casefold() != chosen_tok.casefold() for o in existing_opts):
                existing_opts.insert(0, ft.dropdown.Option(chosen_tok, chosen_label))
                device_dropdown.options = existing_opts
            device_dropdown.value = chosen_tok
            selected_identifier["value"] = chosen_tok
            page.close(dialog)
            page.update()
            _snack(page, f"'{chosen_label}' adicionado! Clique em Salvar e Aplicar.")

        dialog = ft.AlertDialog(
            modal=True,
            bgcolor=CARD_BG,
            title=ft.Row(
                [
                    ft.Icon(ft.Icons.ADD_CIRCLE_OUTLINE_ROUNDED, color=RED_BRIGHT, size=20),
                    ft.Text("Adicionar Dispositivo", size=16, weight=ft.FontWeight.W_700, color=TEXT_PRIMARY),
                ],
                spacing=8,
            ),
            content=ft.Container(
                content=ft.Column(
                    [
                        ft.Text(
                            "Selecione o dispositivo USB ou Bluetooth que deseja adicionar à lista de mouses:",
                            size=12,
                            color=TEXT_MUTED,
                        ),
                        ft.Row([other_dropdown]),
                    ],
                    spacing=14,
                    tight=True,
                ),
                width=360,
                padding=ft.padding.only(top=4),
            ),
            actions=[
                ft.TextButton("Cancelar", on_click=close_dlg, style=ft.ButtonStyle(color=TEXT_MUTED)),
                ft.FilledButton(
                    "Adicionar à Lista",
                    on_click=confirm_add,
                    style=ft.ButtonStyle(bgcolor=RED_PRIMARY, color="#FFFFFF"),
                ),
            ],
        )
        page.open(dialog)

        def _fill_other() -> None:
            try:
                all_items = list_selectable_devices(include_all=True)
                other_dropdown.options = [ft.dropdown.Option(i.token, i.label) for i in all_items]
                other_dropdown.hint_text = (
                    "Selecione o dispositivo..." if all_items else "Nenhum outro dispositivo encontrado"
                )
            except Exception:
                other_dropdown.hint_text = "Erro ao listar dispositivos"
            try:
                page.update()
            except Exception:
                pass

        threading.Thread(target=_fill_other, name="LoadAllDevicesDialog", daemon=True).start()

    add_manual_btn = ft.Container(
        content=ft.IconButton(
            icon=ft.Icons.ADD_ROUNDED,
            icon_color=RED_BRIGHT,
            icon_size=20,
            tooltip="Adicionar outro dispositivo conectado à lista",
            on_click=open_add_device_dialog,
        ),
        bgcolor=INPUT_BG,
        border=ft.border.all(1, BORDER_GLOW),
        border_radius=12,
        width=42,
        height=42,
        alignment=ft.alignment.center,
    )

    remove_device_btn = ft.Container(
        content=ft.IconButton(
            icon=ft.Icons.DELETE_OUTLINE_ROUNDED,
            icon_color=SILVER,
            icon_size=19,
            tooltip="Remover o dispositivo selecionado da lista",
            on_click=remove_selected_device,
        ),
        bgcolor=INPUT_BG,
        border=ft.border.all(1, BORDER_SUBTLE),
        border_radius=12,
        width=42,
        height=42,
        alignment=ft.alignment.center,
    )

    refresh_btn = ft.Container(
        content=ft.IconButton(
            icon=ft.Icons.REFRESH_ROUNDED,
            icon_color=SILVER,
            icon_size=19,
            tooltip="Atualizar lista de mouses",
            on_click=refresh_devices,
        ),
        bgcolor=INPUT_BG,
        border=ft.border.all(1, BORDER_SUBTLE),
        border_radius=12,
        width=42,
        height=42,
        alignment=ft.alignment.center,
    )

    device_card = _glass_card(
        "Dispositivo Alvo",
        ft.Icons.MOUSE_ROUNDED,
        [
            ft.Row(
                [device_dropdown, add_manual_btn, remove_device_btn, refresh_btn],
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        ],
        trailing=device_conn_badge,
    )

    # --- Card 2: Sensor de Botões ---
    identifying_state = {"active": False, "reset_timer": None}

    def _make_tile(icon_name, title: str, subtitle: str) -> tuple[ft.Container, ft.Icon]:
        tile_icon = ft.Icon(icon_name, size=20, color=TEXT_MUTED)
        tile = ft.Container(
            content=ft.Column(
                [
                    tile_icon,
                    ft.Text(title, size=13, weight=ft.FontWeight.W_700, color=TEXT_PRIMARY),
                    ft.Text(subtitle, size=10, color=TEXT_MUTED),
                ],
                spacing=4,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            gradient=ft.LinearGradient(
                begin=ft.alignment.top_left,
                end=ft.alignment.bottom_right,
                colors=["#181B24", "#101218"],
            ),
            border=ft.border.all(1, BORDER_SUBTLE),
            border_radius=16,
            padding=ft.padding.symmetric(horizontal=10, vertical=12),
            expand=True,
        )
        return tile, tile_icon

    pill_x1, icon_x1 = _make_tile(ft.Icons.ARROW_BACK_ROUNDED, "X1", "Traseiro")
    pill_x2, icon_x2 = _make_tile(ft.Icons.ARROW_FORWARD_ROUNDED, "X2", "Dianteiro")
    pill_chord, icon_chord = _make_tile(ft.Icons.BOLT_ROUNDED, "X1 + X2", "Simultâneo")

    detector_feedback = ft.Text(
        "Pressione qualquer botão lateral do mouse para iluminar o card correspondente.",
        size=11,
        color=TEXT_MUTED,
    )

    def _reset_pills() -> None:
        for pill, ic in ((pill_x1, icon_x1), (pill_x2, icon_x2), (pill_chord, icon_chord)):
            pill.gradient = ft.LinearGradient(
                begin=ft.alignment.top_left,
                end=ft.alignment.bottom_right,
                colors=["#181B24", "#101218"],
            )
            pill.border = ft.border.all(1, BORDER_SUBTLE)
            pill.shadow = None
            ic.color = TEXT_MUTED
        try:
            page.update()
        except Exception:
            pass

    def _highlight_tile(pill: ft.Container, ic: ft.Icon, msg: str) -> None:
        pill.gradient = ft.LinearGradient(
            begin=ft.alignment.top_left,
            end=ft.alignment.bottom_right,
            colors=[RED_PRIMARY, RED_DARK],
        )
        pill.border = ft.border.all(1, "#FF758F")
        pill.shadow = ft.BoxShadow(spread_radius=1, blur_radius=18, color="#66EF233C")
        ic.color = "#FFFFFF"
        detector_feedback.value = msg
        detector_feedback.color = RED_BRIGHT

    def on_button_detected(key: str) -> None:
        timer = identifying_state.get("reset_timer")
        if timer is not None:
            timer.cancel()

        _reset_pills()
        if key == "x1":
            _highlight_tile(pill_x1, icon_x1, "⚡ Botão Lateral Traseiro (X1 / Botão 4) pressionado!")
        elif key == "x2":
            _highlight_tile(pill_x2, icon_x2, "⚡ Botão Lateral Dianteiro (X2 / Botão 5) pressionado!")
        elif key == "chord":
            _highlight_tile(pill_chord, icon_chord, "⚡ Combo X1 + X2 pressionados juntos!")

        try:
            page.update()
        except Exception:
            pass

        new_timer = threading.Timer(1.5, _reset_pills)
        new_timer.daemon = True
        identifying_state["reset_timer"] = new_timer
        new_timer.start()

    def toggle_identify(_event=None) -> None:
        active = not identifying_state["active"]
        identifying_state["active"] = active
        app.set_identifying(active)
        if active:
            identify_btn.text = "Parar Teste"
            identify_btn.icon = ft.Icons.STOP_ROUNDED
            identify_btn.style = ft.ButtonStyle(
                color="#FFFFFF",
                bgcolor=RED_PRIMARY,
                shape=ft.RoundedRectangleBorder(radius=20),
            )
            detector_feedback.value = (
                "Modo Teste ativo: aperte X1, X2 ou os dois juntos (atalhos pausados durante o teste)."
            )
            detector_feedback.color = RED_BRIGHT
        else:
            identify_btn.text = "Testar Botões"
            identify_btn.icon = ft.Icons.RADAR_ROUNDED
            identify_btn.style = ft.ButtonStyle(
                color=SILVER,
                bgcolor="#1E202B",
                side=ft.BorderSide(1, BORDER_SUBTLE),
                shape=ft.RoundedRectangleBorder(radius=20),
            )
            detector_feedback.value = "Teste concluído. Seus atalhos já estão ativos novamente."
            detector_feedback.color = TEXT_MUTED
            _reset_pills()
        page.update()

    identify_btn = ft.OutlinedButton(
        "Testar Botões",
        icon=ft.Icons.RADAR_ROUNDED,
        on_click=toggle_identify,
        height=32,
        style=ft.ButtonStyle(
            color=SILVER,
            bgcolor="#1E202B",
            side=ft.BorderSide(1, BORDER_SUBTLE),
            shape=ft.RoundedRectangleBorder(radius=20),
            text_style=ft.TextStyle(size=12, weight=ft.FontWeight.W_600),
        ),
    )

    detector_card = _glass_card(
        "Sensor de Botões",
        ft.Icons.BOLT_ROUNDED,
        [
            ft.Row([pill_x1, pill_x2, pill_chord], spacing=10),
            detector_feedback,
        ],
        trailing=identify_btn,
    )

    # --- Card 3: Ações e Atalhos (Geral + Perfis por Aplicativo) ---
    def _sync_current_profile_from_ui() -> None:
        if active_profile_state["loading"]:
            return
        cur_key = active_profile_state["key"]
        if cur_key == "GLOBAL":
            general_state["x1_action"] = x1_dropdown.value or "disabled"
            general_state["x2_action"] = x2_dropdown.value or "disabled"
            general_state["chord_action"] = chord_dropdown.value or "disabled"
            general_state["x1_custom"] = x1_custom_field.value or ""
            general_state["x2_custom"] = x2_custom_field.value or ""
            general_state["chord_custom"] = chord_custom_field.value or ""
        elif cur_key in app_profiles_map:
            prof = app_profiles_map[cur_key]
            app_profiles_map[cur_key] = AppProfile(
                app_name=prof.app_name,
                exe_name=prof.exe_name,
                x1_action=x1_dropdown.value or "disabled",
                x2_action=x2_dropdown.value or "disabled",
                chord_action=chord_dropdown.value or "disabled",
                x1_custom_hotkey=x1_custom_field.value or "",
                x2_custom_hotkey=x2_custom_field.value or "",
                chord_custom_hotkey=chord_custom_field.value or "",
            )

    def _load_profile_into_ui(profile_key: str) -> None:
        active_profile_state["loading"] = True
        try:
            active_profile_state["key"] = profile_key
            if profile_key == "GLOBAL" or profile_key not in app_profiles_map:
                active_profile_state["key"] = "GLOBAL"
                x1_dropdown.value = general_state["x1_action"]
                x2_dropdown.value = general_state["x2_action"]
                chord_dropdown.value = general_state["chord_action"]
                x1_custom_field.value = general_state["x1_custom"]
                x2_custom_field.value = general_state["x2_custom"]
                chord_custom_field.value = general_state["chord_custom"]
                profile_hint.value = "Perfil Geral: funciona em todo o Windows quando nenhum app específico está em foco."
            else:
                prof = app_profiles_map[profile_key]
                x1_dropdown.value = prof.x1_action
                x2_dropdown.value = prof.x2_action
                chord_dropdown.value = prof.chord_action
                x1_custom_field.value = prof.x1_custom_hotkey
                x2_custom_field.value = prof.x2_custom_hotkey
                chord_custom_field.value = prof.chord_custom_hotkey
                profile_hint.value = (
                    f"Perfil exclusivo para {prof.app_name}: botões deixados em 'Desativado' continuam usando o atalho Geral."
                )

            x1_custom_row.visible = x1_dropdown.value == "custom"
            x2_custom_row.visible = x2_dropdown.value == "custom"
            chord_custom_row.visible = chord_dropdown.value == "custom"
            remove_profile_btn.visible = active_profile_state["key"] != "GLOBAL"
        finally:
            active_profile_state["loading"] = False

    def _rebuild_profile_options() -> None:
        opts = [
            ft.dropdown.Option(
                key="GLOBAL",
                text="Geral (Todos os Aplicativos)",
                leading_icon=ft.Icon(ft.Icons.PUBLIC_ROUNDED, size=18, color=RED_BRIGHT),
            )
        ]
        for exe_key, prof in app_profiles_map.items():
            b64 = get_app_icon_b64(exe_key)
            lead = (
                ft.Image(src_base64=b64, width=20, height=20, fit=ft.ImageFit.CONTAIN)
                if b64
                else ft.Icon(ft.Icons.APPS_ROUNDED, size=18, color=SILVER)
            )
            opts.append(
                ft.dropdown.Option(
                    key=exe_key,
                    text=prof.app_name,
                    leading_icon=lead,
                )
            )
        profile_dropdown.options = opts
        profile_dropdown.value = active_profile_state["key"]

    def on_profile_change(_e) -> None:
        new_key = profile_dropdown.value or "GLOBAL"
        _load_profile_into_ui(new_key)
        page.update()

    profile_dropdown = ft.Dropdown(
        label="Perfil de Atalhos (Geral ou por Aplicativo)",
        value="GLOBAL",
        options=[],
        on_change=on_profile_change,
        dense=True,
        expand=True,
        bgcolor=INPUT_BG,
        border_color=BORDER_GLOW,
        focused_border_color=RED_PRIMARY,
        border_radius=12,
        text_size=13,
        label_style=ft.TextStyle(color=SILVER, size=12),
    )

    profile_hint = ft.Text(
        "Perfil Geral: funciona em todo o Windows quando nenhum app específico está em foco.",
        size=11,
        color=TEXT_MUTED,
    )

    def open_add_app_profile_dialog(_e=None) -> None:
        app_selector = ft.Dropdown(
            label="Aplicativo instalado no seu notebook",
            hint_text="Carregando aplicativos instalados...",
            options=[],
            dense=True,
            expand=True,
            bgcolor=INPUT_BG,
            border_color=BORDER_SUBTLE,
            focused_border_color=RED_PRIMARY,
            border_radius=12,
            text_size=13,
            label_style=ft.TextStyle(color=TEXT_MUTED, size=12),
        )

        def close_app_dlg(_ev=None) -> None:
            page.close(app_dlg)

        def confirm_add_app(_ev=None) -> None:
            chosen_exe = (app_selector.value or "").strip().lower()
            if not chosen_exe:
                _snack(page, "Selecione um aplicativo na lista primeiro.")
                return
            chosen_name = friendly_app_name(chosen_exe)
            for opt in app_selector.options or []:
                if opt.key == chosen_exe and opt.text:
                    chosen_name = opt.text.replace("🟢 ", "")
                    break

            _sync_current_profile_from_ui()
            if chosen_exe not in app_profiles_map:
                app_profiles_map[chosen_exe] = AppProfile(
                    app_name=chosen_name,
                    exe_name=chosen_exe,
                    x1_action=general_state["x1_action"],
                    x2_action=general_state["x2_action"],
                    chord_action=general_state["chord_action"],
                    x1_custom_hotkey=general_state["x1_custom"],
                    x2_custom_hotkey=general_state["x2_custom"],
                    chord_custom_hotkey=general_state["chord_custom"],
                )
            _rebuild_profile_options()
            _load_profile_into_ui(chosen_exe)
            profile_dropdown.value = chosen_exe
            page.close(app_dlg)
            page.update()
            _snack(page, f"Perfil para '{chosen_name}' criado! Configure os atalhos abaixo e clique em Salvar.")

        app_dlg = ft.AlertDialog(
            modal=True,
            bgcolor=CARD_BG,
            title=ft.Row(
                [
                    ft.Icon(ft.Icons.APPS_ROUNDED, color=RED_BRIGHT, size=20),
                    ft.Text("Atalhos por Aplicativo", size=16, weight=ft.FontWeight.W_700, color=TEXT_PRIMARY),
                ],
                spacing=8,
            ),
            content=ft.Container(
                content=ft.Column(
                    [
                        ft.Text(
                            "Escolha um dos aplicativos instalados no seu notebook para configurar atalhos exclusivos (os marcados com 🟢 estão abertos agora):",
                            size=12,
                            color=TEXT_MUTED,
                        ),
                        ft.Row([app_selector]),
                    ],
                    spacing=14,
                    tight=True,
                ),
                width=360,
                padding=ft.padding.only(top=4),
            ),
            actions=[
                ft.TextButton("Cancelar", on_click=close_app_dlg, style=ft.ButtonStyle(color=TEXT_MUTED)),
                ft.FilledButton(
                    "Criar Perfil do App",
                    on_click=confirm_add_app,
                    style=ft.ButtonStyle(bgcolor=RED_PRIMARY, color="#FFFFFF"),
                ),
            ],
        )
        page.open(app_dlg)

        def _fill_apps() -> None:
            try:
                entries = list_selectable_apps()
                options_list = []
                for entry in entries:
                    icon_ctrl = (
                        ft.Image(src_base64=entry.icon_b64, width=22, height=22, fit=ft.ImageFit.CONTAIN)
                        if entry.icon_b64
                        else ft.Icon(ft.Icons.APPS_ROUNDED, size=20, color=SILVER)
                    )
                    status_dot_ctrl = (
                        ft.Container(
                            width=8,
                            height=8,
                            border_radius=4,
                            bgcolor=GREEN_ACTIVE,
                            shadow=ft.BoxShadow(spread_radius=1, blur_radius=4, color=GREEN_ACTIVE),
                        )
                        if entry.is_running
                        else None
                    )
                    options_list.append(
                        ft.dropdown.Option(
                            key=entry.exe_name,
                            text=entry.display_name,
                            leading_icon=icon_ctrl,
                            trailing_icon=status_dot_ctrl,
                        )
                    )
                app_selector.options = options_list
                app_selector.hint_text = "Selecione o aplicativo..."
            except Exception:
                log.exception("Falha ao carregar lista de aplicativos com ícones")
                app_selector.hint_text = "Erro ao listar aplicativos"
            try:
                page.update()
            except Exception:
                pass

        threading.Thread(target=_fill_apps, name="LoadSelectableApps", daemon=True).start()

    def remove_current_app_profile(_e=None) -> None:
        cur_key = active_profile_state["key"]
        if cur_key == "GLOBAL" or cur_key not in app_profiles_map:
            return
        removed = app_profiles_map.pop(cur_key)
        _rebuild_profile_options()
        _load_profile_into_ui("GLOBAL")
        profile_dropdown.value = "GLOBAL"
        updated = _build_app_config_for_save()
        app.save(updated)
        page.update()
        _snack(page, f"Perfil de '{removed.app_name}' removido. Voltando ao perfil Geral.")

    add_profile_btn = ft.Container(
        content=ft.IconButton(
            icon=ft.Icons.ADD_ROUNDED,
            icon_color=RED_BRIGHT,
            icon_size=20,
            tooltip="Adicionar perfil de atalhos para um Aplicativo específico",
            on_click=open_add_app_profile_dialog,
        ),
        bgcolor=INPUT_BG,
        border=ft.border.all(1, BORDER_GLOW),
        border_radius=12,
        width=42,
        height=42,
        alignment=ft.alignment.center,
    )

    remove_profile_btn = ft.Container(
        content=ft.IconButton(
            icon=ft.Icons.DELETE_OUTLINE_ROUNDED,
            icon_color=SILVER,
            icon_size=19,
            tooltip="Excluir perfil deste aplicativo",
            on_click=remove_current_app_profile,
        ),
        bgcolor=INPUT_BG,
        border=ft.border.all(1, BORDER_SUBTLE),
        border_radius=12,
        width=42,
        height=42,
        alignment=ft.alignment.center,
        visible=False,
    )

    x1_block, x1_dropdown, x1_custom_field, x1_custom_row = _build_shortcut_selector(
        page=page,
        label="Botão Lateral Traseiro (X1)",
        badge_text="X1",
        badge_bg=RED_SURFACE,
        badge_border=RED_PRIMARY,
        initial_action=config.x1_action,
        initial_custom=config.x1_custom_hotkey,
        thread_tag="X1",
        on_changed_callback=_sync_current_profile_from_ui,
    )

    x2_block, x2_dropdown, x2_custom_field, x2_custom_row = _build_shortcut_selector(
        page=page,
        label="Botão Lateral Dianteiro (X2)",
        badge_text="X2",
        badge_bg="#1E222D",
        badge_border="#475569",
        initial_action=config.x2_action,
        initial_custom=config.x2_custom_hotkey,
        thread_tag="X2",
        on_changed_callback=_sync_current_profile_from_ui,
    )

    chord_block, chord_dropdown, chord_custom_field, chord_custom_row = _build_shortcut_selector(
        page=page,
        label="Pressionar X1 + X2 Juntos (3º Atalho)",
        badge_text="X1+X2",
        badge_bg="#3B0A14",
        badge_border=RED_BRIGHT,
        initial_action=config.chord_action,
        initial_custom=config.chord_custom_hotkey,
        thread_tag="CHORD",
        on_changed_callback=_sync_current_profile_from_ui,
    )

    _rebuild_profile_options()

    def swap_x1_x2(_event) -> None:
        x1_dropdown.value, x2_dropdown.value = x2_dropdown.value, x1_dropdown.value
        x1_custom_field.value, x2_custom_field.value = x2_custom_field.value, x1_custom_field.value
        x1_dropdown.on_change(None)
        x2_dropdown.on_change(None)
        _sync_current_profile_from_ui()
        _snack(page, "Ações de X1 e X2 invertidas neste perfil. Clique em Salvar e Aplicar.")

    swap_btn = ft.TextButton(
        "Inverter X1 ⇄ X2",
        icon=ft.Icons.SWAP_HORIZ_ROUNDED,
        on_click=swap_x1_x2,
        style=ft.ButtonStyle(
            color=SILVER,
            text_style=ft.TextStyle(size=12, weight=ft.FontWeight.W_600),
        ),
    )

    shortcuts_card = _glass_card(
        "Ações e Atalhos (Geral e por App)",
        ft.Icons.TUNE_ROUNDED,
        [
            ft.Row(
                [profile_dropdown, add_profile_btn, remove_profile_btn],
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            profile_hint,
            ft.Divider(height=1, color=BORDER_SUBTLE),
            x1_block,
            x2_block,
            ft.Divider(height=1, color=BORDER_SUBTLE),
            chord_block,
        ],
        trailing=swap_btn,
    )

    # --- Rodapé: Switch + Botão Salvar com Gradiente Vermelho RatForge ---
    autostart = ft.Switch(
        value=config.start_with_windows,
        active_color=RED_PRIMARY,
        active_track_color=RED_SURFACE,
    )
    autostart_row = ft.Row(
        [
            autostart,
            ft.Text(
                "Iniciar com o Windows (oculto na bandeja)",
                size=12,
                color=SILVER,
                expand=True,
            ),
        ],
        spacing=8,
        expand=True,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    def _build_app_config_for_save() -> AppConfig:
        chosen = (device_dropdown.value or selected_identifier["value"] or "").strip()
        selected_identifier["value"] = chosen
        chosen_lbl = _current_option_label(chosen) if chosen else ""
        if chosen and chosen_lbl:
            saved_devices_map[chosen] = chosen_lbl

        return AppConfig(
            mouse_identifier=chosen,
            mouse_label=chosen_lbl,
            saved_devices=saved_devices_map,
            x1_action=general_state["x1_action"],
            x2_action=general_state["x2_action"],
            chord_action=general_state["chord_action"],
            x1_custom_hotkey=general_state["x1_custom"],
            x2_custom_hotkey=general_state["x2_custom"],
            chord_custom_hotkey=general_state["chord_custom"],
            app_profiles=list(app_profiles_map.values()),
            start_with_windows=bool(autostart.value),
            setup_completed=True,
        )

    def save(_event) -> None:
        if identifying_state["active"]:
            toggle_identify()

        _sync_current_profile_from_ui()
        updated = _build_app_config_for_save()
        message = app.save(updated)
        _snack(page, message)

    save_button_container = ft.Container(
        content=ft.Row(
            [
                ft.Icon(ft.Icons.BOLT_ROUNDED, color="#FFFFFF", size=20),
                ft.Text(
                    "SALVAR E APLICAR",
                    size=13,
                    weight=ft.FontWeight.W_800,
                    color="#FFFFFF",
                    style=ft.TextStyle(letter_spacing=1.1),
                ),
            ],
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=8,
        ),
        gradient=ft.LinearGradient(
            begin=ft.alignment.center_left,
            end=ft.alignment.center_right,
            colors=[RED_PRIMARY, "#B80C24"],
        ),
        border=ft.border.all(1, "#FF6B7B"),
        border_radius=14,
        height=46,
        ink=True,
        on_click=save,
        shadow=ft.BoxShadow(
            spread_radius=0,
            blur_radius=20,
            color="#55EF233C",
            offset=ft.Offset(0, 4),
        ),
    )

    def open_uninstall_confirm(_e=None) -> None:
        threading.Thread(target=perform_system_uninstall, name="UninstallFromUI", daemon=True).start()

    uninstall_btn = ft.TextButton(
        "Desinstalar",
        icon=ft.Icons.DELETE_FOREVER_ROUNDED,
        on_click=open_uninstall_confirm,
        tooltip="Desinstalar o RatForge do computador",
        style=ft.ButtonStyle(
            color=TEXT_MUTED,
            text_style=ft.TextStyle(size=12, weight=ft.FontWeight.W_600),
        ),
    )

    footer_card = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [autostart_row, uninstall_btn],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                save_button_container,
            ],
            spacing=12,
        ),
        gradient=ft.LinearGradient(
            begin=ft.alignment.top_left,
            end=ft.alignment.bottom_right,
            colors=["#181A22", "#101218"],
        ),
        border=ft.border.all(1, BORDER_SUBTLE),
        border_radius=18,
        padding=16,
    )

    def on_window_event(event) -> None:
        if event.data == "close":
            if identifying_state["active"]:
                identifying_state["active"] = False
                app.set_identifying(False)
            _hide_on_close(page, app, event)

    page.window.on_event = on_window_event

    main_background = ft.Container(
        content=ft.Column(
            [
                header,
                device_card,
                detector_card,
                shortcuts_card,
                footer_card,
            ],
            spacing=12,
            scroll=ft.ScrollMode.AUTO,
        ),
        expand=True,
        padding=18,
        gradient=ft.RadialGradient(
            center=ft.Alignment(-0.6, -0.8),
            radius=1.6,
            colors=[BG_TOP, BG_MID, BG_BOTTOM],
        ),
    )

    page.add(main_background)
    page.update()
    app.bind_ui(
        page=page,
        status_label=status_subtitle,
        refresh_devices=refresh_devices,
        on_button_detected=on_button_detected,
        on_status_changed=update_status_ui,
    )
    refresh_devices()

    # Se ainda não está instalado no sistema (ou após desinstalar), abre a tela de Instalação + Guia automaticamente!
    if not config.setup_completed or not is_system_installed():
        show_window(page)
        open_installer_and_guide_dialog(page, app, start_on_guide=False)


def show_window(page: ft.Page, refresh_callback=None) -> None:
    if refresh_callback is not None:
        try:
            refresh_callback()
        except Exception:
            pass
    page.window.skip_task_bar = False
    page.window.visible = True
    page.update()
    page.window.to_front()
    page.update()


def _hide_on_close(page: ft.Page, app, event) -> None:
    if event.data != "close":
        return
    if app.shutting_down:
        if not app._exit_requested:
            app._exit_requested = True
            page.window.prevent_close = False
            page.window.destroy()
        return
    page.window.visible = False
    page.window.skip_task_bar = True
    page.update()


def _snack(page: ft.Page, message: str) -> None:
    snack = ft.SnackBar(ft.Text(message))
    page.open(snack)
