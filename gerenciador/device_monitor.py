"""Monitoramento ultrarrápido de dispositivos via CfgMgr32 + eventos WMI."""

from __future__ import annotations

import ctypes
import logging
import re
import threading
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass

from gerenciador.matching import DeviceInfo, MatchResult, classify_tokens, match_devices

log = logging.getLogger(__name__)

_wmi_lock = threading.Lock()
_cfgmgr32 = ctypes.WinDLL("CfgMgr32", use_last_error=True)

CM_GETIDLIST_FILTER_PRESENT = 0x00000100
CR_SUCCESS = 0x00000000
CM_DRP_DEVICEDESC = 0x00000001
CM_DRP_CLASS = 0x00000008
CM_DRP_FRIENDLYNAME = 0x0000000D

_LIST_CLASSES = {"Mouse", "HIDClass", "Bluetooth"}

_RE_VID_PID = re.compile(
    r"(VID_[0-9A-F]{4}&PID_[0-9A-F]{4}|VID&[0-9A-F]{6}_PID&[0-9A-F]{4}|DEV_[0-9A-F]{12}|[A-Z0-9]{4}[0-9A-F]{4}&COL\d+)",
    re.IGNORECASE,
)
_RE_MAC12 = re.compile(r"(?:DEV_|_)([0-9A-F]{12})(?:\\|&|$)", re.IGNORECASE)

_GENERIC_DEVICE_NAMES = {
    "mouse compatível com hid",
    "dispositivo hid i2c",
    "dispositivo definido pelo fornecedor compatível com hid",
    "dispositivo hid compatível com gatt bluetooth de baixa energia",
    "hid-compliant consumer control device",
}

_NOISE_PREFIXES = (
    "serviço ",
    "perfil de ",
    "enumerador ",
    "bluetooth device (rfcomm",
    "mediatek bluetooth",
    "intel(r) wireless bluetooth",
    "realtek bluetooth",
    "microsoft input configuration",
    "controles de rádio",
    "acer airplane",
    "xbox synthetic",
)

_WQL_PRESENT = """
SELECT Name, DeviceID, PNPDeviceID, Status, ConfigManagerErrorCode, PNPClass
FROM Win32_PnPEntity
WHERE ConfigManagerErrorCode = 0
"""


@dataclass(frozen=True)
class SelectableDevice:
    token: str
    label: str
    device_id: str
    pnp_class: str


def _read_devnode_str(devinst: wintypes.DWORD, prop: int) -> str:
    reg_type = wintypes.ULONG(0)
    buf_len = wintypes.ULONG(512)
    buf = (wintypes.WCHAR * 512)()
    res = _cfgmgr32.CM_Get_DevNode_Registry_PropertyW(
        devinst,
        prop,
        ctypes.byref(reg_type),
        buf,
        ctypes.byref(buf_len),
        0,
    )
    if res == CR_SUCCESS and buf.value:
        return buf.value.strip()
    return ""


def _fast_present_devices() -> list[DeviceInfo]:
    """Consulta nativa Win32 (CfgMgr32) em ~1 a 15ms, sem lentidão de WMI no boot."""
    size = wintypes.ULONG(0)
    res = _cfgmgr32.CM_Get_Device_ID_List_SizeW(
        ctypes.byref(size),
        None,
        CM_GETIDLIST_FILTER_PRESENT,
    )
    if res != CR_SUCCESS or size.value <= 1:
        return []

    buf = (wintypes.WCHAR * size.value)()
    res = _cfgmgr32.CM_Get_Device_ID_ListW(
        None,
        buf,
        size.value,
        CM_GETIDLIST_FILTER_PRESENT,
    )
    if res != CR_SUCCESS:
        return []

    raw_ids = ctypes.wstring_at(buf, size.value).split("\x00")
    devices: list[DeviceInfo] = []
    devinst = wintypes.DWORD(0)

    for device_id in raw_ids:
        if not device_id:
            continue
        name = ""
        pnp_class = ""
        if _cfgmgr32.CM_Locate_DevNodeW(ctypes.byref(devinst), device_id, 0) == CR_SUCCESS:
            pnp_class = _read_devnode_str(devinst, CM_DRP_CLASS)
            name = _read_devnode_str(devinst, CM_DRP_FRIENDLYNAME) or _read_devnode_str(
                devinst, CM_DRP_DEVICEDESC
            )
        devices.append(
            DeviceInfo(
                name=name or device_id,
                device_id=device_id,
                pnp_class=pnp_class,
            )
        )
    return devices


