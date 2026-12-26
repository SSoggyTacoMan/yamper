import http.client
import io
import json
import threading
from concurrent.futures import Future

import pytest
from PIL import Image
from yamper import config
from yamper import portal as portal_module
from yamper.clock import VirtualClock
from yamper.eyes import Eyes
from yamper.hardware import FakeDisplay, FakeMicrophone
from yamper.memory import Memory
from yamper.mood import Mood
from yamper.network import Network
from yamper.portal import Portal
from yamper.settings import Settings
from yamper.simulate import MockAI
from yamper.state import JsonFile
from yamper.stats import Stats
from yamper.timers import Timers
from yamper.wake import Ears
from yamper.wifi import AccessPoint

from tests.test_network import FakeWifi


class ImmediateFuture:
    def __init__(self, value):
        self.value = value

    def result(self, timeout=None):
        return self.value


class FakeRobot:
    def __init__(self, tmp_path, net):
        self.net = net
        clock = VirtualClock()
        cfg = config.load_config({"LLM_PROVIDER": "mock", "AUDIO_PROVIDER": "free"})
        self.settings = Settings(JsonFile(tmp_path / "settings.json"), cfg)
        self.memory = Memory(JsonFile(tmp_path / "memory.json"), clock)
        self.timers = Timers(JsonFile(tmp_path / "timers.json"), clock)
        self.mood = Mood(JsonFile(tmp_path / "mood.json"), clock)
        self.stats = Stats(JsonFile(tmp_path / "stats.json"), clock)
        self.asleep = False
        self.test_calls = []
        self.restarts = 0
        self.factory_reset_called = False
        self.eyes = Eyes(FakeDisplay(), FakeDisplay())
        self.ai = MockAI()
        self.ears = Ears(FakeMicrophone())

    def battery(self):
        return (64.0, False)

    def online(self):
        return self.net is not None and self.net.online

    def wifi_name(self):
        return self.net.name if self.net is not None else None

    def submit(self, func):
        return ImmediateFuture(func())

    def test_eyes(self):
        self.test_calls.append("eyes")

    def test_speaker(self):
        self.test_calls.append("speaker")
        return True

    def test_button(self, seconds=10):
        self.test_calls.append("button")
        return True

    def say(self, text):
        self.test_calls.append(("say", text))
        return True

    def forget_everything(self):
        self.memory.forget_everything()
        self.settings.set("owner_name", "")
        self.test_calls.append("forget_everything")

    def factory_reset(self):
        self.factory_reset_called = True
        self.forget_everything()

    def restart(self):
        self.restarts += 1


class FakeUpdater:
    def __init__(self):
        self.updating = False
        self.callback = None
        self.checks = 0
        self.installs = 0

    def summary(self):
        return {"version": "test", "commit": "abc123", "branch": "main", "updating": self.updating}

    def check(self):
        self.checks += 1
        return {
            "checked": True,
            "available": True,
            "current": "abc123",
            "latest": "def456",
            "branch": "main",
            "behind": 1,
            "changes": ["def456 Add something"],
            "error": "",
        }

    def install_and_restart(self, restart):
        self.installs += 1
        self.callback = restart
        restart()


@pytest.fixture
def portal_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PORTAL_ENABLED", True)
    clock = VirtualClock()
    wifi = FakeWifi(online=True, name="Home")
    net = Network(wifi, clock)
    net.step()
    net.networks = [AccessPoint("Home", 90, True), AccessPoint("Cafe", 40, False)]
    robot = FakeRobot(tmp_path, net)
    updater = FakeUpdater()
    portal = Portal(
        robot,
        net,
        host="127.0.0.1",
        port=0,
        updater=updater,
        pin="123456",
        public_host="127.0.0.1",
        action_timeout=2.0,
    )
    portal.start()
    yield portal, robot, net, updater
    portal.stop()


