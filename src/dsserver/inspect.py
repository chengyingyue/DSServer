from __future__ import annotations

import json
from typing import Any, Iterable

from .tokens import Counter, count_request, message_content

CHAT_KIND = "chat"


def select_records(
    records: Iterable[dict[str, Any]],
    *,
    ts: str | None = None,
    model: str | None = None,
    kind: str | None = None,
    last: int = 1,
) -> list[dict[str, Any]]:
    """Filter Facts Store records, then return the last `last` matches."""
    matches = []
    for record in records:
        if kind is not None and record.get("kind") != kind:
            continue
        if ts is not None and not str(record.get("ts") or "").startswith(ts):
            continue
        if model is not None and model not in str(
            (record.get("request") or {}).get("model") or ""
        ):
            continue
        matches.append(record)
    return matches[-max(1, last):]


def _arguments_text(messages: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        for call in message.get("tool_calls") or []:
            if not isinstance(call, dict):
                continue
            function = call.get("function")
            arguments = function.get("arguments") if isinstance(function, dict) else call.get("arguments")
            if isinstance(arguments, str):
                parts.append(arguments)
            elif arguments is not None:
                parts.append(json.dumps(arguments, ensure_ascii=False, sort_keys=True))
    return "\n".join(parts)


def _reasoning_text(messages: list[dict[str, Any]]) -> str:
    return "\n".join(
        str(message.get("reasoning"))
        for message in messages
        if isinstance(message, dict) and message.get("reasoning")
    )


def _metadata_text(messages: list[dict[str, Any]]) -> str:
    skip = {"role", "content", "reasoning", "tool_calls"}
    parts: list[str] = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        extra = {key: value for key, value in message.items() if key not in skip}
        if extra:
            parts.append(json.dumps(extra, ensure_ascii=False, sort_keys=True))
    return "\n".join(parts)


def token_breakdown(record: dict[str, Any], counter: Counter) -> dict[str, int]:
    """Estimate each part of a chat request with the configured counter."""
    request = record.get("request") or {}
    messages = request.get("messages") or []
    if not isinstance(messages, list):
        messages = []
    buckets: dict[str, int] = {}
    for role in ("system", "user", "assistant", "tool"):
        text = "\n".join(
            part
            for message in messages
            if isinstance(message, dict) and message.get("role") == role
            if (part := message_content(message))
        )
        buckets[role] = counter.count(text)
    buckets["tool_call_arguments"] = counter.count(_arguments_text(messages))
    buckets["tools_def"] = counter.count(
        json.dumps(request.get("tools"), ensure_ascii=False, sort_keys=True)
    )
    buckets["reasoning_field"] = counter.count(_reasoning_text(messages))
    buckets["other_metadata"] = counter.count(_metadata_text(messages))
    buckets["count_request"] = count_request(messages, counter, request.get("tools"))
    usage = (record.get("response") or {}).get("usage") or {}
    google = usage.get("prompt_tokens")
    if isinstance(google, int):
        buckets["google_prompt_tokens"] = google
        buckets["gap"] = google - buckets["count_request"]
    return buckets


def format_inspect(record: dict[str, Any], buckets: dict[str, int]) -> str:
    request = record.get("request") or {}
    response = record.get("response") or {}
    messages = request.get("messages") or []
    roles: dict[str, int] = {}
    if isinstance(messages, list):
        for message in messages:
            if isinstance(message, dict):
                role = str(message.get("role") or "?")
                roles[role] = roles.get(role, 0) + 1
    lines = [
        f"[{record.get('ts', '?')}] {record.get('kind', '?')} "
        f"model={request.get('model') or '?'} status={response.get('status', '?')}"
    ]
    lines.append("  messages: " + (", ".join(f"{name}={count}" for name, count in sorted(roles.items())) or "none"))
    lines.append(f"  tools: {len(request.get('tools') or [])}")
    lines.append("  token breakdown:")
    for name, value in buckets.items():
        lines.append(f"    {name}: {value:,}")
    return "\n".join(lines)
