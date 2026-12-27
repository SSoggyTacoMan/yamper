"""What Yamper knows and says about its limits."""

from datetime import UTC, datetime

import pytest
from yamper import config, openrouter
from yamper.chatgpt import ChatGPT
from yamper.robot import _dollars

from tests.fakes import make_robot


class Clock:
    now = 1_800_000_000.0

    def __call__(self):
        return self.now


def test_chatgpt_use_is_counted_per_day_and_week_and_survives_a_restart():
    clock = Clock()
    gpt = ChatGPT(now=clock)
    gpt.count()
    gpt.count()
    clock.now += 25 * 3600
    gpt.count()
    assert ChatGPT(now=clock).used() == [1, 3]
    clock.now += 6 * 24 * 3600
    assert gpt.used() == [0, 1]
    gpt.forget()
    assert gpt.used() == ChatGPT(now=clock).used() == [0, 0]


def test_openrouter_tells_today_and_the_month(monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-real")
    days = [datetime(2026, 12, 27, tzinfo=UTC)]
    account = openrouter.Account(
        request=lambda *_a, **_k: {"data": {"usage_monthly": 0.41, "usage_daily": 0.03}},
        today=lambda: days[0],
    )
    assert not account.known
    account.refresh()
    assert account.known and (account.used(), account.today()) == (0.41, 0.03)
    days[0] = datetime(2026, 12, 28, tzinfo=UTC)
    assert (account.used(), account.today()) == (0.41, 0.0)


@pytest.mark.parametrize(
    ("amount", "words"),
    [
        (0, "nothing"),
        (0.001, "less than a cent"),
        (0.01, "1 cent"),
        (0.41, "41 cents"),
        (0.999, "$1"),
        (5, "$5"),
        (7.5, "$7.50"),
    ],
)
def test_money_is_said_as_people_do(amount, words):
    assert _dollars(amount) == words


def test_it_says_what_it_knows_and_what_it_cannot_know(monkeypatch):
    robot = make_robot()
    assert "no brain" in robot.usage_line()
    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "sk-or-real")
    robot.settings.set("monthly_limit", 7.5)
    assert "$7.50 a month" in robot.usage_line() and "don't know yet" in robot.usage_line()
    robot.ai.account._request = lambda *_a, **_k: {"data": {"usage_monthly": 7.5}}
    robot.ai.account.refresh()
    assert "$7.50 of $7.50" in robot.usage_line() and "all of it" in robot.usage_line()
    robot.ai.gpt._data = {"refresh_token": "x"}
    robot.ai.gpt.count()
    robot.ai.plan_full = True
    line = robot.usage_line()
    assert line.startswith("I reached a limit") and "once in the last day" in line
    assert "doesn't tell me how much of your plan is left" in line
    assert robot.apps.own["my_usage"].run({}) == {"usage": line}
    robot.light.close()
