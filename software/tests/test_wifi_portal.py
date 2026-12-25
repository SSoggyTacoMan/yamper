import http.client
import json
import threading
import urllib.parse
from http.server import ThreadingHTTPServer

import pytest
from yamper import wifi_portal


@pytest.mark.parametrize(
    ("ssid", "password", "expected"),
    [
        ("HomeNet", "password123", ("HomeNet", "password123")),
        ("HomeNet", "", ("HomeNet", "")),
        ("Café", "12345678", ("Café", "12345678")),
        ("x" * 32, "x" * 63, ("x" * 32, "x" * 63)),
    ],
)
def test_validate_credentials_accepts_valid(ssid, password, expected):
    assert wifi_portal.validate_credentials(ssid, password) == expected


@pytest.mark.parametrize(
    ("ssid", "password", "match"),
    [
        ("", "password123", "SSID"),
        ("   ", "password123", "SSID"),
        ("a" * 33, "password123", "32 bytes"),
        ("bad\x00ssid", "password123", "control"),
        ("HomeNet", "short", "8-63"),
        ("HomeNet", "x" * 64, "8-63"),
        ("HomeNet", "bad\npass", "control"),
        ("bad\nssid", "", "control"),
    ],
)
def test_validate_credentials_rejects_invalid(ssid, password, match):
    with pytest.raises(wifi_portal.ValidationError, match=match):
        wifi_portal.validate_credentials(ssid, password)


@pytest.fixture
def portal_server(monkeypatch):
    monkeypatch.setattr(wifi_portal, "setup_complete", False)
    monkeypatch.setattr(wifi_portal, "chosen_ssid", None)
    monkeypatch.setattr(wifi_portal, "chosen_password", None)
    monkeypatch.setattr(wifi_portal, "current_error_msg", None)
    monkeypatch.setattr(wifi_portal, "cached_networks", ["HomeNet", "<script>alert(1)</script>"])

    server = ThreadingHTTPServer(("127.0.0.1", 0), wifi_portal.PortalHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        data = response.read().decode("utf-8")
        return response.status, data
    finally:
        conn.close()


def test_portal_get_escapes_network_names_and_status(portal_server):
    status, body = _request(portal_server, "GET", "/")
    assert status == 200
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body
    assert "<script>alert(1)</script>" not in body

    status, body = _request(portal_server, "GET", "/status")
    assert status == 200
    assert json.loads(body) == {"success": False}


def test_portal_rejects_invalid_submission(portal_server):
    form = urllib.parse.urlencode({"ssid": "", "password": "short"})
    status, body = _request(
        portal_server,
        "POST",
        "/connect",
        body=form,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status == 400
    assert "SSID is required" in body
    assert wifi_portal.setup_complete is False
    assert wifi_portal.chosen_ssid is None


def test_portal_rejects_oversized_form(portal_server):
    status, body = _request(
        portal_server,
        "POST",
        "/connect",
        body="x" * 5000,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status == 400
    assert "Invalid request size" in body
    assert wifi_portal.setup_complete is False


def test_portal_accepts_valid_submission_and_manual_ssid(portal_server):
    form = urllib.parse.urlencode(
        {"ssid": "HomeNet", "manual_ssid": "HiddenNet", "password": "password123"}
    )
    status, body = _request(
        portal_server,
        "POST",
        "/connect",
        body=form,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status == 200
    assert "HiddenNet" in body
    assert wifi_portal.setup_complete is True
    assert wifi_portal.chosen_ssid == "HiddenNet"
    assert wifi_portal.chosen_password == "password123"


def test_portal_unknown_path_is_404(portal_server):
    status, _ = _request(portal_server, "GET", "/nope")
    assert status == 404
    status, _ = _request(portal_server, "POST", "/nope", body="")
    assert status == 404
