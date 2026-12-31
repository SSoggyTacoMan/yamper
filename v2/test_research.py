"""Unit tests for research tool permissions, budgets and cancellation."""

from threading import Event
from unittest.mock import Mock

from yamper.apps import MAX_ROUNDS, THINK, ToolCall
from yamper.toolbox import RESEARCH, SEARCH

from .companion import Command
from .research import Research


def make_pup():
    pup = Mock()
    pup.messages.return_value = [{"role": "user", "content": "question"}]
    return pup


def test_lookup_requires_a_question_without_calling_the_provider():
    ai = Mock()
    research = Research(ai)

    assert research.lookup({"question": "  "}) == {"problem": "Missing question."}
    ai.search.assert_not_called()
    assert research.reports == []


def test_lookup_uses_quick_search_and_bounds_the_returned_report():
    ai = Mock()
    sources = [(f"Source {index}", f"https://example.org/{index}") for index in range(7)]
    ai.search.return_value = ("x" * 1600, sources)
    research = Research(ai)

    result = research.lookup({"question": "  Utrecht  "})

    assert result == {
        "found": "x" * 1500,
        "sources": [f"Source {index}" for index in range(5)],
    }
    ai.search.assert_called_once_with("Utrecht", SEARCH, deep=False)
    assert research.reports == [("Utrecht", "x" * 1600, sources)]


def test_deep_lookup_uses_the_research_tool():
    ai = Mock()
    ai.search.return_value = ("answer", [])
    research = Research(ai)

    assert research.lookup({"question": "Compare sources"}, deep=True) == {
        "found": "answer",
        "sources": [],
    }
    ai.search.assert_called_once_with("Compare sources", RESEARCH, deep=True)


def test_stream_disables_tools_when_providers_cannot_supply_them():
    ai = Mock()
    ai.can_search.return_value = False
    ai.can_think.return_value = False
    ai.stream.return_value = iter(["answer"])
    pup = make_pup()

    result = list(Research(ai, web=True, think=True).stream(pup, "question", Event()))

    assert result == ["answer"]
    assert ai.stream.call_args.args[1] is None


def test_stream_caps_parallel_web_calls_and_feeds_results_back():
    ai = Mock()
    ai.can_search.return_value = True
    ai.search.return_value = ("found", [])
    ai.stream.side_effect = [
        iter([ToolCall(str(index), "web_search", {"question": f"q{index}"}) for index in range(5)]),
        iter(["done"]),
    ]
    pup = make_pup()
    messages = pup.messages.return_value

    result = list(Research(ai, web=True).stream(pup, "question", Event()))

    assert result[-1] == "done"
    assert result.count(Command("work", "searching")) == MAX_ROUNDS
    assert ai.search.call_count == MAX_ROUNDS
    assert [call.args[0] for call in ai.search.call_args_list] == ["q0", "q1", "q2"]
    assert ai.stream.call_count == 2
    assert ai.stream.call_args_list[1].args[1] is None
    tool_messages = [message for message in messages if message["role"] == "tool"]
    assert [message["tool_call_id"] for message in tool_messages] == ["0", "1", "2"]


def test_think_tool_escalates_once_and_then_uses_the_deep_model():
    ai = Mock()
    ai.can_think.return_value = True
    ai.stream.side_effect = [iter([ToolCall("1", THINK, {})]), iter(["deep answer"])]
    pup = make_pup()

    result = list(Research(ai, think=True).stream(pup, "question", Event()))

    assert result == [Command("work", "thinking"), "deep answer"]
    assert [call.kwargs["deep"] for call in ai.stream.call_args_list] == [False, True]
    first_tools = ai.stream.call_args_list[0].args[1]
    assert first_tools[0]["function"]["name"] == THINK
    assert ai.stream.call_args_list[1].args[1] is None


def test_stream_stops_when_cancelled_between_provider_parts():
    ai = Mock()
    cancelled = Event()

    def parts():
        yield "before"
        cancelled.set()
        yield "after"

    ai.stream.side_effect = lambda *args, **kwargs: parts()

    result = list(Research(ai).stream(make_pup(), "question", cancelled))

    assert result == ["before"]
