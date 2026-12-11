"""Regras puras de identificação do mouse, sem depender do WMI."""

from __future__ import annotations

import re
from dataclasses import dataclass

_SPLIT = re.compile(r"[,;|]+")

# Um token desses sozinho casa com o touchpad, o mouse interno ou qualquer HID.
GENERIC_TOKENS = {
    "mouse",
    "hid",
    "usb",
    "bluetooth",
    "dispositivo",
    "device",
    "receiver",
    "input",
    "compativel",
    "compatível",
    "ponteiro",
    "pointing",
}


@dataclass(frozen=True)
class DeviceInfo:
    name: str
    device_id: str
    pnp_class: str = ""

    @property
    def haystack(self) -> str:
        return f"{self.name}\n{self.device_id}".casefold()


@dataclass(frozen=True)
class MatchResult:
    identifier: str
    usable_tokens: tuple[str, ...]
    rejected_tokens: tuple[str, ...]
    matches: tuple[DeviceInfo, ...]

    @property
    def configured(self) -> bool:
        return bool(self.identifier.strip())

    @property
    def invalid(self) -> bool:
        return self.configured and not self.usable_tokens

    @property
    def connected(self) -> bool:
        return bool(self.matches)


def split_identifier(identifier: str) -> list[str]:
    return [part.strip() for part in _SPLIT.split(identifier) if part.strip()]


def classify_tokens(identifier: str) -> tuple[list[str], list[str]]:
    usable: list[str] = []
    rejected: list[str] = []
    for token in split_identifier(identifier):
        if len(token) < 3 or token.casefold() in GENERIC_TOKENS:
            rejected.append(token)
        else:
            usable.append(token)
    return usable, rejected


def match_devices(identifier: str, devices: list[DeviceInfo]) -> MatchResult:
    usable, rejected = classify_tokens(identifier)
    if not usable:
        return MatchResult(identifier, tuple(usable), tuple(rejected), ())

    folded = [token.casefold() for token in usable]
    found = [
        device
        for device in devices
        if any(token in device.haystack for token in folded)
    ]
    return MatchResult(identifier, tuple(usable), tuple(rejected), tuple(found))


def describe_match(result: MatchResult) -> str:
    if not result.configured:
        return "Informe o identificador do mouse para armar os atalhos."
    if result.invalid:
        rejected = ", ".join(result.rejected_tokens)
        return (
            "Identificador genérico demais "
            f"({rejected}). Use o VID/PID, por exemplo VID_046D&PID_C52B."
        )
    if not result.connected:
        return "Mouse desconectado. Atalhos inativos."
    name = result.matches[0].name or result.matches[0].device_id
    if len(result.matches) > 1:
        return f"Conectado: {name} e mais {len(result.matches) - 1}. Atalhos ativos."
    return f"Conectado: {name}. Atalhos ativos."
