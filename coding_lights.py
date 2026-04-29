"""Listen for VSCode build results and drive MADE68 coding light feedback.

Designed for use with the VSCode notifybuildresult extension, which broadcasts
success/failure messages when a VSCode Task finishes.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import time

from lighting_state import apply_lighting_state
from made68_light import (
    BOX,
    BOX_COLOR_INDEX,
    BACKLIGHT_BRIGHTNESS_DEFAULT,
    PANEL,
    PANEL_PRE,
    LightDevice,
    Made68LightError,
    make_backlight_brightness_packet,
)


DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 10203


def _parse_status(message: str) -> str | None:
    text = message.strip()
    if not text:
        return None

    lowered = text.lower()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = None

    if isinstance(data, dict):
        if data.get("compile") in (1, True, "1", "true", "success"):
            return "success"
        if data.get("error") in (1, True, "1", "true", "failure", "failed"):
            return "failure"
        for key in ("success", "ok", "passed"):
            if data.get(key) in (1, True, "1", "true"):
                return "success"
        for key in ("failure", "failed", "fail"):
            if data.get(key) in (1, True, "1", "true"):
                return "failure"
        for key in ("status", "result", "state", "message"):
            value = data.get(key)
            if isinstance(value, str):
                lowered = value.lower()
                break

    if any(token in lowered for token in ("success", "succeeded", "passed", "ok")):
        return "success"
    if any(token in lowered for token in ("failure", "failed", "fail", "error")):
        return "failure"
    return None


def _write_static_pair(controller: LightDevice, color: str) -> None:
    controller.write_packet(make_backlight_brightness_packet(BACKLIGHT_BRIGHTNESS_DEFAULT))
    controller.write_packet(BOX[BOX_COLOR_INDEX[color]])
    controller.write_packet(PANEL_PRE)
    time.sleep(0.025)
    controller.write_packet(PANEL[color])


def _write_contrast_pair(controller: LightDevice) -> None:
    controller.write_packet(BOX[7])
    controller.write_packet(make_backlight_brightness_packet(0))


def _coding_feedback(
    color: str,
    seconds: float,
    flashes: int | None = None,
    *,
    steady_box: bool = False,
) -> None:
    try:
        with LightDevice() as controller:
            if flashes is None:
                end_time = time.monotonic() + seconds
                while time.monotonic() < end_time:
                    _write_static_pair(controller, color)
                    time.sleep(0.055)
                    _write_contrast_pair(controller)
                    time.sleep(0.055)
                _write_static_pair(controller, color)
            else:
                half_interval = seconds / max(1, flashes) / 2
                if steady_box:
                    controller.write_packet(BOX[BOX_COLOR_INDEX[color]])
                for _ in range(flashes):
                    if steady_box:
                        controller.write_packet(make_backlight_brightness_packet(BACKLIGHT_BRIGHTNESS_DEFAULT))
                        controller.write_packet(PANEL_PRE)
                        time.sleep(0.025)
                        controller.write_packet(PANEL[color])
                    else:
                        _write_static_pair(controller, color)
                    time.sleep(half_interval)
                    if steady_box:
                        controller.write_packet(make_backlight_brightness_packet(0))
                    else:
                        _write_contrast_pair(controller)
                    time.sleep(half_interval)
                if steady_box:
                    controller.write_packet(make_backlight_brightness_packet(BACKLIGHT_BRIGHTNESS_DEFAULT))
                    controller.write_packet(PANEL_PRE)
                    time.sleep(0.025)
                    controller.write_packet(PANEL[color])
                else:
                    _write_static_pair(controller, color)
    finally:
        apply_lighting_state()


def show_success() -> None:
    """Green static flash 4 times across 3 seconds, then restore Lighting-page state."""
    _coding_feedback("green", 3.0, flashes=4, steady_box=True)


def show_failure() -> None:
    """Red static flash for 2 seconds, then restore Lighting-page state."""
    _coding_feedback("red", 2.0)


def handle_status(status: str) -> None:
    if status == "success":
        show_success()
    elif status == "failure":
        show_failure()
    else:
        raise ValueError(f"Unsupported build status: {status}")


def listen(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((host, port))
        print(f"Listening for VSCode build result UDP on {host}:{port}")
        print("Expected messages: success/failure, or JSON like {\"status\":\"success\"}")
        while True:
            data, addr = sock.recvfrom(4096)
            message = data.decode("utf-8", errors="replace")
            status = _parse_status(message)
            if status is None:
                print(f"Ignored message from {addr}: {message!r}")
                continue
            print(f"{addr} -> {status}")
            try:
                handle_status(status)
            except (Made68LightError, ValueError, OSError) as exc:
                print(f"Lighting error: {exc}", file=sys.stderr)


def send_test(status: str, host: str = "127.0.0.1", port: int = DEFAULT_PORT) -> None:
    if status == "success":
        message = b'{"compile":1}'
    elif status == "failure":
        message = b'{"error":1}'
    else:
        raise ValueError(f"Unsupported status: {status}")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.sendto(message, (host, port))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MADE68 coding build-result light listener.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    listen_parser = subparsers.add_parser("listen", help="listen for VSCode build result UDP messages")
    listen_parser.add_argument("--host", default=DEFAULT_HOST)
    listen_parser.add_argument("--port", type=int, default=DEFAULT_PORT)

    send_parser = subparsers.add_parser("send", help="send a local UDP test message to the listener")
    send_parser.add_argument("status", choices=("success", "failure"))
    send_parser.add_argument("--host", default="127.0.0.1")
    send_parser.add_argument("--port", type=int, default=DEFAULT_PORT)

    subparsers.add_parser("success", help="play success feedback once")
    subparsers.add_parser("failure", help="play failure feedback once")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "listen":
            listen(args.host, args.port)
        elif args.command == "send":
            send_test(args.status, args.host, args.port)
        elif args.command == "success":
            show_success()
        elif args.command == "failure":
            show_failure()
    except KeyboardInterrupt:
        return 130
    except (Made68LightError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
