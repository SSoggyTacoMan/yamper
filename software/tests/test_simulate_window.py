import base64
import http.client
import json
import time

import numpy as np
import pytest
from yamper import simulate_site, simulate_window
from yamper.hardware import SoundDeviceMicrophone
from yamper.simulate_window import CheckedMicrophone, Window


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("YAMPER_STATE_DIR", str(tmp_path / "state"))
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "index.html").write_text("the page")
    (tmp_path / "secret.html").write_text("not for you")
    robot = simulate_site.build("http://127.0.0.1:9")
    window = Window(robot, pages)
    window.start()
    yield window
    window.stop()
    robot.close()


def ask(window, method, path, *, key="", host=None, body=None):
    connection = http.client.HTTPConnection(window.host, timeout=5)
    connection.request(method, path, body, {"X-Key": key, "Host": host or window.host})
    answer = connection.getresponse()
    return answer.status, answer.read()


def press(window, what, **more):
    return ask(window, "POST", "/do", key=window.key, body=json.dumps({"do": what, **more}))[0]


def until(check):
    end = time.monotonic() + 5
    while not check() and time.monotonic() < end:
        time.sleep(0.02)
    assert check()


def test_the_page_works_the_button_and_the_dial(window):
    robot = window.robot
    assert ask(window, "GET", f"/?key={window.key}") == (200, b"the page")
    assert press(window, "press") == 204 and robot.button.pressed
    assert press(window, "release") == 204 and not robot.button.pressed
    assert press(window, "turn", clicks=-3) == 204
    assert robot.dial._source.turned() == -3
    assert press(window, "push") == 204 and robot.dial._source.is_pressed()
    assert press(window, "let-go") == 204 and not robot.dial._source.is_pressed()


def test_another_website_cannot_open_the_microphone(window):
    wish = json.dumps({"do": "press"})
    assert ask(window, "POST", "/do", body=wish)[0] == 403
    assert ask(window, "POST", "/do", key="guess", body=wish)[0] == 403
    assert ask(window, "POST", "/do", key=window.key, host="evil.example", body=wish)[0] == 403
    assert ask(window, "GET", "/")[0] == 403
    assert ask(window, "GET", "/live")[0] == 403
    assert not window.robot.button.pressed


@pytest.mark.parametrize(
    "body", ["", "no", "[]", "{}", '{"do": "explode"}', '{"do": "turn", "clicks": "x"}']
)
def test_nonsense_is_refused(window, body):
    assert ask(window, "POST", "/do", key=window.key, body=body)[0] == 400


@pytest.mark.parametrize(
    "path", ["/../secret.html", "/..%2fsecret.html", "/none.js", "/sub/index.html"]
)
def test_only_the_pages_are_served(window, path):
    assert ask(window, "GET", path)[0] == 404


def test_the_screens_show_the_pixels_of_the_firmware(window):
    eyes = window.robot.eyes
    until(lambda: eyes.left.last_image is not None)
    eyes.stop()
    eyes.set_state("menu", left="Volume", right="70%")
    eyes.draw()
    left, right = (base64.b64decode(eye) for eye in window.picture()["eyes"])
    assert left == eyes.left.last_image.tobytes() and len(left) == 128 * 64 // 8
    assert left != right
    eyes.set_power("off")
    assert window.picture()["eyes"] == ["", ""]


def test_closing_the_page_lets_go_and_stops_yamper(window, monkeypatch):
    monkeypatch.setattr(simulate_window, "BEAT_SECONDS", 0.05)
    monkeypatch.setattr(simulate_window, "GONE_SECONDS", 0.2)
    connection = http.client.HTTPConnection(window.host, timeout=5)
    connection.request("GET", f"/live?key={window.key}")
    live = connection.getresponse()
    assert live.readline().startswith(b'data: {"eyes"')
    press(window, "press")
    live.close()
    connection.close()
    until(lambda: not window.robot.button.pressed)
    until(lambda: not window.robot.running)


def test_a_page_that_reloads_keeps_yamper_on(window, monkeypatch):
    monkeypatch.setattr(simulate_window, "GONE_SECONDS", 0.2)
    window._came()
    window._went()
    window._came()
    time.sleep(0.4)
    assert window.robot.running


@pytest.mark.parametrize(("sound", "blocked"), [(0, True), (3, False)])
def test_a_microphone_that_is_not_allowed_is_noticed(monkeypatch, sound, blocked):
    def listen(self, keep_going):
        for _ in range(10):
            keep_going(np.full(160, sound, dtype=np.int16))

    monkeypatch.setattr(SoundDeviceMicrophone, "listen", listen)
    microphone = CheckedMicrophone()
    microphone.listen(lambda _chunk: True)
    assert microphone.blocked is blocked


def test_the_same_yamper_runs_only_once(tmp_path, monkeypatch):
    monkeypatch.setenv("YAMPER_STATE_DIR", str(tmp_path))
    first = simulate_site._only_one()
    assert first and simulate_site._only_one() is None
    first.close()
    second = simulate_site._only_one()
    assert second
    second.close()
