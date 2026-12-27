"""The web, research, Yamper's own tools, typing from the website, and docking."""

from types import SimpleNamespace

import pytest
from yamper import config, errors, providers
from yamper import robot as robot_module
from yamper.apps import ToolCall
from yamper.face import EMOTIONS, SCREENS, STATES, Face
from yamper.persona import EMOTIONS as SPOKEN
from yamper.state import JsonFile
from yamper.timers import REMINDER, TIMER
from yamper.toolbox import MAX_REPORTS, Reports

from tests.fakes import hold_to_talk, make_robot
from tests.test_conversation import SPEECH


@pytest.fixture
def robot():
    robot = make_robot()
    robot.tick()
    yield robot
    robot.light.close()


def use(robot, name, **arguments):
    return robot.apps.use(ToolCall("1", name, arguments))


# --- Searching ---


class Client:
    """Stands in for the OpenRouter client and keeps what was asked."""

    def __init__(self, content="Sunny.", notes=()):
        self.asked = {}
        message = SimpleNamespace(content=content, annotations=list(notes))
        answer = SimpleNamespace(choices=[SimpleNamespace(message=message)])
        create = lambda **options: self.asked.update(options) or answer  # noqa: E731
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))


def cite(url, title):
    return SimpleNamespace(url_citation=SimpleNamespace(url=url, title=title))


