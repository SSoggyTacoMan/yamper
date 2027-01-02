"""Set Wi-Fi and bridge credentials over a trusted USB cable during board setup."""

from __future__ import annotations

import argparse
import getpass
import os
import re
import ssl
import struct
from pathlib import Path
from typing import Protocol

PROFILE = struct.Struct("33s64s254s6s129s3073s")


class Port(Protocol):
    def write(self, data: bytes) -> int: ...
    def readline(self) -> bytes: ...


def profile(ssid: str, password: str, host: str, port: int, token: str, ca: str) -> bytes:
    ca = ca.strip() + "\n"
    if not ssid or not re.fullmatch(r"[a-zA-Z0-9.-]+", host) or not 1 <= port <= 65535:
        raise ValueError("Check SSID, bridge hostname and port.")
    if password and len(password.encode()) < 8:
        raise ValueError("Wi-Fi passphrase must be at least eight bytes.")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", token):
        raise ValueError("Set YAMPER_DEVICE_TOKEN to the bridge token.")
    if not re.fullmatch(
        r"-----BEGIN CERTIFICATE-----\s+[a-zA-Z0-9+/=\s]+-----END CERTIFICATE-----\n", ca
    ):
        raise ValueError("Supply a single public PEM root certificate.")
    fields = [v.encode() for v in (ssid, password, host, str(port), token, ca)]
    if any(
        b"\0" in v or len(v) > size
        for v, size in zip(fields, (32, 63, 253, 5, 128, 3072), strict=True)
    ):
        raise ValueError("Network profile contains a NUL or exceeds a field limit.")
    ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cadata=ca)
    return PROFILE.pack(*fields)


def transfer(device: Port, data: bytes | None) -> None:
    def write(payload: bytes) -> None:
        if device.write(payload) != len(payload):
            raise OSError("Incomplete USB transfer.")

    write(b"YAMPER?\n")
    if device.readline().strip() != b"YAMPER SETUP 1":
        raise OSError("Expected USB WAIT. Hold the dial while resetting the board, then release.")
    if data is None:
        write(b"WIPE\n")
    else:
        write(b"NETWORK\n" + data)
    if device.readline().strip() != b"CONFIRM":
        raise OSError("Board did not accept the setup request.")
    print("Tap the dial within 30 seconds to confirm. Press talk to cancel.", flush=True)
    for _ in range(10):
        line = device.readline().strip()
        if line == b"DONE":
            print("Network profile cleared." if data is None else "Network profile saved.")
            return
        if line:
            break
    raise OSError("Board did not confirm the change.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", help="USB serial port, e.g. /dev/cu.usbmodem101")
    parser.add_argument("--host", help="Bridge hostname matching its certificate")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--ca", type=Path, help="Public root certificate in PEM format")
    parser.add_argument("--clear", action="store_true", help="Clear USB network settings only")
    args = parser.parse_args()
    try:
        import serial
    except ImportError:
        parser.error("Install pyserial in your environment to use USB setup.")
    if not args.clear and not (args.host and args.ca):
        parser.error("Setup requires --host and --ca.")
    try:
        data = None
        if not args.clear:
            data = profile(
                input("Wi-Fi name: "),
                getpass.getpass("Wi-Fi password: "),
                args.host,
                args.port,
                os.getenv("YAMPER_DEVICE_TOKEN", ""),
                args.ca.read_text(),
            )
        with serial.Serial(args.device, 115200, timeout=4, write_timeout=5) as device:
            transfer(device, data)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
