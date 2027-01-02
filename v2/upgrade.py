"""Prepare a V2 build, sign it offline, or stage a verified release over USB."""

import argparse
import getpass
import hashlib
import re
import struct
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from .provision import Port

HEADER = struct.Struct("<8sII32s")
SIGNATURE = struct.Struct("B72s")
TARGET = b"YAMPER2\0"
SLOT = 0x640000
CHUNK = 1024
ALGORITHM = ec.ECDSA(hashes.SHA256())


def public_pem(key: ec.EllipticCurvePublicKey) -> bytes:
    if not isinstance(key.curve, ec.SECP256R1):
        raise ValueError("Use a P-256 update key.")
    return key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def header(key: ec.EllipticCurvePublicKey, build: int) -> str:
    if not 1 <= build <= 0xFFFFFFFF:
        raise ValueError("Build number must be between 1 and 4294967295.")
    return (
        f'constexpr char updateKey[] = R"PEM({public_pem(key).decode()})PEM";\n'
        f'constexpr char buildTag[] = "YAMPER-T8-S3:{build:010d}";\n'
    )


def manifest(image: bytes, key: ec.EllipticCurvePublicKey) -> bytes:
    # ESP application header: magic byte and ESP32-S3 chip id at offset 12.
    if not 256 <= len(image) <= SLOT or image[0] != 0xE9 or image[12:14] != b"\x09\x00":
        raise ValueError("Expected a T8-S3 application image that fits the OTA slot.")
    tags = re.findall(rb"YAMPER-T8-S3:(\d{10})\0", image)
    if (
        len(tags) != 1
        or not 1 <= int(tags[0]) <= 0xFFFFFFFF
        or public_pem(key) + b"\0" not in image
    ):
        raise ValueError("Rebuild with the matching public key and build number.")
    return HEADER.pack(TARGET, int(tags[0]), len(image), hashlib.sha256(image).digest())


def sign(image: bytes, key: ec.EllipticCurvePrivateKey) -> bytes:
    meta = manifest(image, key.public_key())
    signature = key.sign(meta, ALGORITHM)
    return meta + SIGNATURE.pack(len(signature), signature) + image


def verify(package: bytes, key: ec.EllipticCurvePublicKey) -> int:
    start = HEADER.size + SIGNATURE.size
    if len(package) < start:
        raise ValueError("Truncated package.")
    meta = package[: HEADER.size]
    length, signature = SIGNATURE.unpack_from(package, HEADER.size)
    if not 8 <= length <= 72 or any(signature[length:]) or meta != manifest(package[start:], key):
        raise ValueError("Invalid release header or image.")
    try:
        key.verify(signature[:length], meta, ALGORITHM)
    except InvalidSignature as exc:
        raise ValueError("Invalid release signature.") from exc
    return HEADER.unpack(meta)[1]


def stage(device: Port, package: bytes, key: ec.EllipticCurvePublicKey) -> None:
    build = verify(package, key)

    def send(data: bytes) -> None:
        if device.write(data) != len(data):
            raise OSError("Incomplete update transfer.")

    send(b"YAMPER?\n")
    if device.readline().strip() != b"YAMPER SETUP 1":
        raise OSError("Expected USB WAIT. Hold the dial during reset and release it.")
    offset = HEADER.size + SIGNATURE.size
    send(b"UPDATE\n" + package[:offset])
    if device.readline().strip() != b"CONFIRM":
        raise OSError("Board refused the update. Check the pinned key and build number.")
    print(f"Build {build}: tap the dial at FW? within 30 seconds. Talk cancels.", flush=True)
    for _ in range(9):
        reply = device.readline().strip()
        if reply:
            break
    while offset < len(package):
        if reply != b"NEXT":
            raise OSError("Board did not request the next firmware block.")
        send(package[offset : offset + CHUNK])
        offset += CHUNK
        reply = device.readline().strip()
    if reply != b"STAGED":
        raise OSError("No staging confirmation. Check the board before retrying.")
    print("Staged, not yet confirmed. Check the trial boot on the board.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    prepare = commands.add_parser("prepare")
    prepare.add_argument("public", type=Path)
    prepare.add_argument("build", type=int)
    pack = commands.add_parser("sign")
    pack.add_argument("private", type=Path)
    pack.add_argument("image", type=Path)
    pack.add_argument("output", type=Path)
    for action in ("verify", "stage"):
        check = commands.add_parser(action)
        check.add_argument("public", type=Path)
        check.add_argument("package", type=Path)
        if action == "stage":
            check.add_argument("device")
    args = parser.parse_args()
    try:
        if args.action == "sign":
            password = getpass.getpass("Signing key passphrase: ").encode()
            private = serialization.load_pem_private_key(args.private.read_bytes(), password)
            if not isinstance(private, ec.EllipticCurvePrivateKey):
                raise ValueError("Use an encrypted P-256 signing key.")
            data = sign(args.image.read_bytes(), private)
            with args.output.open("xb") as output:
                output.write(data)
            return
        key = serialization.load_pem_public_key(args.public.read_bytes())
        if not isinstance(key, ec.EllipticCurvePublicKey):
            raise ValueError("Use a P-256 public key.")
        if args.action == "prepare":
            print(header(key, args.build), end="")
        elif args.action == "verify":
            print("Verified build", verify(args.package.read_bytes(), key))
        else:
            import serial

            package = args.package.read_bytes()
            verify(package, key)
            with serial.Serial(args.device, 115200, timeout=4, write_timeout=5) as device:
                stage(device, package, key)
    except (OSError, ValueError, TypeError, ImportError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
