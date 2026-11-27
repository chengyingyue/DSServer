from __future__ import annotations

from dsserver.failures import failure_records, format_failure
from dsserver.models import FAILURE_KIND, build_exchange, build_client_info


def _failure(ts: str, status: int, source: str) -> dict:
    return build_exchange(
        FAILURE_KIND,
        build_client_info({}, []),
        {"method": "POST", "path": "/v1beta/openai/chat/completions", "model": "gemini-3.6-flash"},
        {"status": status, "body": '{"error":{"message":"boom"}}', "source": source},
        {"latency_ms": 12, "upstream": "generativelanguage.googleapis.com"},
        ts=ts,
    ).to_dict()


def test_failure_records_filters_and_limits(config):
    records = [
        _failure("2026-11-27T00:00:00Z", 429, "local"),
        _failure("2026-11-27T00:01:00Z", 503, "upstream"),
    ]
    config.log_path.parent.mkdir(parents=True, exist_ok=True)
    config.log_path.write_text("\n".join(__import__("json").dumps(r) for r in records) + "\n", encoding="utf-8")

    selected = failure_records(config.log_path, limit=1)
    assert len(selected) == 1
    assert selected[0]["response"]["status"] == 503


def test_format_failure_shows_key_fields(config):
    text = format_failure(_failure("2026-11-27T00:00:00Z", 503, "upstream"))
    assert "upstream 503" in text
    assert "model=gemini-3.6-flash" in text
    assert "boom" in text
