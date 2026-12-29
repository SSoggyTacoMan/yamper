"""Bounded V1 model tools. Optional read-only household tools."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from threading import Event

from yamper.apps import (
    MAX_ROUNDS,
    THINK,
    THINK_TOOL,
    Apps,
    OwnTool,
    Tool,
    ToolCall,
    assistant_message,
    tool_message,
)
from yamper.providers import AI
from yamper.toolbox import RESEARCH, SEARCH

from .companion import Command, Companion
from .dashboard import Dashboard


@dataclass
class Research:
    ai: AI
    web: bool = False
    think: bool = False
    dashboard: Dashboard | None = None
    reports: list[tuple[str, str, list[list[str]]]] = field(default_factory=list)

    def lookup(self, fields: dict[str, str], deep: bool = False) -> dict[str, object]:
        question = fields.get("question", "").strip()
        if not question:
            return {"problem": "Missing question."}
        text, sources = self.ai.search(question, RESEARCH if deep else SEARCH, deep=deep)
        self.reports.append((question, text, sources))
        return {"found": text[:1500], "sources": [title for title, _ in sources[:5]]}

    def stream(self, pup: Companion, text: str, cancelled: Event) -> Iterator[str | Command]:
        apps = Apps()
        if self.web and self.ai.can_search():
            fields = {"question": "A complete, specific question for the web"}
            apps.own = {
                "web_search": OwnTool(
                    Tool(
                        "",
                        "Look up current facts, weather, prices or news.",
                        fields,
                        {},
                        "searching",
                    ),
                    "Searching the web",
                    self.lookup,
                    self.ai.can_search,
                ),
                "research": OwnTool(
                    Tool(
                        "",
                        "Compare several web sources when asked for in-depth research. "
                        "Summarize key findings aloud. Reports last for this connection.",
                        fields,
                        {},
                        "reading",
                    ),
                    "Reading sources",
                    lambda data: self.lookup(data, True),
                    self.ai.can_search,
                ),
            }
        if self.dashboard:
            apps.own.update(self.dashboard.tools())
        messages = pup.messages(text, apps.prompt())
        able = self.think and self.ai.can_think()
        deep = False
        rounds = 0
        while not cancelled.is_set():
            tools = apps.schemas() if rounds < MAX_ROUNDS else []
            if able and not deep:
                tools.append(THINK_TOOL.schema(THINK))
            calls = []
            for part in self.ai.stream(messages, tools or None, deep=deep):
                if cancelled.is_set():
                    return
                if isinstance(part, ToolCall):
                    calls.append(part)
                else:
                    yield part
            if not calls or cancelled.is_set():
                return
            if able and not deep and any(call.name == THINK for call in calls):
                deep = True
                yield Command("work", "thinking")
                calls = [call for call in calls if call.name != THINK]
                if not calls:
                    continue
            if rounds >= MAX_ROUNDS:
                return
            # Bound cost even if a model requests many parallel lookups.
            calls = calls[: MAX_ROUNDS - rounds]
            rounds += len(calls)
            messages.append(assistant_message(calls))
            for call in calls:
                if cancelled.is_set():
                    return
                yield Command("work", apps.look(call))
                if cancelled.is_set():
                    return
                messages.append(tool_message(call, apps.use(call)))
                yield Command("work", "thinking")