def _com_call(func):
    import pythoncom

    initialized = False
    try:
        pythoncom.CoInitialize()
        initialized = True
    except pythoncom.error:
        log.debug("COM já estava ativo neste thread em outro modo", exc_info=True)
    try:
        return func()
    finally:
        if initialized:
            pythoncom.CoUninitialize()


def _wmi_present_devices() -> list[DeviceInfo]:
    import wmi

    connection = wmi.WMI()
    devices: list[DeviceInfo] = []
    for item in connection.query(_WQL_PRESENT):
        status = (getattr(item, "Status", None) or "").upper()
        if status and status != "OK":
            continue
        name = (getattr(item, "Name", None) or "").strip()
        device_id = (getattr(item, "PNPDeviceID", None) or getattr(item, "DeviceID", None) or "").strip()
        if not name and not device_id:
            continue
        devices.append(
            DeviceInfo(
                name=name or device_id,
                device_id=device_id,
                pnp_class=(getattr(item, "PNPClass", None) or "").strip(),
            )
        )
    return devices


def load_present_devices() -> list[DeviceInfo]:
    try:
        fast = _fast_present_devices()
        if fast:
            return fast
    except Exception:
        log.debug("Fallback para WMI após falha no CfgMgr32", exc_info=True)
    with _wmi_lock:
        return _com_call(_wmi_present_devices)


def find_mouse(identifier: str) -> MatchResult:
    usable, rejected = classify_tokens(identifier)
    if not usable:
        return MatchResult(identifier, tuple(usable), tuple(rejected), ())

    # Caminho ultrarrápido (~1.5 ms): checa direto na lista de Instance IDs presentes do CfgMgr32
    try:
        size = wintypes.ULONG(0)
        res = _cfgmgr32.CM_Get_Device_ID_List_SizeW(
            ctypes.byref(size),
            None,
            CM_GETIDLIST_FILTER_PRESENT,
        )
        if res == CR_SUCCESS and size.value > 1:
            buf = (wintypes.WCHAR * size.value)()
            if (
                _cfgmgr32.CM_Get_Device_ID_ListW(
                    None,
                    buf,
                    size.value,
                    CM_GETIDLIST_FILTER_PRESENT,
                )
                == CR_SUCCESS
            ):
                raw_ids = [d for d in ctypes.wstring_at(buf, size.value).split("\x00") if d]
                folded_tokens = [t.casefold() for t in usable]
                id_matches = [
                    did for did in raw_ids if any(tok in did.casefold() for tok in folded_tokens)
                ]
                if id_matches:
                    matched_infos: list[DeviceInfo] = []
                    devinst = wintypes.DWORD(0)
                    for did in id_matches:
                        name = ""
                        pnp_class = ""
                        if (
                            _cfgmgr32.CM_Locate_DevNodeW(ctypes.byref(devinst), did, 0)
                            == CR_SUCCESS
                        ):
                            pnp_class = _read_devnode_str(devinst, CM_DRP_CLASS)
                            name = _read_devnode_str(
                                devinst, CM_DRP_FRIENDLYNAME
                            ) or _read_devnode_str(devinst, CM_DRP_DEVICEDESC)
                        matched_infos.append(
                            DeviceInfo(name=name or did, device_id=did, pnp_class=pnp_class)
                        )
                    matched_infos.sort(
                        key=lambda d: (
                            d.name.casefold() in _GENERIC_DEVICE_NAMES,
                            d.pnp_class not in ("Mouse", "Bluetooth"),
                        )
                    )
                    return MatchResult(
                        identifier,
                        tuple(usable),
                        tuple(rejected),
                        tuple(matched_infos),
                    )
    except Exception:
        log.debug("Falha no fast-path de find_mouse; consultando lista completa", exc_info=True)

    devices = load_present_devices()
    return match_devices(identifier, devices)


def list_candidate_devices() -> list[DeviceInfo]:
    """Lista o que interessa na hora de copiar o VID/PID: mouse, HID e Bluetooth."""
    devices = load_present_devices()
    selected = [
        device
        for device in devices
        if device.pnp_class in _LIST_CLASSES or "mouse" in device.name.casefold()
    ]
    selected.sort(key=lambda device: (device.pnp_class != "Mouse", device.name.casefold()))
    return selected


def extract_best_token(device: DeviceInfo) -> str:
    match = _RE_VID_PID.search(device.device_id)
    if match:
        return match.group(1).upper()
    if device.name and device.name.casefold() not in _GENERIC_DEVICE_NAMES:
        return device.name
    parts = [p for p in device.device_id.split("\\") if p]
    if len(parts) >= 2:
        return parts[1].upper()
    return device.device_id