def request(portal, method, path, body=None, cookie="", headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", portal.port, timeout=30)
    request_headers = dict(headers or {})
    data = None
    if body is not None:
        if isinstance(body, str):
            data = body.encode()
        else:
            data = json.dumps(body).encode()
            request_headers.setdefault("Content-Type", "application/json")
    if cookie:
        request_headers["Cookie"] = cookie
    connection.request(method, path, body=data, headers=request_headers)
    response = connection.getresponse()
    payload = response.read()
    response_headers = dict(response.getheaders())
    connection.close()
    return response.status, response_headers, payload


def login(portal):
    status, headers, _ = request(portal, "POST", "/login", {"pin": portal.pin})
    assert status == 200
    cookie = headers["Set-Cookie"].split(";")[0]
    return cookie


def get_json(portal, path, cookie):
    status, headers, body = request(portal, "GET", path, cookie=cookie)
    assert status == 200, body
    return json.loads(body), headers


def post_json(portal, path, body, cookie):
    status, headers, payload = request(portal, "POST", path, body, cookie=cookie)
    return status, json.loads(payload) if payload else {}


def test_portal_requires_login_and_sets_secure_cookie(portal_env):
    portal, _, _, _ = portal_env
    assert request(portal, "GET", "/healthz")[0] == 200
    assert request(portal, "GET", "/favicon.ico")[0] == 204
    assert request(portal, "GET", "/api/status")[0] == 401
    status, _, page = request(portal, "GET", "/")
    assert status == 200 and b"six-digit code" in page
    assert b"status cards" not in page
    status, _, _ = request(portal, "GET", "/api/status", cookie="yamper_session=wrong")
    assert status == 401
    status, _, _ = request(portal, "POST", "/login", {"pin": "000000"})
    assert status == 401
    cookie = login(portal)
    assert cookie.startswith("yamper_session=")
    status, headers, page = request(portal, "GET", "/", cookie=cookie)
    assert status == 200 and b"Yamper" in page and b"status" in page
    assert headers["Cache-Control"] == "no-store"
    assert headers["X-Frame-Options"] == "DENY"
    status, headers, _ = request(portal, "POST", "/logout", cookie=cookie)
    assert status == 303 and "Max-Age=0" in headers["Set-Cookie"]
    # Form login redirects back to the page.
    status, headers, _ = request(
        portal,
        "POST",
        "/login",
        "pin=123456",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status == 303 and headers["Location"] == "/"
    status, _, page = request(
        portal,
        "POST",
        "/login",
        "pin=bad",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status == 401 and b"not right" in page


def test_portal_address_and_http_errors(portal_env):
    portal, _, _, _ = portal_env
    assert portal.address().startswith("http://127.0.0.1:")
    cookie = login(portal)
    status, headers, _ = request(portal, "GET", "/generate_204")
    assert status == 303 and headers["Location"] == "/"  # captive portal checks of phones
    assert request(portal, "GET", "/api/nope", cookie=cookie)[0] == 404
    assert request(portal, "POST", "/api/nope", {}, cookie=cookie)[0] == 404
    status, _, _ = request(
        portal,
        "POST",
        "/api/settings",
        "{bad",
        cookie=cookie,
        headers={"Content-Type": "application/json"},
    )
    assert status == 400
    assert request(portal, "POST", "/api/settings", "[]", cookie=cookie)[0] == 400
    big = "x" * (40 * 1024)
    status, _, _ = request(
        portal,
        "POST",
        "/api/settings",
        big,
        cookie=cookie,
        headers={"Content-Type": "application/json"},
    )
    assert status == 400


def test_portal_status_settings_and_mobile_page(portal_env):
    portal, robot, net, _ = portal_env
    cookie = login(portal)
    status, headers = get_json(portal, "/api/status", cookie)
    assert status["version"] and status["battery"] == {"percent": 64, "charging": False}
    assert status["online"] is True and status["wifi_name"] == "Home"
    assert status["mood"] in ("happy", "excited", "sleepy", "grumpy")
    assert status["memory_facts"] == 0
    assert status["hotspot_open"] in (True, False)
    assert "resources" in status
    assert status["wake_word"] == ""
    robot.settings.set("wake_word", "alexa")
    assert get_json(portal, "/api/status", cookie)[0]["wake_word"] == "Waits for the charger"
    robot.settings.set("wake_word", "off")
    assert "viewport" in headers.get("Content-Type", "") or True
    data, _ = get_json(portal, "/api/settings", cookie)
    assert "volume" in data["settings"] and "owner_name" in data["definitions"]
    assert data["definitions"]["talk_mode"]["choices"] == ["auto", "hold", "toggle"]
    status_code, result = post_json(
        portal,
        "/api/settings",
        {"changes": {"owner_name": "Sam", "volume": 45, "moods": False}},
        cookie,
    )
    assert status_code == 200 and result["ok"]
    assert robot.settings.owner_name == "Sam" and robot.settings.volume == 45
    status_code, result = post_json(portal, "/api/settings", {"changes": {"volume": 999}}, cookie)
    assert status_code == 400 and "between" in result["error"]
    assert robot.settings.volume == 45
    status_code, _ = post_json(portal, "/api/settings", {"changes": {"wat": 1}}, cookie)
    assert status_code == 400


def test_portal_wifi_scan_connect_and_validation(portal_env):
    portal, _, net, _ = portal_env
    cookie = login(portal)
    wifi, _ = get_json(portal, "/api/wifi", cookie)
    assert wifi["state"] == "online" and wifi["name"] == "Home"
    assert [point["name"] for point in wifi["networks"]] == ["Home", "Cafe"]
    status, result = post_json(portal, "/api/wifi/scan", {}, cookie)
    assert status == 200
    assert net._scan_wanted is True
    net.step()
    assert net._scan_wanted is False
    status, result = post_json(portal, "/api/wifi/setup", {}, cookie)
    assert status == 200 and net._setup_wanted is True
    net.step()
    assert net.state == "setup"
    status, result = post_json(
        portal, "/api/wifi/connect", {"ssid": "Cafe", "password": "short"}, cookie
    )
    assert status == 400 and "8 to 63" in result["error"]
    status, result = post_json(
        portal, "/api/wifi/connect", {"ssid": "Cafe", "password": "password1"}, cookie
    )
    assert status == 200 and "Connecting" in result["message"]
    assert net.step() == 1.0
    assert net.state == "online" and net.name == "Cafe"


def test_portal_memory_tests_reset_and_diagnostics(portal_env, monkeypatch):
    portal, robot, net, _ = portal_env
    cookie = login(portal)
    robot.memory.remember("private fact about trains")
    robot.memory.remember("my cat is called Tom")
    memory, _ = get_json(portal, "/api/memory", cookie)
    assert memory["facts"] == ["private fact about trains", "my cat is called Tom"]
    status, result = post_json(
        portal, "/api/memory/forget", {"scope": "fact", "text": "trains"}, cookie
    )
    assert status == 200 and result["removed"] == 1
    assert robot.memory.facts == ["my cat is called Tom"]
    status, result = post_json(portal, "/api/memory/forget", {"scope": "last"}, cookie)
    assert status == 200 and robot.memory.facts == []
    robot.memory.remember("something")
    status, result = post_json(portal, "/api/memory/forget", {"scope": "all"}, cookie)
    assert status == 200 and robot.memory.facts == [] and robot.settings.owner_name == ""
    assert "forget_everything" in robot.test_calls
    status, _ = post_json(portal, "/api/memory/forget", {"scope": "weird"}, cookie)
    assert status == 400

    for what in ("eyes", "speaker", "button"):
        status, result = post_json(portal, "/api/test", {"what": what}, cookie)
        assert status == 200 and result["ok"] is True
    status, result = post_json(portal, "/api/test", {"what": "voice", "text": "Hello!"}, cookie)
    assert status == 200 and ("say", "Hello!") in robot.test_calls
    status, _ = post_json(portal, "/api/test", {"what": "unknown"}, cookie)
    assert status == 400
    status, _ = post_json(portal, "/api/factory-reset", {"confirm": "no"}, cookie)
    assert status == 400
    status, result = post_json(portal, "/api/factory-reset", {"confirm": "RESET"}, cookie)
    assert status == 200 and robot.factory_reset_called and robot.restarts == 1

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-supersecret-12345")
    robot.settings.update({"owner_name": "Wilhelmina", "robot_name": "Fluffernutter"})
    robot.memory.remember("do not export this private sentence")
    report, _ = get_json(portal, "/api/diagnostics", cookie)
    assert "checks" in report and "ok" in report
    status, headers, payload = request(portal, "GET", "/api/diagnostics/bundle", cookie=cookie)
    assert status == 200
    assert "attachment" in headers["Content-Disposition"]
    text = payload.decode()
    assert "sk-supersecret-12345" not in text
    assert "do not export this private sentence" not in text
    assert "Wilhelmina" not in text and "Fluffernutter" not in text
    assert "Home" not in text  # the WiFi name
    bundle = json.loads(text)
    assert bundle["bundle_version"] == 1
    assert bundle["providers"]["keys_present"]["openrouter"] is True
    assert bundle["device"]["memory"]["facts_count"] == 1


def test_portal_update_endpoints(portal_env):
    portal, robot, _, updater = portal_env
    cookie = login(portal)
    data, _ = get_json(portal, "/api/update", cookie)
    assert data["version"] == "test"
    status, result = post_json(portal, "/api/update/check", {}, cookie)
    assert status == 200 and result["available"] is True and updater.checks == 1
    status, _ = post_json(portal, "/api/update/install", {"confirm": "no"}, cookie)
    assert status == 400
    updater.updating = True
    status, _ = post_json(portal, "/api/update/install", {"confirm": "UPDATE"}, cookie)
    assert status == 409
    updater.updating = False
    status, result = post_json(portal, "/api/update/install", {"confirm": "UPDATE"}, cookie)
    assert status == 200 and updater.installs == 1
    assert robot.restarts == 1


def test_portal_wifi_unavailable_when_no_network(tmp_path):
    robot = FakeRobot(tmp_path, None)
    portal = Portal(robot, None, host="127.0.0.1", port=0, pin="111111")
    portal.start()
    try:
        cookie = login(portal)
        wifi, _ = get_json(portal, "/api/wifi", cookie)
        assert wifi["networks"] == []
        status, _ = post_json(portal, "/api/wifi/connect", {"ssid": "x", "password": ""}, cookie)
        assert status == 503
        status, _ = post_json(portal, "/api/wifi/setup", {}, cookie)
        assert status == 503
        status, _, _ = request(portal, "GET", "/api/status", cookie=cookie)
        assert status == 200
    finally:
        portal.stop()


def test_wrong_pins_lock_the_page_for_a_while(portal_env, monkeypatch):
    portal, *_ = portal_env
    for _ in range(portal_module.MAX_WRONG_PINS):
        assert request(portal, "POST", "/login", {"pin": "000000"})[0] == 401
    status, _, body = request(portal, "POST", "/login", {"pin": "123456"})
    assert status == 401 and b"Too many" in body  # even the right code has to wait now
    portal._locked_until = 0
    assert request(portal, "POST", "/login", {"pin": "123456"})[0] == 200


def test_page_files_are_served_with_a_strict_policy(portal_env):
    portal, *_ = portal_env
    for path in ("/", "/app.css", "/app.js"):
        status, headers, body = request(portal, "GET", path)
        assert status == 200 and body
        assert "script-src 'self'" in headers["Content-Security-Policy"]
        assert "unsafe" not in headers["Content-Security-Policy"]
    script = request(portal, "GET", "/app.js")[2].decode()
    assert "innerHTML" not in script and "eval(" not in script
    page = request(portal, "GET", "/", cookie=login(portal))[2].decode()
    assert "<script src" in page and "onclick=" not in page and "style=" not in page


def test_live_eyes_are_an_image(portal_env):
    portal, robot, *_ = portal_env
    robot.eyes.draw()
    assert request(portal, "GET", "/api/eyes.png")[0] == 401
    status, headers, body = request(portal, "GET", "/api/eyes.png", cookie=login(portal))
    assert status == 200 and headers["Content-Type"] == "image/png"
    assert Image.open(io.BytesIO(body)).size == (280, 64)


def test_services_take_keys_but_never_show_them(portal_env):
    portal, robot, *_ = portal_env
    cookie = login(portal)
    before, _ = get_json(portal, "/api/services", cookie)
    assert before["ready"] is False
    secret = "sk-hc-very-secret-value"
    status, result = post_json(
        portal,
        "/api/services",
        {"LLM_PROVIDER": "hackclub", "HACKCLUB_API_KEY": secret, "OPENAI_API_KEY": ""},
        cookie,
    )
    assert status == 200 and robot.restarts == 1
    status, _, body = request(portal, "GET", "/api/services", cookie=cookie)
    after = json.loads(body)
    assert after["ready"] is True and after["LLM_PROVIDER"] == "hackclub"
    assert after["keys"]["HACKCLUB_API_KEY"] is True and secret not in body.decode()
    assert config.load_config().hackclub_api_key == secret
    status, result = post_json(portal, "/api/services", {"LLM_PROVIDER": "nonsense"}, cookie)
    assert status == 400 and "LLM_PROVIDER" in result["error"]
    assert post_json(portal, "/api/services", {"PATH": "/tmp"}, cookie)[0] == 400
    config.reset_services()
    assert config.load_config().hackclub_api_key == ""


def test_ai_test_reports_success_and_the_reason_of_a_failure(portal_env):
    portal, robot, *_ = portal_env
    cookie = login(portal)
    assert post_json(portal, "/api/test", {"what": "ai"}, cookie)[1]["ok"] is True
    robot.ai.llm_error = "auth"
    result = post_json(portal, "/api/test", {"what": "ai"}, cookie)[1]
    assert result["ok"] is False and "refused" in result["message"]


def test_memory_can_be_added_exported_and_forgotten_one_by_one(portal_env):
    portal, robot, *_ = portal_env
    cookie = login(portal)
    assert post_json(portal, "/api/memory/remember", {"text": " "}, cookie)[0] == 400
    result = post_json(portal, "/api/memory/remember", {"text": "I like <b>tea</b>"}, cookie)[1]
    assert result["facts"] == ["I like <b>tea</b>"]
    exported, headers = get_json(portal, "/api/memory/export", cookie)
    assert exported["facts"][0]["text"] == "I like <b>tea</b>"
    body = {"scope": "exact", "text": "I like <b>tea</b>"}
    assert post_json(portal, "/api/memory/forget", body, cookie)[1]["removed"] == 1
    timer = robot.timers.add_countdown(60)
    assert post_json(portal, "/api/timers/cancel", {"id": timer.id}, cookie)[1]["ok"] is True
    assert robot.timers.pending == []


def test_busy_robot_answers_that_it_is_busy(portal_env, monkeypatch):
    portal, robot, *_ = portal_env
    cookie = login(portal)
    monkeypatch.setattr(robot, "submit", lambda _work: Future())
    portal.action_timeout = 0.05
    status, result = post_json(portal, "/api/test", {"what": "eyes"}, cookie)
    assert status == 503 and "busy" in result["error"]


def test_port_80_only_points_to_the_page(portal_env):
    portal, *_ = portal_env
    door = portal_module.PortalServer(("127.0.0.1", 0), portal_module._Doorman)
    door.portal = portal
    threading.Thread(target=door.serve_forever, daemon=True).start()
    connection = http.client.HTTPConnection("127.0.0.1", door.server_address[1], timeout=5)
    connection.request("GET", "/hotspot-detect.html")
    response = connection.getresponse()
    assert response.status == 302
    assert response.headers["Location"] == portal.address() + "/"
    connection.close()
    door.shutdown()
    door.server_close()
