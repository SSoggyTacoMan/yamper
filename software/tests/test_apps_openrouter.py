"""Looking in apps, the login without sharing the key, and the monthly limit."""

import base64
import hashlib
import json
import urllib.parse
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from yamper import apps, config, errors, providers
from yamper.apps import TOOLS, Apps, ToolCall
from yamper.openrouter import Account, LoginError

from tests.fakes import hold_to_talk, make_robot
from tests.test_conversation import SPEECH


@pytest.fixture(autouse=True)
def fresh_config():
    config.reload()
    yield
    config.reload()


# --- Apps ---


def test_no_tool_can_send_change_or_delete():
    assert set(TOOLS) == {
        *("calendar_read", "calendar_add", "todo_read", "todo_add"),
        *("notes_find", "notes_read", "messages_read", "mail_read"),
        *("files_find", "files_read", "github_read", "issues_read"),
        *("music_read", "music_play", "music_control"),
    }
    text = json.dumps([tool.schema(name) for name, tool in TOOLS.items()])
    for word in ("attendee", "recipient", "guest", '"to"', "calendar_id"):
        assert word not in text


def test_only_connected_apps_are_offered_and_used():
    asked = []
    box = Apps(lambda name, arguments: asked.append((name, arguments)) or {"events": []})
    assert box.schemas() == [] and box.prompt() == ""
    box.connect(["todoist", "googlecalendar", "unknown"])
    assert box.connected == ("googlecalendar", "todoist")
    assert "cannot send" in box.prompt()
    assert box.use(ToolCall("1", "mail_read", {})) == "This is not possible."
    assert box.use(ToolCall("1", "gmail_send", {"to": "x"})) == "This is not possible."
    box.use(ToolCall("1", "calendar_add", {"title": "Dentist", "attendees": ["x@y.z"], "end": ""}))
    assert asked == [("calendar_add", {"title": "Dentist"})]


def test_an_app_that_fails_becomes_a_sentence(capsys):
    def broken(name, arguments):
        raise TimeoutError("secret words")

    box = Apps(broken)
    box.connect(["gmail"])
    assert "did not work" in box.use(ToolCall("1", "mail_read", {"search": "private"}))
    out = capsys.readouterr().out
    assert "secret" not in out and "private" not in out


def test_conversation_looks_in_the_calendar_and_answers():
    call = {"name": "calendar_read", "arguments": {"start": "a", "end": "b"}}
    script = {"transcript": "what's on today", "tool": call, "reply": "[happy] Free until three."}
    robot = make_robot(scripts=[script])
    doing = []

    def ask(name, arguments):
        doing.append(robot.apps.doing)
        return {"events": [{"title": "Swimming"}]}

    robot.apps._ask = ask
    robot.apps.connect(["googlecalendar"])
    hold_to_talk(robot, SPEECH)
    assert robot.ai.spoken[-1] == "Free until three."
    assert doing == ["Checking your calendar"] and robot.apps.doing == ""
    last = robot.ai.messages[-1]
    assert last[-1]["role"] == "tool" and "Swimming" in last[-1]["content"]
    assert "Swimming" not in json.dumps(robot.conversation.history)
    robot.light.close()


def test_a_model_that_only_uses_tools_is_stopped():
    robot = make_robot()
    robot.apps._ask = lambda *_: {}
    robot.apps.connect(["todoist"])
    asked = []

    def stream(messages, tools=None, *, deep=False):
        asked.append(1)
        yield ToolCall("1", "todo_read", {})

    robot.ai.stream = stream
    robot.conversation.run_text("tell me about my list of things")
    assert len(asked) == apps.MAX_ROUNDS + 1
    robot.light.close()


def test_tool_calls_are_put_together_from_pieces(monkeypatch):
    def part(index, number="", name="", arguments=""):
        function = SimpleNamespace(name=name, arguments=arguments)
        return SimpleNamespace(index=index, id=number, function=function)

    def chunk(content=None, calls=None):
        delta = SimpleNamespace(content=content, tool_calls=calls)
        return SimpleNamespace(choices=[SimpleNamespace(delta=delta)])

    class Stream(list):
        def close(self):
            pass

    pieces = Stream(
        [
            chunk("Let me look."),
            chunk(calls=[part(0, "c1", "todo_read", '{"fil')]),
            chunk(calls=[part(0, arguments='ter":"today"}'), part(1, "c2", "mail_read", "oops")]),
        ]
    )
    seen = {}

    def create(**options):
        seen.update(options)
        return pieces

    ai = providers.CloudAI()
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    ai._client = lambda *_: client
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-real")
    ai.brain = lambda: "everyday"
    result = list(ai.stream([{"role": "user", "content": "x"}], [{"type": "function"}]))
    assert result == [
        "Let me look.",
        ToolCall("c1", "todo_read", {"filter": "today"}),
        ToolCall("c2", "mail_read", {}),
    ]
    assert seen["model"] == "anthropic/claude-haiku-5.5" and seen["tools"]