def _get_parent_chain(devinst: wintypes.DWORD, max_depth: int = 5) -> list[tuple[wintypes.DWORD, str, str]]:
    """Sobe na árvore PnP (CfgMgr32) retornando [(devinst, device_id, friendly_or_desc), ...]."""
    chain: list[tuple[wintypes.DWORD, str, str]] = []
    curr = devinst
    for _ in range(max_depth):
        parent = wintypes.DWORD(0)
        if _cfgmgr32.CM_Get_Parent(ctypes.byref(parent), curr, 0) != CR_SUCCESS:
            break
        id_buf = (wintypes.WCHAR * 512)()
        if _cfgmgr32.CM_Get_Device_IDW(parent, id_buf, 512, 0) != CR_SUCCESS:
            break
        pid = id_buf.value.strip()
        pname = _read_devnode_str(parent, CM_DRP_FRIENDLYNAME) or _read_devnode_str(
            parent, CM_DRP_DEVICEDESC
        )
        chain.append((parent, pid, pname))
        curr = parent
    return chain


def list_selectable_devices(include_all: bool = False) -> list[SelectableDevice]:
    """Lista apenas Mouses reais (Bluetooth ou USB) com nomes limpos como nas Configurações do Windows.

    Se include_all=True, lista outros dispositivos USB/Bluetooth/HID para o diálogo 'Adicionar outro dispositivo'.
    """
    if not include_all:
        # Caminho inteligente via árvore PnP do Windows: só classe 'Mouse' e exclui Touchpad interno (ACPI / I2C / PS2)
        size = wintypes.ULONG(0)
        if (
            _cfgmgr32.CM_Get_Device_ID_List_SizeW(
                ctypes.byref(size), None, CM_GETIDLIST_FILTER_PRESENT
            )
            == CR_SUCCESS
            and size.value > 1
        ):
            buf = (wintypes.WCHAR * size.value)()
            if (
                _cfgmgr32.CM_Get_Device_ID_ListW(
                    None, buf, size.value, CM_GETIDLIST_FILTER_PRESENT
                )
                == CR_SUCCESS
            ):
                raw_ids = [d for d in ctypes.wstring_at(buf, size.value).split("\x00") if d]
                mice: list[SelectableDevice] = []
                seen: set[str] = set()
                devinst = wintypes.DWORD(0)

                for did in raw_ids:
                    if _cfgmgr32.CM_Locate_DevNodeW(ctypes.byref(devinst), did, 0) != CR_SUCCESS:
                        continue
                    pnp_class = _read_devnode_str(devinst, CM_DRP_CLASS)
                    if pnp_class != "Mouse":
                        continue

                    chain = _get_parent_chain(devinst)
                    all_ids_upper = " | ".join([did.upper()] + [p[1].upper() for p in chain])

                    # Ignora Touchpad I2C / ACPI / PS2 embutido no notebook
                    if any(
                        bus in all_ids_upper
                        for bus in ("ACPI\\", "PNP0F", "SYNAPTICS", "ELAN", "PIXA", "ALPS")
                    ) and not any(
                        ext in all_ids_upper for ext in ("BTH", "USB\\VID_", "BLUETOOTH")
                    ):
                        continue

                    is_bt = any(tag in all_ids_upper for tag in ("BTHLE\\", "BTHENUM\\", "BTHLEDEVICE\\"))
                    is_usb = "USB\\" in all_ids_upper
                    conn_tag = "Bluetooth" if is_bt else "USB" if is_usb else "Externo"

                    # Procura o nome amigável real na árvore (ex: "Mouse Air10-1" ou "USB Receiver")
                    own_name = _read_devnode_str(devinst, CM_DRP_FRIENDLYNAME) or _read_devnode_str(
                        devinst, CM_DRP_DEVICEDESC
                    )
                    best_name = ""
                    if own_name and own_name.casefold() not in _GENERIC_DEVICE_NAMES:
                        best_name = own_name
                    else:
                        for _, _, pname in chain:
                            if (
                                pname
                                and pname.casefold() not in _GENERIC_DEVICE_NAMES
                                and not any(pname.casefold().startswith(p) for p in _NOISE_PREFIXES)
                                and "usb input device" not in pname.casefold()
                                and "dispositivo de entrada usb" not in pname.casefold()
                            ):
                                best_name = pname
                                break

                    # Escolhe o token mais estável e guarda IDs alternativos da mesma árvore (ex: DEV_xxxx e VID&xxxx)
                    token = ""
                    alt_tokens: list[str] = []
                    for _, pid, _ in chain:
                        for m in _RE_VID_PID.finditer(pid):
                            cand = m.group(1).upper()
                            if cand not in alt_tokens:
                                alt_tokens.append(cand)
                    own_m = _RE_VID_PID.search(did)
                    if own_m and own_m.group(1).upper() not in alt_tokens:
                        alt_tokens.insert(0, own_m.group(1).upper())

                    token = alt_tokens[0] if alt_tokens else extract_best_token(
                        DeviceInfo(name=best_name or own_name, device_id=did, pnp_class="Mouse")
                    )

                    if not best_name:
                        best_name = f"Mouse {conn_tag} ({token})"

                    if token.casefold() in seen:
                        continue
                    seen.add(token.casefold())

                    label = f"{best_name} ({conn_tag})"
                    mice.append(
                        SelectableDevice(
                            token=token,
                            label=label,
                            device_id=" | ".join([did] + alt_tokens),
                            pnp_class="Mouse",
                        )
                    )

                return mice

    # Lista expandida (para o botão '+' de adicionar manualmente qualquer dispositivo não detectado como Mouse)
    devices = list_candidate_devices()
    friendly_by_mac: dict[str, str] = {}
    for dev in devices:
        if dev.name and dev.name.casefold() not in _GENERIC_DEVICE_NAMES:
            if not any(dev.name.casefold().startswith(p) for p in _NOISE_PREFIXES):
                for m in _RE_MAC12.finditer(dev.device_id):
                    friendly_by_mac[m.group(1).upper()] = dev.name

    seen_tokens: set[str] = set()
    seen_labels: set[str] = set()
    items: list[SelectableDevice] = []

    for dev in devices:
        name_cf = dev.name.casefold()
        if any(name_cf.startswith(prefix) for prefix in _NOISE_PREFIXES):
            continue
        if "transporte de avrcp" in name_cf or "teclado" in name_cf or "pixa" in dev.device_id.casefold():
            continue
        token = extract_best_token(dev)
        if not token or token.casefold() in seen_tokens:
            continue

        display_name = dev.name
        if display_name.casefold() in _GENERIC_DEVICE_NAMES:
            for m in _RE_MAC12.finditer(dev.device_id):
                mac = m.group(1).upper()
                if mac in friendly_by_mac:
                    display_name = friendly_by_mac[mac]
                    break
            else:
                continue

        did_upper = dev.device_id.upper()
        conn_tag = (
            "Bluetooth"
            if ("BTH" in did_upper or dev.pnp_class == "Bluetooth")
            else "USB"
            if "USB" in did_upper
            else "Externo"
        )
        label = f"{display_name} ({conn_tag})"
        if label.casefold() in seen_labels:
            continue
        seen_tokens.add(token.casefold())
        seen_labels.add(label.casefold())
        items.append(SelectableDevice(token=token, label=label, device_id=dev.device_id, pnp_class=dev.pnp_class))

    return items


