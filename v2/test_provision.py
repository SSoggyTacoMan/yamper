"""USB setup never sends secrets before the setup handshake or prints them."""

from typing import Any
from unittest.mock import Mock, call

import pytest

from .provision import PROFILE, profile, transfer

TOKEN = "test" * 10
CA = "-----BEGIN CERTIFICATE-----\nVGVzdA==\n-----END CERTIFICATE-----\n"


def test_usb_fields_and_confirmation(monkeypatch, capsys):
    tls = Mock()
    monkeypatch.setattr("v2.provision.ssl.SSLContext", tls)
    data = profile("Test WiFi", "password!", "bridge.test", 8765, TOKEN, CA)
    tls.return_value.load_verify_locations.assert_called_once_with(cadata=CA)
    assert len(data) == 3559
    assert [v.rstrip(b"\0").decode() for v in PROFILE.unpack(data)] == [
        "Test WiFi",
        "password!",
        "bridge.test",
        "8765",
        TOKEN,
        CA,
    ]
    device = Mock()
    device.write.side_effect = len
    device.readline.side_effect = [b"YAMPER SETUP 1\r\n", b"CONFIRM", b"", b"DONE"]
    transfer(device, data)
    assert device.write.call_args_list == [call(b"YAMPER?\n"), call(b"NETWORK\n" + data)]
    output = capsys.readouterr().out
    assert "saved" in output and TOKEN not in output and "password!" not in output


def test_bad_handshake_and_cancel_do_not_report_success(capsys):
    device = Mock()
    device.write.side_effect = len
    device.readline.side_effect = [b"other board", b"YAMPER SETUP 1", b"CONFIRM", b"FAILED"]
    with pytest.raises(OSError, match="WAIT"):
        transfer(device, b"private")
    device.write.assert_called_once_with(b"YAMPER?\n")
    with pytest.raises(OSError, match="did not confirm"):
        transfer(device, None)
    device.write.assert_called_with(b"WIPE\n")
    assert "cleared" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("ssid", "ü" * 17),
        ("password", "short"),
        ("password", "secret\0hidden"),
        ("host", "a\r\nHost: fake"),
        ("token", "abc"),
        ("port", 65536),
        ("ca", CA + "-----BEGIN PRIVATE KEY-----"),
        ("ca", CA + CA),
    ],
)
def test_bad_profile(field, value):
    values: dict[str, Any] = dict(
        ssid="abc", password="12345678", host="bridge.test", port=443, token=TOKEN, ca=CA
    )
    values[field] = value
    with pytest.raises(ValueError):
        profile(**values)
