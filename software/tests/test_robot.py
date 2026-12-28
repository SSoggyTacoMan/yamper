import threading
import time
from types import SimpleNamespace

import pytest
from yamper import battery, menu, network, service
from yamper import robot as robot_module
from yamper.simulate import SimBattery
from yamper.timers import ALARM, REMINDER

from tests.fakes import make_robot


@pytest.fixture
def robot():
    robot = make_robot()
    yield robot
    robot.light.close()


def test_first_start_introduces_itself_and_learns_the_name():
    robot = make_robot(greeted=False)
    robot.tick()
    assert "What's your name?" in robot.ai.spoken[0]
    assert robot.skills.handle("Sam").speech.startswith("Nice to meet you, Sam")
    assert robot.settings.owner_name == "Sam"
    robot.light.close()


def test_restart_right_after_talking_is_silent():
    robot = make_robot(greeted=False)
    robot.memory.note_interaction("hello")
    robot.tick()
    assert robot.ai.spoken == []
    robot.light.close()


def test_dims_falls_asleep_and_wakes_by_tap(robot):
    clock = robot.test.clock
    robot.tick()
    assert robot.eyes.power == "on"
    clock.advance(61)
    robot.tick()
    assert robot.eyes.power == "dim"
    clock.advance(240)
    robot.tick()
    assert robot.asleep and robot.eyes.state == "asleep"
    clock.advance(10)
    robot.tick()
    assert robot.eyes.power == "off"
    assert not robot.eyes.left.powered and not robot.eyes.right.powered

    robot.button.tap()
    robot.button.wait_for_press(0)
    robot.on_press()
    assert not robot.asleep and robot.eyes.power == "on"
    assert robot.eyes.state == "waking"
    assert robot.ai.transcribed == []  # the tap that wakes does not start a recording


def test_idle_shutdown_is_off_by_default_and_can_be_cancelled(robot):
    clock = robot.test.clock
    clock.advance(24 * 3600)
    robot.tick()
    assert robot.test.power.calls == []

    robot.settings.set("idle_shutdown_minutes", 10)
    robot.touch()
    clock.advance(601)
    robot.button.tap()
    robot.tick()
    assert robot.test.power.calls == []
    assert "power_off" in robot.eyes.states
    clock.advance(601)
    robot.tick()
    assert robot.test.power.calls == ["shutdown"]
    assert not robot.running


def test_idle_shutdown_waits_for_timers_and_the_charger():
    robot = make_robot(battery=SimBattery(50, plugged=True))
    robot.settings.set("idle_shutdown_minutes", 1)
    robot.tick()
    robot.test.clock.advance(300)
    robot.tick()
    assert robot.test.power.calls == []
    robot.battery_watcher.battery.plugged = False
    robot.timers.add_countdown(3600)
    robot.tick()
    robot.test.clock.advance(300)
    robot.tick()
    assert robot.test.power.calls == []
    robot.light.close()


def test_low_battery_is_announced_once_and_critical_powers_off():
    robot = make_robot(
        battery=SimBattery(readings=[(15, False), (14, False), (4, False), (3, False)])
    )
    robot.tick()
    robot.tick()
    assert robot.ai.spoken == [battery.LOW_BATTERY_LINE]
    robot.tick()
    assert robot.test.power.calls == []  # one strange reading is not enough
    robot.tick()
    assert robot.ai.spoken[-1] == battery.CRITICAL_BATTERY_LINE
    assert robot.test.power.calls == ["shutdown"]
    robot.light.close()


def test_refused_critical_shutdown_is_retried_but_said_once():
    robot = make_robot(battery=SimBattery(3))
    robot.test.power.answers = [False, True]
    for _ in range(3):
        robot.tick()
    assert robot.test.power.calls == ["shutdown", "shutdown"]
    assert robot.ai.spoken.count(battery.CRITICAL_BATTERY_LINE) == 1
    robot.light.close()


def test_plugging_in_wakes_and_shows_the_charge():
    source = SimBattery(40)
    robot = make_robot(battery=source)
    robot.tick()
    robot.sleep()
    source.plugged = True
    robot.tick()
    assert not robot.asleep
    assert robot.eyes.state == "charging"
    robot.light.close()


@pytest.mark.parametrize(
    ("kind", "label", "line"),
    [(ALARM, "", "Time's up!"), (REMINDER, "feed the cat", "Reminder: feed the cat.")],
)
def test_timer_rings_while_asleep_until_the_button(kind, label, line):
    robot = make_robot()
    robot.timers.add_countdown(400, kind, label)
    robot.tick()
    robot.sleep()
    robot.test.clock.advance(401)
    threading.Timer(0.2, robot.button.tap).start()
    robot.tick()
    assert not robot.asleep
    assert "alarm" in robot.eyes.states
    assert robot.ai.spoken == [line]
    assert robot.light.pattern == "off"
    assert robot.timers.pending == []
    robot.light.close()


def test_unanswered_timer_stops_by_itself(robot, monkeypatch):
    monkeypatch.setattr(robot_module, "RING_SECONDS", 0.1)
    robot.timers.add_countdown(5)
    robot.test.clock.advance(6)
    robot.tick()
    assert robot.stats.summary()["totals"]["missed_timers"] == 1