class DeviceMonitor(threading.Thread):
    """Acorda em evento PnP via WMI e confere instantaneamente via CfgMgr32."""

    def __init__(self, on_change: Callable[[], None]) -> None:
        super().__init__(name="WmiMonitor", daemon=False)
        self._on_change = on_change
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        self._safe_change()
        while not self._stop.is_set():
            try:
                self._watch_events()
            except Exception:
                log.debug("Watcher WMI reiniciando ou em fallback de polling", exc_info=True)
                self._poll(cycles=5)

    def _watch_events(self) -> None:
        import pythoncom
        import wmi

        pythoncom.CoInitialize()
        try:
            connection = wmi.WMI()
            watcher = connection.Win32_DeviceChangeEvent.watch_for()
            quiet_ticks = 0
            pending = False
            while not self._stop.is_set():
                try:
                    watcher(timeout_ms=500)
                except wmi.x_wmi_timed_out:
                    if pending:
                        pending = False
                        self._safe_change()
                    quiet_ticks += 1
                    if quiet_ticks >= 4:
                        quiet_ticks = 0
                        self._safe_change()
                    continue
                pending = True
                quiet_ticks = 0
        finally:
            pythoncom.CoUninitialize()

    def _poll(self, cycles: int = 0) -> None:
        count = 0
        while not self._stop.wait(1.5):
            self._safe_change()
            if cycles > 0:
                count += 1
                if count >= cycles:
                    break

    def _safe_change(self) -> None:
        try:
            self._on_change()
        except Exception:
            log.exception("Falha ao reagir a uma mudança de dispositivo")
