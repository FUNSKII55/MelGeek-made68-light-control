"""Control MelGeek MADE68PRO+ ZG panel and rear box lights without Hive.

Only two zones are handled here:
  - Panel Light
  - Box Light

Only verified Panel Light and Box Light packets are included.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from typing import Iterable

import hid


VID = 0x0416
PID = 0x0110
CONTROL_INTERFACE = 1
REPORT_LENGTH = 64
# Windows hidapi expects the first byte passed to write() to be the HID report ID.
# The captured light packet is still padded to 64 bytes; report0_65 prepends a
# 0x00 report ID so the keyboard receives the captured packet intact.
SEND_MODE = os.environ.get("MADE68_SEND_MODE", "report0_65").lower()
SEND_MODES = ("raw64", "report0_65", "feature_raw64", "feature_report0_65")
PACKET_DELAY = float(os.environ.get("MADE68_PACKET_DELAY", "0.08"))
BOX_VALUE_MAX = 0xF8
BACKLIGHT_SPEED_MIN = 1
BACKLIGHT_SPEED_MAX = 20
BACKLIGHT_BRIGHTNESS_DEFAULT = 60


# Panel Light packets.
# Panel color changes are sent as a fixed pre-packet followed by one color packet.
PANEL_PRE = [0x06, 0x82, 0x01, 0x00, 0x00, 0x00, 0xD1, 0xF1, 0x01]

PANEL = {
    "white": [0x03, 0x82, 0x01, 0x00, 0x00, 0x00, 0xF0, 0xE1, 0x00],
    "red": [0x03, 0x82, 0x01, 0x00, 0x00, 0x00, 0xD1, 0xF1, 0x01],
    "green": [0x03, 0x82, 0x01, 0x00, 0x00, 0x00, 0xB2, 0xC1, 0x02],
    "blue": [0x03, 0x82, 0x01, 0x00, 0x00, 0x00, 0x93, 0xD1, 0x03],
    "yellow": [0x03, 0x82, 0x01, 0x00, 0x00, 0x00, 0x74, 0xA1, 0x04],
    "orange": [0x03, 0x82, 0x01, 0x00, 0x00, 0x00, 0x55, 0xB1, 0x05],
    "purple": [0x03, 0x82, 0x01, 0x00, 0x00, 0x00, 0x36, 0x81, 0x06],
}


# Backlight native dynamic packets.
# Backlight = the key-gap/front key-area lighting. Each dynamic effect is sent
# as a fixed pre-packet followed by one effect packet.
BACKLIGHT_DYNAMIC_PRE = [0x03, 0x82, 0x01, 0x00, 0x00, 0x00, 0x17, 0x91, 0x07]

BACKLIGHT_DYNAMIC = {
    "gradual": [0x06, 0x82, 0x01, 0x00, 0x00, 0x00, 0xB2, 0xC1, 0x02],
    "breathing": [0x06, 0x82, 0x01, 0x00, 0x00, 0x00, 0x93, 0xD1, 0x03],
    "wave": [0x06, 0x82, 0x01, 0x00, 0x00, 0x00, 0x74, 0xA1, 0x04],
    "ripple": [0x06, 0x82, 0x01, 0x00, 0x00, 0x00, 0x55, 0xB1, 0x05],
    "reaction": [0x06, 0x82, 0x01, 0x00, 0x00, 0x00, 0x36, 0x81, 0x06],
    "random": [0x06, 0x82, 0x01, 0x00, 0x00, 0x00, 0x17, 0x91, 0x07],
}

# Backlight brightness 0 packet captured from Hive Backlight toggle-off.
# This is not a transient "black frame"; it changes the persistent brightness
# state, so callers must restore brightness before expecting colors to show.
BACKLIGHT_OFF = [0x06, 0x87, 0x0C, 0x00, 0x00, 0x00, 0x70, 0x31, 0x41, 0x20, 0x00, 0x00, 0x00, 0x04]


def make_backlight_brightness_packet(brightness: int) -> list[int]:
    """Build the native Backlight brightness packet.

    Captured brightness-off payload is:
    [0x41, 0x20, brightness, 0x00, 0x00, 0x04, 0, 0, 0, 0, 0, 0].
    """
    brightness = max(0, min(255, int(brightness)))
    payload = [0x41, 0x20, brightness, 0x00, 0x00, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]
    crc = _crc16_ccitt_false(payload)
    return [0x06, 0x87, 0x0C, 0x00, 0x00, 0x00, crc & 0xFF, crc >> 8, *payload]


def make_backlight_speed_packet(speed: int) -> list[int]:
    """Build the native Backlight dynamic speed packet.

    Hive sends speed as value * 4 inside a 12-byte payload:
    [0xC3, 0x14, 0x0F, speed_x4, 0x00, 0x04, 0, 0, 0, 0, 0, 0].
    The packet stores CRC-16/CCITT-FALSE over that 12-byte payload.
    """
    speed = max(BACKLIGHT_SPEED_MIN, min(BACKLIGHT_SPEED_MAX, int(speed)))
    payload = [0xC3, 0x14, 0x0F, speed * 4, 0x00, 0x04, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00]
    crc = _crc16_ccitt_false(payload)
    return [0x06, 0x87, 0x0C, 0x00, 0x00, 0x00, crc & 0xFF, crc >> 8, *payload]


# Box Light packets.
# These are Hive Console Writer packets from the supplied capture, ordered by the
# supplied color-block image from left to right, top to bottom. Indices start at 0.
# Each Box Light color is sent as one packet and does not use PANEL_PRE.
BOX = [
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x90, 0x8E, 0x01, 0x00, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xC1, 0xA7, 0x01, 0x2B, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xEE, 0x47, 0x01, 0x55, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xA8, 0x53, 0x01, 0x80, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x4D, 0x0C, 0x01, 0xAA, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xD6, 0x9A, 0x01, 0xD5, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xF3, 0x41, 0x01, 0x00, 0x00, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x5F, 0x78, 0x01, 0x12, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x40, 0x66, 0x01, 0x19, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x6A, 0xCF, 0x01, 0x21, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xF3, 0xE8, 0x01, 0x27, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xEC, 0xF6, 0x01, 0x2C, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x11, 0x4F, 0x01, 0x32, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x54, 0xF3, 0x01, 0x37, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xB8, 0x96, 0x01, 0x41, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x7C, 0xEB, 0x01, 0x76, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xC0, 0xBE, 0x01, 0x82, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x6B, 0xD6, 0x01, 0x88, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x2E, 0x6A, 0x01, 0x8D, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x4A, 0xF4, 0x01, 0x95, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x55, 0xEA, 0x01, 0x9E, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x5E, 0x61, 0x01, 0xBB, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xF7, 0xB8, 0x01, 0xC8, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x4F, 0xBD, 0x01, 0xD3, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x15, 0x1F, 0x01, 0xDD, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xB9, 0x8F, 0x01, 0xE8, 0xFF, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x7E, 0xC3, 0x01, 0x01, 0x7F, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x6D, 0xAE, 0x01, 0x10, 0x7F, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xB6, 0xCD, 0x01, 0x2C, 0x7F, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x11, 0xD6, 0x01, 0x3C, 0x7F, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xB8, 0x0F, 0x01, 0x4F, 0x7F, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x35, 0xBD, 0x01, 0x67, 0x7F, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xA0, 0xE9, 0x01, 0x7B, 0x7F, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xA4, 0xB9, 0x01, 0x94, 0x7F, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0x3A, 0x66, 0x01, 0xAD, 0x7F, 0xF8, 0x06],
    [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, 0xB9, 0x16, 0x01, 0xE6, 0x7F, 0xF8, 0x06],
]

# Friendly color names for commands that need to drive both zones. These names
# are intentionally mapped only to captured Box Light packets.
BOX_COLOR_INDEX = {
    "red": 0,
    "yellow": 1,
    "green": 2,
    "cyan": 3,
    "blue": 4,
    "purple": 5,
    "white": 6,
    "orange": 7,
}

BOX_DYNAMIC_VALUE = 0xC8
BOX_DYNAMIC = {
    "breathing": 0x02,
    "rainbowmood": 0x03,
    "rainbowswirl": 0x04,
    "snake": 0x05,
    "knight": 0x06,
    "christmas": 0x07,
    "rgb": 0x08,
    "alternatin": 0x09,
    "alternating": 0x09,
    "random": 0x0A,
    "rotate": 0x0B,
}

BOX_DYNAMIC_DEFAULTS = {
    # Native Hive packet for Box Random uses saturation 0x00, unlike the other
    # captured dynamic effects which use 0xFF.
    "random": {"saturation": 0x00},
}


def _normalize_box_dynamic_effect(effect: str) -> str:
    return effect.lower().replace("-", "").replace("_", "")


def _crc16_ccitt_false(data: Iterable[int]) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def make_box_mode_packet(mode: int, hue: int, saturation: int = 255, value: int = BOX_VALUE_MAX) -> list[int]:
    """Build a Box Light mode packet.

    Box Light packets use payload [mode, hue, saturation, value, 0x06] and store
    CRC-16/CCITT-FALSE over that payload in little-endian order at bytes 6 and 7.
    """
    mode = max(0, min(255, int(mode)))
    hue = max(0, min(255, int(hue)))
    saturation = max(0, min(255, int(saturation)))
    value = max(0, min(BOX_VALUE_MAX, int(value)))
    payload = [mode, hue, saturation, value, 0x06]
    crc = _crc16_ccitt_false(payload)
    return [0x07, 0x83, 0x05, 0x00, 0x00, 0x00, crc & 0xFF, crc >> 8, *payload]


def make_box_hsv_packet(hue: int, saturation: int = 255, value: int = BOX_VALUE_MAX) -> list[int]:
    """Build a Box Light static HSV packet."""
    return make_box_mode_packet(0x01, hue, saturation, value)


def make_box_dynamic_packet(
    effect: str,
    hue: int | None = None,
    saturation: int | None = None,
    value: int | None = None,
) -> list[int]:
    """Build a Box Light native dynamic effect packet."""
    effect = _normalize_box_dynamic_effect(effect)
    if effect not in BOX_DYNAMIC:
        raise ValueError(f"Invalid box dynamic effect: {effect}. Available: {', '.join(BOX_DYNAMIC)}")
    defaults = BOX_DYNAMIC_DEFAULTS.get(effect, {})
    hue = 0 if hue is None else hue
    saturation = defaults.get("saturation", 255) if saturation is None else saturation
    value = BOX_DYNAMIC_VALUE if value is None else value
    return make_box_mode_packet(BOX_DYNAMIC[effect], hue, saturation, value)


class Made68LightError(RuntimeError):
    """Raised when the keyboard cannot be found or a HID write fails."""


def _pad_packet(packet: Iterable[int]) -> list[int]:
    data = list(packet)
    if len(data) > REPORT_LENGTH:
        raise ValueError(f"HID packet is longer than {REPORT_LENGTH} bytes: {len(data)}")
    return data + [0x00] * (REPORT_LENGTH - len(data))


def _format_path(path: object) -> str:
    if isinstance(path, bytes):
        return path.decode("utf-8", errors="replace")
    return str(path)


def list_devices() -> list[dict]:
    """Return all HID interfaces matching the keyboard VID/PID."""
    return list(hid.enumerate(VID, PID))


def _open_device() -> hid.device:
    for device_info in hid.enumerate(VID, PID):
        if device_info.get("interface_number") == CONTROL_INTERFACE:
            device = hid.device()
            device.open_path(device_info["path"])
            return device
    raise Made68LightError("Not found: MADE68PRO+ ZG MI_01 control interface")


def _encode_packet(packet: Iterable[int], mode: str | None = None) -> list[int]:
    mode = (mode or SEND_MODE).lower()
    raw64 = _pad_packet(packet)
    if mode in ("raw64", "feature_raw64"):
        return raw64
    if mode in ("report0_65", "feature_report0_65"):
        return [0x00] + raw64
    raise ValueError(f"Unknown send mode: {mode}. Available: {', '.join(SEND_MODES)}")


def _write_packets(
    packets: Iterable[Iterable[int]],
    *,
    mode: str | None = None,
    verbose: bool = False,
    delay: float = 0.0,
) -> None:
    mode = (mode or SEND_MODE).lower()
    device = _open_device()
    try:
        for packet in packets:
            data = _encode_packet(packet, mode)
            if mode.startswith("feature_"):
                written = device.send_feature_report(data)
                operation = "send_feature_report"
            else:
                written = device.write(data)
                operation = "write"
            if verbose:
                print(
                    f"{operation} mode={mode} len={len(data)} written={written} "
                    f"packet={' '.join(f'{byte:02x}' for byte in list(packet))}"
                )
            if written <= 0:
                raise Made68LightError("HID write failed: device accepted 0 bytes")
            if delay > 0:
                time.sleep(delay)
    finally:
        device.close()


class LightDevice:
    """Reusable HID handle for smoother GUI animation loops."""

    def __init__(self, *, mode: str | None = None, verbose: bool = False) -> None:
        self.mode = (mode or SEND_MODE).lower()
        self.verbose = verbose
        self.device: hid.device | None = None

    def __enter__(self) -> "LightDevice":
        self.device = _open_device()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        if self.device is not None:
            self.device.close()
            self.device = None

    def write_packet(self, packet: Iterable[int]) -> None:
        if self.device is None:
            raise Made68LightError("HID device is not open")
        raw_packet = list(packet)
        data = _encode_packet(raw_packet, self.mode)
        written = self.device.write(data)
        if self.verbose:
            print(
                f"write mode={self.mode} len={len(data)} written={written} "
                f"packet={' '.join(f'{byte:02x}' for byte in raw_packet)}"
            )
        if written <= 0:
            raise Made68LightError("HID write failed: device accepted 0 bytes")

    def set_panel(self, color: str) -> None:
        color = color.lower()
        if color not in PANEL:
            raise ValueError(f"Invalid panel color: {color}. Available: {', '.join(PANEL)}")
        self.write_packet(PANEL_PRE)
        time.sleep(PACKET_DELAY)
        self.write_packet(PANEL[color])

    def set_backlight_dynamic(self, effect: str) -> None:
        effect = effect.lower()
        if effect not in BACKLIGHT_DYNAMIC:
            raise ValueError(f"Invalid backlight dynamic effect: {effect}. Available: {', '.join(BACKLIGHT_DYNAMIC)}")
        self.write_packet(BACKLIGHT_DYNAMIC_PRE)
        time.sleep(PACKET_DELAY)
        self.write_packet(BACKLIGHT_DYNAMIC[effect])

    def set_backlight_speed(self, speed: int) -> None:
        self.write_packet(make_backlight_speed_packet(speed))

    def set_backlight_off(self) -> None:
        self.write_packet(BACKLIGHT_OFF)

    def set_backlight_brightness(self, brightness: int) -> None:
        self.write_packet(make_backlight_brightness_packet(brightness))

    def set_box(self, index: int) -> None:
        if index < 0 or index >= len(BOX):
            raise ValueError(f"Invalid box index: {index}. Available range: 0-{len(BOX) - 1}")
        self.write_packet(BOX[index])

    def set_box_hsv(self, hue: int, saturation: int = 255, value: int = BOX_VALUE_MAX) -> None:
        self.write_packet(make_box_hsv_packet(hue, saturation, value))

    def set_box_dynamic(
        self,
        effect: str,
        hue: int | None = None,
        saturation: int | None = None,
        value: int | None = None,
    ) -> None:
        self.write_packet(make_box_dynamic_packet(effect, hue, saturation, value))


def set_panel(color: str) -> None:
    """Set Panel Light to one captured color name."""
    color = color.lower()
    if color not in PANEL:
        raise ValueError(f"Invalid panel color: {color}. Available: {', '.join(PANEL)}")
    _write_packets([PANEL_PRE, PANEL[color]], delay=PACKET_DELAY)


def set_backlight_dynamic(effect: str) -> None:
    """Set Backlight to a native dynamic effect."""
    effect = effect.lower()
    if effect not in BACKLIGHT_DYNAMIC:
        raise ValueError(f"Invalid backlight dynamic effect: {effect}. Available: {', '.join(BACKLIGHT_DYNAMIC)}")
    _write_packets([BACKLIGHT_DYNAMIC_PRE, BACKLIGHT_DYNAMIC[effect]], delay=PACKET_DELAY)


def set_backlight_speed(speed: int) -> None:
    """Set Backlight native dynamic speed, range 1-20."""
    _write_packets([make_backlight_speed_packet(speed)], delay=0.0)


def set_backlight_off() -> None:
    """Turn Backlight off using the captured Hive toggle-off packet."""
    _write_packets([BACKLIGHT_OFF], delay=0.0)


def set_backlight_brightness(brightness: int = BACKLIGHT_BRIGHTNESS_DEFAULT) -> None:
    """Set Backlight brightness using the captured brightness packet format."""
    _write_packets([make_backlight_brightness_packet(brightness)], delay=0.0)


def set_box(index: int) -> None:
    """Set Box Light by zero-based color index."""
    if index < 0 or index >= len(BOX):
        raise ValueError(f"Invalid box index: {index}. Available range: 0-{len(BOX) - 1}")
    _write_packets([BOX[index]], delay=PACKET_DELAY)


def set_box_hsv(hue: int, saturation: int = 255, value: int = BOX_VALUE_MAX) -> None:
    """Set Box Light with generated HSV packet."""
    _write_packets([make_box_hsv_packet(hue, saturation, value)], delay=0.0)


def set_box_dynamic(
    effect: str,
    hue: int | None = None,
    saturation: int | None = None,
    value: int | None = None,
) -> None:
    """Set Box Light to a native dynamic effect."""
    _write_packets([make_box_dynamic_packet(effect, hue, saturation, value)], delay=0.0)


def set_all(color: str) -> None:
    """Set Panel Light and Box Light to the nearest captured named color."""
    color = color.lower()
    if color not in PANEL:
        raise ValueError(f"Invalid color: {color}. Panel colors: {', '.join(PANEL)}")
    if color not in BOX_COLOR_INDEX:
        raise ValueError(f"No box mapping for color: {color}. Box colors: {', '.join(BOX_COLOR_INDEX)}")
    _write_packets([BOX[BOX_COLOR_INDEX[color]], PANEL_PRE, PANEL[color]], delay=PACKET_DELAY)


def flash(color: str, count: int = 3, interval: float = 0.25) -> None:
    """Flash both zones between the requested color and white."""
    if count <= 0:
        raise ValueError("Flash count must be greater than 0")
    if interval <= 0:
        raise ValueError("Flash interval must be greater than 0")
    color = color.lower()
    for _ in range(count):
        set_all(color)
        time.sleep(interval)
        set_all("white")
        time.sleep(interval)
    set_all(color)


def demo(interval: float = 0.45) -> None:
    """Cycle through captured Panel Light and Box Light colors."""
    for color in PANEL:
        set_panel(color)
        time.sleep(interval)
    for index in range(len(BOX)):
        set_box(index)
        time.sleep(interval)


def try_panel(color: str, interval: float = 1.2, packet_delay: float = 0.05) -> None:
    """Try known Windows hidapi output-report layouts for Panel Light."""
    color = color.lower()
    if color not in PANEL:
        raise ValueError(f"Invalid panel color: {color}. Available: {', '.join(PANEL)}")
    for mode in SEND_MODES:
        print(f"Trying panel {color} with mode={mode}")
        try:
            _write_packets([PANEL_PRE, PANEL[color]], mode=mode, verbose=True, delay=packet_delay)
        except (Made68LightError, OSError) as exc:
            print(f"  failed: {exc}")
        time.sleep(interval)


def print_devices() -> None:
    devices = list_devices()
    if not devices:
        print("No HID interfaces found for VID=0x0416 PID=0x0110")
        return
    for i, device_info in enumerate(devices):
        print(f"[{i}]")
        print(f"  product_string: {device_info.get('product_string')}")
        print(f"  manufacturer_string: {device_info.get('manufacturer_string')}")
        print(f"  interface_number: {device_info.get('interface_number')}")
        print(f"  usage_page: {device_info.get('usage_page')}")
        print(f"  usage: {device_info.get('usage')}")
        print(f"  path: {_format_path(device_info.get('path'))}")


def _set_panel_cli(color: str, verbose: bool) -> None:
    color = color.lower()
    if color not in PANEL:
        raise ValueError(f"Invalid panel color: {color}. Available: {', '.join(PANEL)}")
    _write_packets([PANEL_PRE, PANEL[color]], delay=PACKET_DELAY, verbose=verbose)


def _set_box_cli(index: int, verbose: bool) -> None:
    if index < 0 or index >= len(BOX):
        raise ValueError(f"Invalid box index: {index}. Available range: 0-{len(BOX) - 1}")
    _write_packets([BOX[index]], delay=PACKET_DELAY, verbose=verbose)


def _set_all_cli(color: str, verbose: bool) -> None:
    color = color.lower()
    if color not in PANEL:
        raise ValueError(f"Invalid color: {color}. Panel colors: {', '.join(PANEL)}")
    if color not in BOX_COLOR_INDEX:
        raise ValueError(f"No box mapping for color: {color}. Box colors: {', '.join(BOX_COLOR_INDEX)}")
    _write_packets(
        [BOX[BOX_COLOR_INDEX[color]], PANEL_PRE, PANEL[color]],
        delay=PACKET_DELAY,
        verbose=verbose,
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Control MADE68PRO+ ZG Panel Light and Box Light without MelGeek Hive.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("devices", help="list matching HID interfaces")

    panel_parser = subparsers.add_parser("panel", help="set Panel Light color")
    panel_parser.add_argument("color", choices=sorted(PANEL))
    panel_parser.add_argument("--verbose", action="store_true")

    backlight_dynamic_parser = subparsers.add_parser("backlight-dynamic", help="set Backlight native dynamic effect")
    backlight_dynamic_parser.add_argument("effect", choices=sorted(BACKLIGHT_DYNAMIC))
    backlight_dynamic_parser.add_argument("--verbose", action="store_true")

    backlight_speed_parser = subparsers.add_parser("backlight-speed", help="set Backlight dynamic speed")
    backlight_speed_parser.add_argument("speed", type=int, choices=range(BACKLIGHT_SPEED_MIN, BACKLIGHT_SPEED_MAX + 1))
    backlight_speed_parser.add_argument("--verbose", action="store_true")

    backlight_brightness_parser = subparsers.add_parser("backlight-brightness", help="set Backlight brightness")
    backlight_brightness_parser.add_argument("brightness", type=int, nargs="?", default=BACKLIGHT_BRIGHTNESS_DEFAULT)
    backlight_brightness_parser.add_argument("--verbose", action="store_true")

    box_parser = subparsers.add_parser("box", help="set Box Light by zero-based index")
    box_parser.add_argument("index", type=int)
    box_parser.add_argument("--verbose", action="store_true")

    box_dynamic_parser = subparsers.add_parser("box-dynamic", help="set Box Light native dynamic effect")
    box_dynamic_parser.add_argument("effect", choices=sorted(BOX_DYNAMIC))
    box_dynamic_parser.add_argument("--hue", type=int, default=None)
    box_dynamic_parser.add_argument("--saturation", type=int, default=None)
    box_dynamic_parser.add_argument("--value", type=int, default=None)
    box_dynamic_parser.add_argument("--verbose", action="store_true")

    all_parser = subparsers.add_parser("all", help="set Panel Light and Box Light")
    all_parser.add_argument("color", choices=sorted(set(PANEL) & set(BOX_COLOR_INDEX)))
    all_parser.add_argument("--verbose", action="store_true")

    flash_parser = subparsers.add_parser("flash", help="flash both zones")
    flash_parser.add_argument("color", choices=sorted(set(PANEL) & set(BOX_COLOR_INDEX)))
    flash_parser.add_argument("--count", type=int, default=3)
    flash_parser.add_argument("--interval", type=float, default=0.25)

    demo_parser = subparsers.add_parser("demo", help="cycle through captured colors")
    demo_parser.add_argument("--interval", type=float, default=0.45)

    try_panel_parser = subparsers.add_parser("try-panel", help="try HID send modes for Panel Light")
    try_panel_parser.add_argument("color", choices=sorted(PANEL))
    try_panel_parser.add_argument("--interval", type=float, default=1.2)
    try_panel_parser.add_argument("--packet-delay", type=float, default=0.05)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "panel":
            _set_panel_cli(args.color, verbose=args.verbose)
        elif args.command == "devices":
            print_devices()
        elif args.command == "backlight-dynamic":
            _write_packets(
                [BACKLIGHT_DYNAMIC_PRE, BACKLIGHT_DYNAMIC[args.effect]],
                delay=PACKET_DELAY,
                verbose=args.verbose,
            )
        elif args.command == "backlight-speed":
            _write_packets([make_backlight_speed_packet(args.speed)], verbose=args.verbose)
        elif args.command == "backlight-brightness":
            _write_packets([make_backlight_brightness_packet(args.brightness)], verbose=args.verbose)
        elif args.command == "box":
            _set_box_cli(args.index, verbose=args.verbose)
        elif args.command == "box-dynamic":
            _write_packets(
                [make_box_dynamic_packet(args.effect, args.hue, args.saturation, args.value)],
                verbose=args.verbose,
            )
        elif args.command == "all":
            _set_all_cli(args.color, verbose=args.verbose)
        elif args.command == "flash":
            flash(args.color, count=args.count, interval=args.interval)
        elif args.command == "demo":
            demo(interval=args.interval)
        elif args.command == "try-panel":
            try_panel(args.color, interval=args.interval, packet_delay=args.packet_delay)
        else:
            parser.print_help()
            return 2
    except (Made68LightError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
