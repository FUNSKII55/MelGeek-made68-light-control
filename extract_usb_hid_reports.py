"""Extract HID OUT report payloads from a USBPcap pcapng file."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


TSHARK_FALLBACK = r"C:\Program Files\Wireshark\tshark.exe"


def find_tshark() -> str:
    path = shutil.which("tshark")
    if path:
        return path
    if Path(TSHARK_FALLBACK).exists():
        return TSHARK_FALLBACK
    raise SystemExit("tshark.exe not found")


def split_hex(value: str) -> list[int]:
    value = value.strip().replace(":", "")
    if not value:
        return []
    return [int(value[i : i + 2], 16) for i in range(0, len(value), 2)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract host-to-keyboard HID OUT reports from USBPcap.")
    parser.add_argument("pcap", type=Path)
    parser.add_argument("--dst", default="", help='Optional USB destination, for example "1.7.4"')
    args = parser.parse_args(argv)

    tshark = find_tshark()
    display_filter = "usbhid.data and usb.src == host and usb.endpoint_address.direction == 0"
    if args.dst:
        display_filter += f' and usb.dst == "{args.dst}"'

    cmd = [
        tshark,
        "-r",
        str(args.pcap),
        "-Y",
        display_filter,
        "-T",
        "fields",
        "-e",
        "frame.number",
        "-e",
        "frame.time_relative",
        "-e",
        "usb.dst",
        "-e",
        "usb.endpoint_address",
        "-e",
        "usb.data_len",
        "-e",
        "usbhid.data",
    ]
    result = subprocess.run(cmd, check=True, capture_output=True, text=True)

    seen: set[str] = set()
    for line in result.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 6:
            continue
        frame, timestamp, dst, endpoint, length, data_hex = parts[:6]
        data = split_hex(data_hex)
        if not data:
            continue
        key = data_hex.lower()
        duplicate = " duplicate" if key in seen else ""
        seen.add(key)
        writer_like = data[:13]
        print(f"frame={frame} t={timestamp}s dst={dst} ep={endpoint} len={length}{duplicate}")
        print("  hid:", " ".join(f"{b:02x}" for b in data))
        print("  first13:", "[" + ", ".join(f"0x{b:02x}" for b in writer_like) + "]")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
