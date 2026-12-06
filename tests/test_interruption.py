from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone

import httpx
import pytest

from dsserver import app as app_module
from dsserver.app import ActiveRequestRegistry, create_app
from dsserver.models import CHAT_KIND, FAILURE_KIND
from dsserver.pool import rpd_counts

from .conftest import FakeTokenCounter, client_for, read_records


def _chat_body() -> dict[str, object]:
    return {
        "id": "x",
        "object": "chat.completion",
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


def _slow_handler(delay: float = 10.0):
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(delay)
        return httpx.Response(200, stream=httpx.ByteStream(json.dumps(_chat_body()).encode()))

    return handler


def _app(config, *, watch: bool = False, delay: float = 10.0):
    return create_app(
        config,
        upstream_transport=httpx.MockTransport(_slow_handler(delay)),
        token_counter=FakeTokenCounter(),
        enable_disconnect_watch=watch,
    )


def test_registry_lifecycle():
    async def scenario() -> None:
        async def never() -> None:
            await asyncio.sleep(10)

        task = asyncio.create_task(never())
        registry = ActiveRequestRegistry()
        entry = registry.register(task, {"model": "gemini-3-flash", "stage": "waiting_headers"})

        public = registry.list()
        assert len(public) == 1
        assert public[0]["id"] == entry.id
        assert public[0]["model"] == "gemini-3-flash"
        assert public[0]["stage"] == "waiting_headers"
        assert isinstance(public[0]["elapsed_s"], float)

        assert registry.cancel(entry.id, reason="manual") is entry
        assert entry.stop_reason == "manual"
        with pytest.raises(asyncio.CancelledError):
            await task

        registry.unregister(entry.id)
        assert registry.list() == []
        assert registry.cancel(entry.id) is None

    asyncio.run(scenario())


async def test_active_endpoint_and_manual_stop(config):
    app = _app(config)
    async with client_for(app) as client:
        call = asyncio.create_task(
            client.post(
                "/chat/completions",
                json={"model": "gemini-3-flash", "messages": [{"role": "user", "content": "Hi"}]},
            )
        )
        active: list[dict[str, object]] = []
        for _ in range(100):
            response = await client.get("/api/active")
            active = response.json()["active"]
            if active:
                break
            await asyncio.sleep(0.01)

        assert len(active) == 1
        assert active[0]["model"] == "gemini-3-flash"
        assert active[0]["stage"] == "waiting_headers"
        assert active[0]["stop_reason"] is None

        started = time.monotonic()
        stopped = await client.post(f"/api/active/{active[0]['id']}/stop")
        assert stopped.status_code == 200
        assert stopped.json()["ok"] is True
        with pytest.raises(asyncio.CancelledError):
            await call
        # The whole point: stop now, not after the 600s upstream timeout.
        assert time.monotonic() - started < 1.0

        # The entry is gone once the request's done callback fires.
        for _ in range(100):
            remaining = (await client.get("/api/active")).json()["active"]
            if not remaining:
                break
            await asyncio.sleep(0.01)
        assert remaining == []

        missing = await client.post("/api/active/does-not-exist/stop")
        assert missing.status_code == 404

    records = read_records(config)
    failures = [record for record in records if record["kind"] == FAILURE_KIND]
    assert len(failures) == 1
    failure = failures[0]
    assert failure["response"]["status"] == 499
    assert failure["response"]["source"] == "upstream"
    assert failure["meta"]["interrupted"] is True
    assert failure["meta"]["interrupted_by"] == "manual"
    assert failure["meta"]["reached_upstream"] is True

    markers = [
        record
        for record in records
        if record["kind"] == CHAT_KIND and record["meta"].get("interrupted")
    ]
    assert len(markers) == 1
    assert "interrupted" in str(markers[0]["response"]["message"]["content"]).lower()
    assert markers[0]["meta"]["rpd_exempt"] is True


async def test_client_disconnect_stops_request(config, monkeypatch, capsys):
    # ASGITransport's receive blocks until the response is complete, so it
    # never reports an early hangup. Stub the Starlette probe instead: this
    # still exercises the real watcher -> Stop -> Record chain.
    async def disconnected(self) -> bool:
        return True

    monkeypatch.setattr(app_module, "DISCONNECT_GRACE_SECONDS", 0.0)
    monkeypatch.setattr("starlette.requests.Request.is_disconnected", disconnected)
    app = _app(config, watch=True)
    async with client_for(app) as client:
        with pytest.raises(asyncio.CancelledError):
            await client.post(
                "/chat/completions",
                json={"model": "gemini-3-flash", "messages": [{"role": "user", "content": "Hi"}]},
            )

    records = read_records(config)
    failures = [record for record in records if record["kind"] == FAILURE_KIND]
    assert failures
    assert failures[0]["meta"]["interrupted_by"] == "client"
    assert "[interrupted]" in capsys.readouterr().out


def test_interrupted_request_counts_once_toward_rpd():
    stamp = datetime.now(timezone.utc).isoformat()
    failure = {
        "kind": FAILURE_KIND,
        "ts": stamp,
        "request": {"model": "gemini-3-flash"},
        "response": {"status": 499, "source": "upstream", "body": "interrupted"},
        "meta": {"reached_upstream": True, "resolved_model": "gemini-3-flash"},
    }
    marker = {
        "kind": CHAT_KIND,
        "ts": stamp,
        "request": {"model": "gemini-3-flash"},
        "response": {"status": 499},
        "meta": {"rpd_exempt": True, "resolved_model": "gemini-3-flash"},
    }
    counts = rpd_counts([failure, marker], ("gemini-3-flash",))
    assert counts["gemini-3-flash"] == 1


async def test_gui_exposes_stop_panel(config):
    app = _app(config, delay=0.01)
    async with client_for(app) as client:
        html = (await client.get("/")).text
    assert 'id="section-active"' in html
    assert 'id="active-list"' in html


class _PacedByteStream(httpx.AsyncByteStream):
    """Yield SSE chunks one at a time so a poll can observe the live preview."""

    def __init__(self, chunks: list[bytes], pause: float) -> None:
        self._chunks = chunks
        self._pause = pause

    async def __aiter__(self):
        for chunk in self._chunks:
            await asyncio.sleep(self._pause)
            yield chunk

    async def aclose(self) -> None:
        return None


def _paced_sse_handler(chunks: list[bytes], pause: float):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            stream=_PacedByteStream(chunks, pause),
            headers={"content-type": "text/event-stream"},
        )

    return handler


