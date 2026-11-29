from __future__ import annotations

import json

from dsserver.inspect import format_inspect, select_records, token_breakdown

from .conftest import FakeTokenCounter, stored_chat_response


def _record(ts: str, model: str = "flash", kind: str = "chat") -> dict:
    return {
        "id": ts,
        "ts": ts,
        "kind": kind,
        "request": {"method": "POST", "path": "/chat/completions", "model": model},
        "response": {"status": 200},
    }


def test_select_records_filters_and_returns_last_n():
    records = [
        _record("2026-11-28T10:00:00Z", "flash"),
        _record("2026-11-28T11:00:00Z", "other-model"),
        _record("2026-11-28T12:00:00Z", "flash"),
    ]
    assert select_records(records, ts="2026-11-28T1", model="flash", last=1) == [records[2]]
    assert select_records(records, kind="chat", last=2) == records[1:]
    assert select_records(records, ts="2026-11-27") == []


def test_token_breakdown_splits_reasoning_and_arguments():
    messages = [
        {"role": "system", "content": "rules"},
        {"role": "user", "content": "hello world"},
        {
            "role": "assistant",
            "content": None,
            "reasoning": "private thoughts",
            "tool_calls": [
                {"id": "1", "function": {"name": "Read", "arguments": "path alpha beta"}}
            ],
        },
        {"role": "tool", "content": "file contents here"},
    ]
    record = {
        "ts": "2026-11-29T00:00:00Z",
        "kind": "chat",
        "request": {"model": "flash", "messages": messages, "tools": []},
        "response": {"status": 200, **stored_chat_response("ok", {"prompt_tokens": 8})},
    }
    buckets = token_breakdown(record, FakeTokenCounter())

    assert buckets["system"] == 1
    assert buckets["user"] == 2
    assert buckets["reasoning_field"] == 2
    assert buckets["tool_call_arguments"] == 3
    assert buckets["other_metadata"] == 0
    assert buckets["count_request"] == 9  # 1 + 2 + 3 arguments + 3 tool result
    assert buckets["gap"] == -1  # Google Usage is authoritative; local may overcount


def test_token_breakdown_includes_tool_definitions():
    record = {
        "request": {
            "messages": [{"role": "user", "content": "hi"}],
            "tools": [{"type": "function", "function": {"name": "Read"}}],
        },
        "response": {},
    }
    buckets = token_breakdown(record, FakeTokenCounter())

    assert buckets["count_request"] > buckets["user"]
    assert "gap" not in buckets  # no Google Usage recorded


def test_format_inspect_shows_counts_and_breakdown():
    record = {
        "ts": "2026-11-29T00:00:00Z",
        "kind": "chat",
        "request": {
            "model": "flash",
            "messages": [{"role": "user", "content": "hi"}],
            "tools": [],
        },
        "response": {"status": 200},
    }
    text = format_inspect(record, token_breakdown(record, FakeTokenCounter()))

    assert "model=flash" in text
    assert "messages: user=1" in text
    assert "tools: 0" in text
    assert "count_request: 1" in text
