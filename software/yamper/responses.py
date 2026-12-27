"""OpenAI's Responses API, in the words that the rest of Yamper uses.

The other providers speak "chat completions". A ChatGPT plan only works with this newer
form, and only with a part of it: always streaming, nothing stored, no length limit, and
Yamper's own tools together in one group.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from . import errors
from .apps import ToolCall
from .errors import ServiceError, classify

GROUP = "yamper"
KINDS = {
    "subscription_sharing_usage_limit_exceeded": errors.PLAN,
    "subscription_sharing_user_not_eligible": errors.NOT_ALLOWED,
    "subscription_sharing_route_not_supported": errors.NOT_ALLOWED,
    "chatpass_v2_scope_not_authorized": errors.NOT_ALLOWED,
    "chatpass_v2_invalid_authorization_context": errors.NOT_ALLOWED,
    "subscription_sharing_usage_unavailable": errors.UNAVAILABLE,
    "subscription_sharing_user_unavailable": errors.UNAVAILABLE,
    "subscription_sharing_unsupported_capability": errors.BAD_REQUEST,
    "subscription_sharing_invalid_user": errors.AUTH,
}


def request(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> dict[str, Any]:
    """The same conversation, as this API wants it."""
    instructions: list[str] = []
    items: list[dict[str, Any]] = []
    for message in messages:
        role, content = message["role"], message.get("content") or ""
        if role == "system" and not items:
            instructions.append(content)
        elif role == "system":
            items.append({"role": "developer", "content": content})
        elif role == "tool":
            call = {"type": "function_call_output", "call_id": message["tool_call_id"]}
            items.append({**call, "output": content})
        elif message.get("tool_calls"):
            items.extend(
                {
                    "type": "function_call",
                    "call_id": call["id"],
                    "namespace": GROUP,
                    "name": call["function"]["name"],
                    "arguments": call["function"]["arguments"],
                }
                for call in message["tool_calls"]
            )
        else:
            items.append({"role": role, "content": content})
    body: dict[str, Any] = {"input": items, "store": False, "stream": True}
    if instructions:
        body["instructions"] = "\n\n".join(instructions)
    if tools:
        own = [{"type": "function", **tool["function"], "strict": False} for tool in tools]
        about = "What Yamper can do itself"
        body["tools"] = [{"type": "namespace", "name": GROUP, "description": about, "tools": own}]
    return body


def read(stream: Any, sources: dict[str, str] | None = None) -> Iterator[str | ToolCall]:
    """The answer in pieces, then what it wants to look up. Fills ``sources`` with websites."""
    calls: list[ToolCall] = []
    try:
        for event in stream:
            kind = getattr(event, "type", "")
            if kind == "response.output_text.delta":
                yield event.delta
            elif kind == "response.output_item.done":
                item = event.item
                if item.type == "function_call":
                    calls.append(ToolCall(item.call_id, item.name, _arguments(item.arguments)))
                elif item.type == "message" and sources is not None:
                    _collect(item, sources)
            elif kind == "response.failed":
                raise _failed(getattr(event.response.error, "code", None))
            elif kind == "error":
                raise _failed(getattr(event, "code", None))
            elif kind in ("response.completed", "response.incomplete"):
                break
        else:
            raise ServiceError(errors.UNAVAILABLE, "chatgpt", "the answer stopped halfway")
    finally:
        stream.close()
    yield from calls


def _arguments(text: str) -> dict[str, Any]:
    try:
        values = json.loads(text or "{}")
    except ValueError:
        return {}
    return values if isinstance(values, dict) else {}


def _collect(item: Any, sources: dict[str, str]) -> None:
    for part in item.content:
        for note in getattr(part, "annotations", None) or []:
            address = str(getattr(note, "url", "") or "")
            if address.startswith("https://"):
                sources.setdefault(address[:500], str(getattr(note, "title", "") or address)[:160])


def _failed(code: Any) -> ServiceError:
    code = code if isinstance(code, str) else ""
    if code == "rate_limit_exceeded":
        return ServiceError(errors.RATE_LIMIT, "chatgpt", code)
    return ServiceError(KINDS.get(code, errors.UNAVAILABLE), "chatgpt", code)


def translate(exc: BaseException) -> ServiceError:
    """What went wrong before an answer started."""
    if isinstance(exc, ServiceError):
        return exc
    error, code = classify(exc, "chatgpt"), getattr(exc, "code", None)
    if isinstance(code, str) and code in KINDS:
        error.kind, error.detail = KINDS[code], code
    elif getattr(exc, "status_code", None) == 403:
        error.kind = errors.NOT_ALLOWED  # a rule, such as the country; logging in does not help
    return error
