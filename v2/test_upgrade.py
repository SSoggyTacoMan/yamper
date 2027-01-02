"""Signed application packages and the USB staging handshake, without hardware."""

from unittest.mock import Mock, call

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from . import upgrade


@pytest.fixture
def release():
    key = ec.generate_private_key(ec.SECP256R1())
    image = (
        b"\xe9"
        + bytes(11)
        + b"\x09\x00"
        + bytes(2048)
        + b"YAMPER-T8-S3:0000000042\0"
        + upgrade.public_pem(key.public_key())
        + b"\0"
    )
    return key, image, upgrade.sign(image, key)


def test_usb_confirmation_and_partial_final_block(release):
    key, image, package = release
    public = key.public_key()
    assert upgrade.verify(package, public) == 42
    assert "YAMPER-T8-S3:0000000042" in upgrade.header(public, 42)
    device = Mock()
    device.write.side_effect = len
    device.readline.side_effect = [
        b"YAMPER SETUP 1\r\n",
        b"CONFIRM",
        b"",
        b"NEXT",
        b"NEXT",
        b"NEXT",
        b"STAGED",
    ]
    upgrade.stage(device, package, public)
    assert device.write.call_args_list == [
        call(b"YAMPER?\n"),
        call(b"UPDATE\n" + package[:121]),
        call(image[:1024]),
        call(image[1024:2048]),
        call(image[2048:]),
    ]


def test_wrong_build_or_key_never_sent(release):
    key, image, package = release
    other = ec.generate_private_key(ec.SECP256R1())
    with pytest.raises(ValueError):
        upgrade.sign(image, other)
    with pytest.raises(ValueError):
        upgrade.sign(image[:12] + b"\x00\x00" + image[14:], key)
    with pytest.raises(ValueError):
        upgrade.sign(image.replace(b"0000000042", b"0000000000"), key)
    device = Mock()
    for index in (0, 8, 12, 16, 48, 60, 1234):
        changed = bytearray(package)
        changed[index] ^= 1
        with pytest.raises(ValueError):
            upgrade.stage(device, bytes(changed), key.public_key())
    for truncated in (package[:120], package[:-1], package + b"\0"):
        with pytest.raises(ValueError):
            upgrade.stage(device, truncated, key.public_key())
    device.write.assert_not_called()


def test_board_refusal_and_interruption_stop_transfer(release):
    key, _, package = release
    for messages, writes in (([b"FAILED"], 2), ([b"CONFIRM", b"NEXT", b"FAILED"], 3)):
        device = Mock()
        device.write.side_effect = len
        device.readline.side_effect = [b"YAMPER SETUP 1", *messages]
        with pytest.raises(OSError):
            upgrade.stage(device, package, key.public_key())
        assert device.write.call_count == writes