# --- Logging in ---


class OpenRouter:
    def __init__(self):
        self.calls, self.usage, self.problem = [], 0.41, None
        self.now, self.day = 1000.0, datetime(2026, 12, 26, tzinfo=UTC)

    def __call__(self, path, body=None, key=""):
        self.calls.append((path, body, key))
        if self.problem:
            raise self.problem
        if path.endswith("/auth/keys"):
            return {"key": "sk-or-v1-new"}
        return {"data": {"usage_monthly": self.usage}}


@pytest.fixture
def router():
    return OpenRouter()


@pytest.fixture
def account(router):
    return Account(router, lambda: router.now, lambda: router.day)


def test_login_keeps_the_secret_and_the_key_on_yamper(router, account, capsys):
    url = account.start_login("https://yamper.ssoggy.com/back/ai?y=1")
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    assert (
        url.startswith("https://openrouter.ai/auth?") and query["code_challenge_method"] == "S256"
    )
    account.finish_login("the-code", query["state"])
    _, body, _ = router.calls[-1]
    digest = hashlib.sha256(body["code_verifier"].encode()).digest()
    assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == query["code_challenge"]
    assert body["code_verifier"] not in url
    assert config.OPENROUTER_API_KEY == "sk-or-v1-new" and account.connected
    assert config.TTS_PROVIDER == "openrouter"
    assert "sk-or" not in capsys.readouterr().out
    account.forget()
    assert not account.connected and config.TTS_PROVIDER == "free"


def test_login_refuses_strangers_old_links_and_failures(router, account):
    with pytest.raises(LoginError):
        account.finish_login("code", "state")
    account.start_login("https://yamper.ssoggy.com/back/ai")
    with pytest.raises(LoginError, match="not started here"):
        account.finish_login("code", "wrong")
    state = urllib.parse.parse_qs(account.start_login("https://x/").split("?")[1])["state"][0]
    router.now += 1000
    with pytest.raises(LoginError, match="too long"):
        account.finish_login("code", state)
    state = urllib.parse.parse_qs(account.start_login("https://x/").split("?")[1])["state"][0]
    router.problem = OSError("no")
    with pytest.raises(LoginError, match="did not accept"):
        account.finish_login("code", state)
    assert not account.connected


def test_a_refused_key_is_told_to_the_website(monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-old")
    ai = providers.CloudAI()

    def refuse(*_):
        raise errors.ServiceError(errors.AUTH, "llm")

    ai._stream = refuse
    with pytest.raises(errors.ServiceError):
        list(ai.stream([{"role": "user", "content": "x"}]))
    assert ai.refused
    ai.unblock()  # after logging in again
    assert not ai.refused


# --- The limit ---


def test_limit_stops_paid_answers_until_the_next_month(router, account, monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-real")
    monkeypatch.setattr(config, "TTS_PROVIDER", "openrouter")
    ai = providers.CloudAI(account=account)
    ai.brain, ai.limit = lambda: "everyday", lambda: 5.0
    account.refresh()
    assert account.used() == 0.41 and ai._available("llm")[0] == "openrouter"
    router.usage = 5.2
    account.refresh()
    assert account.used() == 0.41  # not asked again within a minute
    router.now += 61
    account.refresh()
    with pytest.raises(errors.ServiceError) as problem:
        list(ai.stream([{"role": "user", "content": "x"}]))
    assert problem.value.kind == errors.LIMIT and "this month" in problem.value.spoken
    assert "openrouter" not in ai._available("tts")  # the free voice takes over
    ai.brain = lambda: "free"
    assert ai._available("llm")[0] == "openrouter"
    ai.brain, router.day = (lambda: "smart"), datetime(2027, 1, 1, tzinfo=UTC)
    assert ai._available("llm")[0] == "openrouter"


def test_a_failed_check_keeps_the_last_amount(router, account, monkeypatch, capsys):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-real")
    router.usage = 6
    account.refresh()
    router.now, router.problem = router.now + 100, OSError("offline")
    account.refresh()
    assert account.over(5) and "sk-or" not in capsys.readouterr().out