@pytest.fixture
def cloud(monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-real")
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    ai = providers.CloudAI()
    ai.brain = lambda: "everyday"
    return ai


def test_search_uses_the_web_and_returns_each_source_once(cloud):
    notes = [
        cite("https://a.example/1", "A"),
        cite("https://a.example/1", "A again"),
        cite("javascript:alert(1)", "bad"),
    ]
    client = Client(notes=notes)
    cloud._client = lambda *_: client
    text, sources = cloud.search("Will it rain?", "Be brief")
    assert text == "Sunny." and sources == [["A", "https://a.example/1"]]
    (tool,) = client.asked["tools"]
    assert tool["type"] == "openrouter:web_search" and tool["parameters"]["max_uses"] == 2
    cloud.search("Will it rain?", "Be thorough", deep=True)
    assert client.asked["tools"][0]["parameters"]["max_uses"] == 6
    cloud._client = lambda *_: Client(content="")
    with pytest.raises(errors.ServiceError):
        cloud.search("x", "y")


def test_search_costs_money_so_not_with_the_free_brain_or_over_the_limit(cloud, monkeypatch):
    assert cloud.can_search()
    cloud.brain = lambda: "free"
    assert not cloud.can_search()
    cloud.brain = lambda: "smart"
    monkeypatch.setattr(cloud.account, "over", lambda limit: True)
    assert not cloud.can_search()


def test_web_can_be_turned_off(robot):
    names = {schema["function"]["name"] for schema in robot.apps.schemas()}
    assert names == {"web_search", "research", "timer_set", "alarm_set", "my_usage", "remember"}
    robot.settings.set("web", False)
    names = {schema["function"]["name"] for schema in robot.apps.schemas()}
    assert names == {"timer_set", "alarm_set", "my_usage", "remember"}
    assert use(robot, "web_search", question="x") == "This is not possible."


def test_research_is_kept_and_told_shortly(robot):
    answer = use(robot, "research", question="Best e-bike")
    assert "The short answer is yes" in answer and "# Best" not in answer
    (report,) = robot.reports.items
    assert report["title"] == "Best e-bike" and report["sources"][0][1].startswith("https://")
    assert Reports().get(report["id"]) == report  # also after a restart
    robot.forget_everything()
    assert robot.reports.items == [] and Reports().items == []


def test_old_reports_make_room():
    reports = Reports()
    for number in range(MAX_REPORTS + 3):
        reports.add(f"Subject {number}", "x" * 20000, [])
    assert len(reports.items) == MAX_REPORTS and len(reports.items[0]["text"]) == 9000
    last = reports.items[-1]["id"]
    reports.remove(last)
    assert reports.get(last) is None
    assert reports.add("New", "x", [])["id"] > last  # an id is never used twice


@pytest.mark.parametrize(
    "stored",
    [
        {"items": 5, "last": "x"},
        {"items": [1, {"id": 1}, {"id": "1", "at": 1, "title": "t", "text": "x", "sources": []}]},
        {"items": [{"id": 1, "at": 1, "title": "t", "text": "x", "sources": [["only one"]]}]},
    ],
)
def test_a_damaged_file_with_reports_is_no_problem(stored, tmp_path):
    store = JsonFile(tmp_path / "reports.json")
    store.save(stored)
    reports = Reports(store=store)
    assert reports.items == [] and reports.add("New", "x", [])["id"] == 1


# --- Timers and remembering, when the model asks ---


def test_the_model_can_set_timers_and_remember(robot):
    assert "10 minutes" in use(robot, "timer_set", seconds="600", label="Pasta")
    assert "Set for" in use(robot, "alarm_set", time="2026-01-02T07:30", label="call mum")
    assert [(t.kind, t.label) for t in robot.timers.pending] == [
        (TIMER, "Pasta"),
        (REMINDER, "call mum"),
    ]
    assert "over" in use(robot, "alarm_set", time="2020-01-01T07:30")
    assert "too short" in use(robot, "timer_set", seconds="0")
    assert use(robot, "timer_set", seconds="soon") == "That did not work."
    use(robot, "remember", fact="my sister is called Noor")
    assert robot.memory.facts == ["my sister is called Noor"]


def test_eyes_show_what_it_is_doing():
    call = {"name": "web_search", "arguments": {"question": "weather"}}
    robot = make_robot(scripts=[{"transcript": "will it rain today", "tool": call, "reply": "No."}])
    hold_to_talk(robot, SPEECH)
    states = robot.eyes.states
    assert states.index("listening") < states.index("searching") < states.index("speaking")
    assert robot.ai.searched == ["weather"]
    robot.light.close()


# --- The conversation on the page ---


def test_typing_gives_an_answer_aloud_or_in_silence(robot):
    robot.ai.scripts = [{"reply": "[happy] Hi there. How are you?"}, {"reply": "Fine."}]
    robot.typed("good morning to you", True)
    said = [(who, text) for _, who, text, _ in robot.conversation.lines]
    assert said == [("you", "good morning to you"), ("yamper", "Hi there. How are you?")]
    assert robot.ai.spoken
    robot.ai.spoken.clear()
    robot.typed("and what about you then", False)
    assert robot.ai.spoken == [] and robot.conversation.lines[-1][2] == "Fine."
    assert not robot.voice.silent
    robot.conversation.forget()
    assert not robot.conversation.lines


def test_typing_goes_before_waiting_for_a_follow_up():
    robot = make_robot(scripts=[{"transcript": "tell me about the sky", "reply": "It is blue."}])
    asked = []
    real = robot.conversation._listen

    def listen(trigger):
        asked.append(trigger)
        robot.submit(lambda: None)  # while Yamper was still answering
        return real(trigger)

    robot.conversation._listen = listen
    hold_to_talk(robot, SPEECH)
    assert asked == ["press"]
    robot.light.close()


def test_wishes_and_place_reach_the_model(robot):
    robot.settings.set("wishes", "I am vegetarian. " * 60)
    assert len(robot.settings.wishes) == 600
    robot.ai.scripts = [{"reply": "Okay."}]
    robot.typed("suggest something for dinner", False)
    prompt = robot.ai.messages[-1][0]["content"]
    assert "I am vegetarian." in prompt and "on the go" in prompt


# --- Docked and on the go ---


@pytest.fixture
def docked(robot):
    robot.battery_watcher.battery.plugged = True
    robot.test.clock.advance(60)
    robot.tick()
    return robot


def test_docking_is_nice_and_leaving_is_cool(docked):
    assert docked.eyes.state == "charging" and "speaking" in docked.eyes.states
    docked.battery_watcher.battery.plugged = False
    docked.test.clock.advance(60)
    docked.tick()
    assert docked.eyes.face.emotion == "cool"


def test_the_dial_works_right_after_docking(robot):
    robot.battery_watcher.battery.plugged = True
    robot.test.clock.advance(60)
    robot.dial._source.press()
    robot.tick()
    assert robot._menu_wanted


def test_docked_it_is_a_clock_at_day_and_sleeps_at_night(docked):
    seen = set()
    for _ in range(100):
        docked.test.clock.advance(7)
        docked.tick()
        seen.add(docked.eyes.state)
    assert not docked.asleep and {"clock", "idle"} <= seen
    docked.settings.set("when_docked", "sleep")
    docked.test.clock.advance(400)
    docked.tick()
    assert docked.asleep
    docked.settings.set("when_docked", "eyes")
    docked.wake(quiet=True)
    hour = docked.skills.now().hour
    docked.test.clock.advance((24 - hour + robot_module.DOCKED_HOURS[0] - 4) * 3600)
    docked.tick()
    assert docked.asleep and not docked.on_duty


def test_spinning_the_dial_makes_it_dizzy(robot):
    for _ in range(4):
        robot.dial._source.turn(4)
        robot.tick()
    assert robot.eyes.face.emotion == "dizzy"


def test_petting_goes_from_love_to_dizzy(robot):
    felt = []
    for _ in range(5):
        robot.pet()
        felt.append(robot.eyes.face.emotion)
    assert felt == ["love", "shy", "laughing", "dizzy", "dizzy"]


# --- The new faces ---


@pytest.mark.parametrize("name", sorted({*EMOTIONS, *STATES} - {"asleep", "goodbye"}))
def test_every_face_moves_and_stays_on_the_screen(name):
    face = Face(seed=2)
    face.set_state("speaking" if name in EMOTIONS else name, 0.0)
    face.set_emotion(name)
    pictures = set()
    for step in range(80):
        for eye in face.frame(step * 0.05):
            assert eye.size == (128, 64)
            pictures.add(eye.tobytes())
    assert len(pictures) > 3


def test_the_model_only_knows_faces_that_exist():
    assert set(SPOKEN) <= set(EMOTIONS) and not set(STATES) & set(SCREENS)
