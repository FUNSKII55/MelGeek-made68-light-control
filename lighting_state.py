"""Persist and restore the latest Lighting-page configuration."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any


def _default_state_file() -> Path:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if exe_dir.name.lower() == "dist":
            return exe_dir.parent / "lighting_state.json"
        return exe_dir / "lighting_state.json"
    return Path(__file__).resolve().with_name("lighting_state.json")


STATE_FILE = Path(os.environ.get("MADE68_LIGHTING_STATE", _default_state_file()))

DEFAULT_STATE: dict[str, Any] = {
    "version": 1,
    "backlight": {
        "mode": "static",
        "color": "white",
        "effect": "breathing",
        "speed": 3,
    },
    "boxlight": {
        "mode": "static_index",
        "index": 6,
        "hue": 0,
        "saturation": 0,
        "value": 248,
        "effect": "breathing",
    },
}


def load_state() -> dict[str, Any]:
    if not STATE_FILE.exists():
        return json.loads(json.dumps(DEFAULT_STATE))
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return json.loads(json.dumps(DEFAULT_STATE))
    state = json.loads(json.dumps(DEFAULT_STATE))
    for zone in ("backlight", "boxlight"):
        if isinstance(data.get(zone), dict):
            state[zone].update(data[zone])
    return state


def save_state(state: dict[str, Any]) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")


def update_backlight_state(**updates: Any) -> None:
    state = load_state()
    state["backlight"].update(updates)
    save_state(state)


def update_boxlight_state(**updates: Any) -> None:
    state = load_state()
    state["boxlight"].update(updates)
    save_state(state)


def apply_lighting_state(state: dict[str, Any] | None = None) -> None:
    """Apply a saved GUI lighting state back to the keyboard."""
    from made68_light import (
        set_backlight_dynamic,
        set_backlight_speed,
        set_box,
        set_box_dynamic,
        set_box_hsv,
        set_panel,
    )

    state = state or load_state()
    backlight = state.get("backlight", {})
    boxlight = state.get("boxlight", {})

    backlight_mode = backlight.get("mode", "static")
    if backlight_mode == "dynamic":
        color = str(backlight.get("color") or "").lower()
        if color:
            set_panel(color)
        set_backlight_dynamic(str(backlight.get("effect", "breathing")))
        set_backlight_speed(int(backlight.get("speed", 3)))
    else:
        set_panel(str(backlight.get("color", "white")))

    box_mode = boxlight.get("mode", "static_index")
    if box_mode == "dynamic":
        set_box_dynamic(str(boxlight.get("effect", "breathing")))
    elif box_mode == "hsv":
        set_box_hsv(
            int(boxlight.get("hue", 0)),
            int(boxlight.get("saturation", 255)),
            int(boxlight.get("value", 248)),
        )
    else:
        set_box(int(boxlight.get("index", 6)))
