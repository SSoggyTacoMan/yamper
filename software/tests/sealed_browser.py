"""Browser side of the household protocol, shared by V1 and V2 tests."""

import base64
import json

from cryptography.hazmat.primitives.asymmetric import ec
from yamper.sealed import FROM_BROWSER, _decrypt, _encrypt, public_bytes, shared_key


class Browser:
    def __init__(self):
        self.own = ec.generate_private_key(ec.SECP256R1())
        self.key = b""

    def public(self):
        return base64.b64encode(public_bytes(self.own)).decode()

    def accept(self, message):
        shared = shared_key(self.own, base64.b64decode(message["k"]))
        self.key = _decrypt(shared, message["w"], b"yamper key")

    def open(self, text):
        return json.loads(_decrypt(self.key, text, b"yamper"))

    def close(self, value):
        return _encrypt(self.key, json.dumps(value).encode(), FROM_BROWSER)
