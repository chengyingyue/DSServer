from __future__ import annotations

import asyncio
import json

import httpx

from dsserver import app as app_module
from dsserver.app import create_app

from .conftest import FakeTokenCounter, client_for


def test_heartbeat_interval_default():
    assert app_module.HEARTBEAT_INTERVAL == 5.0


def _slow_handler(delay: float):
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(delay)
        body = {
            "model": "test-model",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "ok"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }
        return httpx.Response(
            200, stream=httpx.ByteStream(json.dumps(body).encode())
        )

    return handler


async def test_heartbeat_prints_while_waiting_on_upstream(
    config, capsys, monkeypatch
):
    monkeypatch.setattr(app_module, "HEARTBEAT_INTERVAL", 0.01)
    app = create_app(
        config,
        upstream_transport=httpx.MockTransport(_slow_handler(0.08)),
        token_counter=FakeTokenCounter(),
    )
    async with client_for(app) as client:
        await client.post(
            "/chat/completions",
            json={"messages": [{"role": "user", "content": "Hi"}]},
        )

    out = capsys.readouterr().out
    lines = [line for line in out.splitlines() if "[wait]" in line]
    assert lines, out
    assert all("upstream pending" in line for line in lines)
    assert any("est=1" in line for line in lines)
    # A successful chat summary follows the heartbeats.
    assert "[chat]" in out
    assert "status=200" in out


async def test_heartbeat_label_includes_model_and_est(config, capsys, monkeypatch):
    monkeypatch.setattr(app_module, "HEARTBEAT_INTERVAL", 0.01)
    app = create_app(
        config,
        upstream_transport=httpx.MockTransport(_slow_handler(0.08)),
        token_counter=FakeTokenCounter(),
    )
    async with client_for(app) as client:
        await client.post(
            "/chat/completions",
            json={
                "model": "gemini-3-flash",
                "messages": [{"role": "user", "content": "Hi"}],
            },
        )

    out = capsys.readouterr().out
    lines = [line for line in out.splitlines() if "[wait]" in line]
    assert lines
    assert "gemini-3-flash" in lines[0]
    assert "est=1" in lines[0]


async def test_heartbeat_stops_after_response(config, capsys, monkeypatch):
    monkeypatch.setattr(app_module, "HEARTBEAT_INTERVAL", 0.01)
    app = create_app(
        config,
        upstream_transport=httpx.MockTransport(_slow_handler(0.06)),
        token_counter=FakeTokenCounter(),
    )
    async with client_for(app) as client:
        await client.post(
            "/chat/completions",
            json={"messages": [{"role": "user", "content": "Hi"}]},
        )

    first = capsys.readouterr().out
    assert "[wait]" in first

    await asyncio.sleep(0.05)
    # The cancelled heartbeat task must not keep printing after the response.
    assert "[wait]" not in capsys.readouterr().out