async def test_active_endpoint_exposes_live_stream_preview(config):
    chunks = [
        b'data: {"choices":[{"index":0,"delta":{"role":"assistant","reasoning_content":"Think "}}]}\n\n',
        b'data: {"choices":[{"index":0,"delta":{"reasoning_content":"hard."}}]}\n\n',
        b'data: {"choices":[{"index":0,"delta":{"content":"Hello "}}]}\n\n',
        b'data: {"choices":[{"index":0,"delta":{"content":"world"}}]}\n\n',
        b"data: [DONE]\n\n",
    ]
    app = create_app(
        config,
        upstream_transport=httpx.MockTransport(_paced_sse_handler(chunks, 0.08)),
        token_counter=FakeTokenCounter(),
        enable_disconnect_watch=False,
    )
    request_body = {
        "model": "test-model",
        "stream": True,
        "messages": [{"role": "user", "content": "Hi"}],
    }
    async with client_for(app) as client:
        call = asyncio.create_task(client.post("/chat/completions", json=request_body))
        # Wait until at least one delta has landed and been surfaced.
        preview: dict[str, str] = {}
        for _ in range(100):
            active = (await client.get("/api/active")).json()["active"]
            if active and (active[0]["preview"]["content"] or active[0]["preview"]["reasoning"]):
                preview = active[0]["preview"]
                assert active[0]["stage"] == "streaming"
                break
            await asyncio.sleep(0.02)
        assert preview, "live preview never appeared"

        await call  # let the stream finish
        assert (await client.get("/api/active")).json()["active"] == []


def test_active_request_preview_rolls_and_splits_kinds():
    from dsserver.app import PREVIEW_LIMIT, ActiveRequest

    async def scenario() -> None:
        async def never() -> None:
            await asyncio.sleep(10)

        entry = ActiveRequest(
            id="x", task=asyncio.create_task(never()), meta={}, started=time.monotonic()
        )
        entry.feed_delta("reasoning", "reason-")
        entry.feed_delta("reasoning", "ing")
        entry.feed_delta("content", "answer")
        public = entry.public()
        assert public["preview"]["reasoning"] == "reason-ing"
        assert public["preview"]["content"] == "answer"

        entry.feed_delta("content", "x" * PREVIEW_LIMIT)
        assert len(entry.public()["preview"]["content"]) == PREVIEW_LIMIT

        for task in (entry.task,):
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    asyncio.run(scenario())


def test_active_request_public_exposes_token_counts():
    from dsserver.app import ActiveRequest

    async def scenario() -> None:
        async def never() -> None:
            await asyncio.sleep(10)

        entry = ActiveRequest(
            id="x",
            task=asyncio.create_task(never()),
            meta={"model": "m", "estimated_input_tokens": 42},
            started=time.monotonic(),
            counter=FakeTokenCounter(),
        )
        entry.feed_delta("reasoning", "think hard")
        entry.feed_delta("content", "the answer")
        public = entry.public()
        assert public["tokens"]["input"] == 42
        # FakeTokenCounter counts whitespace-separated words.
        assert public["tokens"]["output"] == 4  # "think hard the answer"

        entry.task.cancel()
        try:
            await entry.task
        except asyncio.CancelledError:
            pass

    asyncio.run(scenario())


def test_registry_passes_counter_to_entry():
    async def scenario() -> None:
        async def never() -> None:
            await asyncio.sleep(10)

        registry = ActiveRequestRegistry()
        counter = FakeTokenCounter()
        entry = registry.register(
            asyncio.create_task(never()),
            {"estimated_input_tokens": None},
            counter=counter,
        )
        assert entry.counter is counter
        entry.task.cancel()
        try:
            await entry.task
        except asyncio.CancelledError:
            pass

    asyncio.run(scenario())
