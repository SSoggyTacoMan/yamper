"""A smarter model, or more thinking, only for the questions that need it."""

from types import SimpleNamespace

import pytest
from yamper import apps, config, providers

from tests.fakes import make_robot

HARD = {"transcript": "plan my whole trip", "tool": {"name": apps.THINK}, "reply": "Go by train."}


def ask(thinking="auto", smarter=True, scripts=(HARD,)):
    robot = make_robot(scripts=list(scripts))
    robot.ai.smarter = smarter
    robot.settings.set("thinking", thinking)
    robot.conversation.run_text("please plan the whole trip for me")
    robot.light.close()
    return robot


def test_a_hard_question_goes_to_the_smarter_model_and_starts_fresh():
    robot = ask()
    assert robot.ai.deep == [False, True]
    assert robot.ai.messages[0] == robot.ai.messages[1]  # nothing about the handing over
    assert robot.conversation.last_reply == "Go by train."
    assert robot.stats.total("deep") == 1


def test_an_easy_question_asks_only_once():
    assert ask(scripts=[{"reply": "Four."}]).ai.deep == [False]


@pytest.mark.parametrize(
    ("thinking", "smarter", "deep"),
    [("deep", True, True), ("quick", True, False), ("auto", False, False), ("deep", False, False)],
)
def test_the_choice_of_the_owner_counts(thinking, smarter, deep):
    offered = []
    robot = make_robot()
    robot.ai.smarter = smarter
    robot.settings.set("thinking", thinking)

    def stream(messages, tools=None, *, deep=False):
        offered.append((deep, [tool["function"]["name"] for tool in tools or []]))
        yield "Yes."

    robot.ai.stream = stream
    robot.conversation.run_text("please plan the whole trip for me")
    robot.light.close()
    [(used, names)] = offered
    assert used == deep and apps.THINK not in names


def test_a_model_that_keeps_handing_over_is_stopped():
    robot = make_robot()
    robot.ai.smarter = True
    asked = []

    def stream(messages, tools=None, *, deep=False):
        asked.append(deep)
        yield apps.ToolCall("1", apps.THINK, {})

    robot.ai.stream = stream
    robot.conversation.run_text("please plan the whole trip for me")
    robot.light.close()
    assert asked == [False] + [True] * (apps.MAX_ROUNDS + 1)


@pytest.fixture
def ai(monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-real")
    monkeypatch.setattr(config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(config, "CHAT_MODEL", "")
    ai = providers.CloudAI()
    ai.seen = []

    class Stream(list):
        def close(self):
            pass

    def create(**options):
        ai.seen.append(options)
        delta = SimpleNamespace(content="Hi.", tool_calls=None)
        message = SimpleNamespace(content="Found.", annotations=[])
        choice = SimpleNamespace(delta=delta, message=message)
        if options.get("stream"):
            return Stream([SimpleNamespace(choices=[choice])])
        return SimpleNamespace(choices=[choice])

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    ai._client = lambda *_: client
    return ai


HAIKU, SONNET = config.BRAINS["everyday"], config.BRAINS["smart"]


@pytest.mark.parametrize(
    ("brain", "deep", "model", "effort"),
    [
        ("everyday", False, HAIKU, "low"),
        ("everyday", True, SONNET, "medium"),
        ("smart", False, SONNET, "low"),
        ("smart", True, SONNET, "medium"),
        ("free", True, config.BRAINS["free"], None),  # never to one that costs money
    ],
)
def test_which_model_and_how_long(ai, brain, deep, model, effort):
    ai.brain = lambda: brain
    assert list(ai.stream([{"role": "user", "content": "x"}], deep=deep)) == ["Hi."]
    [seen] = ai.seen
    assert seen["model"] == model
    assert seen.get("extra_body") == (effort and {"reasoning": {"effort": effort}})
    assert ai.can_think() == (brain != "free")


def test_a_model_of_your_own_is_left_alone(ai, monkeypatch):
    monkeypatch.setattr(config, "CHAT_MODEL", "someone/else")
    ai.brain = lambda: "everyday"
    list(ai.stream([{"role": "user", "content": "x"}]))
    assert not ai.can_think() and "extra_body" not in ai.seen[0]


def test_the_monthly_limit_also_stops_the_smarter_model(ai):
    ai.brain = lambda: "everyday"
    ai.account.over = lambda _limit: True
    assert not ai.can_think()


@pytest.mark.parametrize(
    ("thinking", "model", "effort"),
    [("auto", HAIKU, "medium"), ("quick", HAIKU, "low"), ("deep", SONNET, "medium")],
)
def test_research_thinks_longer(ai, thinking, model, effort):
    ai.brain, ai.thinking = lambda: "everyday", lambda: thinking
    ai.search("Why?", "Be short.")
    ai.search("Why?", "Be careful.", deep=True)
    quick, deep = ai.seen
    assert quick["model"] == HAIKU and quick["extra_body"]["reasoning"]["effort"] == "low"
    assert deep["model"] == model and deep["extra_body"]["reasoning"]["effort"] == effort