def test_offline_and_missing_key_show_between_normal_eyes(robot):
    robot.net.state = "offline"
    shown = set()
    for _ in range(40):
        robot.test.clock.advance(1)
        robot.touch()
        robot.tick()
        shown.add(robot.eyes.state)
    assert shown == {"idle", "wifi_error"}

    robot.net.state = "online"
    robot.ai.has_chat_key = lambda: False
    shown = set()
    for _ in range(40):
        robot.test.clock.advance(1)
        robot.touch()
        robot.tick()
        shown.add(robot.eyes.state)
    assert shown == {"idle", "setup_needed"}

    robot.link = SimpleNamespace(code="K7M4", paired=False, asking=False, face="")
    robot.tick()
    assert robot.eyes.state == "words"
    assert robot.eyes.face.data == {"left": "K7", "right": "M4"}


def test_setup_hotspot_shows_how_to_connect(robot):
    robot.net.open_setup()
    robot.net.step()
    robot.tick()
    assert robot.eyes.state == "wifi_setup"
    assert robot.eyes.face.data["ssid"] == "Yamper Setup"


def test_a_new_yamper_asks_for_wifi_out_loud_and_follows_what_happens():
    robot = make_robot(greeted=False, online=False)
    net, eyes, spoken = robot.net, robot.eyes, []
    speak = robot.speak  # a line that is said again comes from the cache
    robot.speak = lambda line, **options: spoken.append(line) or speak(line, **options)
    robot.test.clock.advance(21)
    net.step()
    robot.tick()
    robot.tick()
    assert spoken == ["Hi! I'm awake! First I need your WiFi.", menu.WIFI_LINE]
    robot.tick()
    assert len(spoken) == 2 and eyes.state == "wifi_setup"

    for count in (1, 2):  # the same mistake twice is told twice
        net.connect("Home", "wrong-password")
        net.step()
        robot.tick()
        assert spoken[-1].startswith("That password is not right") and len(spoken) == 2 + count
    shown = set()
    for _ in range(8):
        robot.test.clock.advance(1)
        robot.tick()
        shown.add((eyes.state, eyes.face.data.get("text")))
    assert shown == {("wifi_error", "wrong password"), ("wifi_setup", None)}

    net._become(network.CONNECTING)
    robot.tick()
    assert eyes.state == "wifi_try"
    net._become(network.SETUP)
    net.connect("Home", "good-password")
    net.step()
    robot.tick()
    robot.tick()
    assert spoken[-1] == "It works, I'm online! Now look at my website." and len(spoken) == 5
    robot.light.close()


def test_a_router_that_fails_later_gets_no_speech(robot):
    robot.test.clock.advance(3600)
    robot.net.open_setup()
    robot.net.step()
    robot.tick()
    assert robot.ai.spoken == [] and robot.eyes.state == "wifi_setup"


def test_wifi_without_internet_is_told(robot):
    robot.net.open_setup()
    robot.net.step()
    robot.tick()
    robot.net._wifi.internet_ok = lambda: False
    robot.net.connect("Hotel", "")
    robot.net.step()
    robot.tick()
    assert robot.ai.spoken[-1] == "I'm on the WiFi, but it has no internet."


def test_forget_everything_leaves_no_trace(robot, tmp_path):
    robot.settings.set("owner_name", "Sam")
    robot.memory.remember("Sam lives with a cat called Tom")
    robot.timers.add_countdown(600, REMINDER, "call Sam")
    robot.voice.synthesize("Hello Sam", common=True)
    robot.conversation.history = [{"role": "user", "content": "I am Sam"}]
    robot.forget_everything()
    robot.save()
    assert robot.conversation.history == []
    for path in (tmp_path / "state").rglob("*"):
        if path.is_file():
            assert b"Sam" not in path.read_bytes(), path
    assert not list((tmp_path / "state").rglob("*.wav"))


def test_jobs_run_in_the_main_loop_and_report_errors(robot):
    fine, broken = robot.submit(lambda: 7), robot.submit(lambda: 1 / 0)
    robot.tick()
    assert fine.result(0) == 7
    with pytest.raises(ZeroDivisionError):
        broken.result(0)


def test_slow_speech_keeps_the_watchdog_alive_and_a_press_interrupts(robot):
    beats = []
    robot.watchdog.alive = lambda: beats.append(1)
    waiting = threading.Event()

    def slow(text, voice="", rate=1.0, feeling=""):
        waiting.wait(5)
        raise RuntimeError("too late")

    robot.ai.speak = slow
    threading.Timer(0.3, robot.button.tap).start()
    started = time.monotonic()
    robot.say("This takes long")
    assert time.monotonic() - started < 2
    assert len(beats) >= 3
    assert robot._pressed  # the main loop starts a conversation with this press
    waiting.set()


def test_run_stops_cleanly_and_restart_uses_the_exit_code(robot):
    threading.Timer(0.2, lambda: robot.submit(robot.restart)).start()
    robot.button.wait_for_press = lambda timeout=None: time.sleep(0.01)
    assert robot.run() == service.RESTART_EXIT_CODE
    assert robot.eyes.states[-1] == "goodbye"
    assert robot.button.cleaned
    assert robot.eyes.left.last_image.getbbox() is None


def test_volume_and_brightness_take_effect_at_once(robot):
    robot.settings.set("brightness", 30)
    assert robot.eyes.left.brightness == 30
    robot.settings.set("sounds", True)
    robot.settings.set("volume", 20)
    assert robot.eyes.state == "level" and robot.eyes.face.data == {"percent": 20}
    deadline = time.monotonic() + 5
    while not robot.voice.speaker.gains and time.monotonic() < deadline:
        time.sleep(0.01)
    assert robot.voice.speaker.gains[-1] == pytest.approx(0.04)
