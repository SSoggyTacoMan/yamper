"""Private details for the website that the website's server cannot read.

Memories, spoken words and names of timers go from Yamper to the browsers that are looking
at it. They pass the server as sealed text. Every browser sends a public key, and Yamper
answers with the key of this visit, locked for that browser only (P-256, HKDF, AES-256-GCM;
all of them are in every browser). When nobody looks any more, the key is thrown away.
"""

from __future__ import annotations

import base64
import json
import os
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

CURVE = ec.SECP256R1()
FROM_YAMPER, FROM_BROWSER, WRAP = b"yamper", b"browser", b"yamper key"


class SealError(ValueError):
    """The text was not sealed with the key of this visit."""


def pack(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _encrypt(key: bytes, data: bytes, purpose: bytes) -> str:
    nonce = os.urandom(12)
    return pack(nonce + AESGCM(key).encrypt(nonce, data, purpose))


def _decrypt(key: bytes, text: str, purpose: bytes) -> bytes:
    try:
        data = base64.b64decode(text, validate=True)
        return AESGCM(key).decrypt(data[:12], data[12:], purpose)
    except (InvalidTag, ValueError) as exc:
        raise SealError("cannot be opened") from exc


def shared_key(own: ec.EllipticCurvePrivateKey, other: bytes) -> bytes:
    try:
        peer = ec.EllipticCurvePublicKey.from_encoded_point(CURVE, other)
    except ValueError as exc:
        raise SealError("not a public key") from exc
    secret = own.exchange(ec.ECDH(), peer)
    return HKDF(hashes.SHA256(), 32, salt=b"", info=WRAP).derive(secret)


def public_bytes(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


class Seal:
    def __init__(self) -> None:
        self.renew()

    def renew(self) -> None:
        self._own = ec.generate_private_key(CURVE)
        self._key = os.urandom(32)

    def invite(self, browser_key: str) -> dict[str, str]:
        """The key of this visit, locked for one browser."""
        try:
            other = base64.b64decode(browser_key, validate=True)
        except ValueError as exc:
            raise SealError("not a public key") from exc
        locked = _encrypt(shared_key(self._own, other), self._key, WRAP)
        return {"k": pack(public_bytes(self._own)), "w": locked}

    def close(self, value: Any) -> str:
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        return _encrypt(self._key, text.encode("utf-8"), FROM_YAMPER)

    def open(self, text: Any) -> dict[str, Any]:
        value = json.loads(_decrypt(self._key, str(text), FROM_BROWSER))
        if not isinstance(value, dict):
            raise SealError("not an object")
        return value
