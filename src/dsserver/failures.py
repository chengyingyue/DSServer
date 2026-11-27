from __future__ import annotations

from typing import Any

from .models import FAILURE_KIND
from .store import read_records

DEFAULT_LIMIT = 20


def failure_records(path: Any, limit: int = DEFAULT_LIMIT) -> list[dict[str, Any]]:
    """Return the most recent failure Records from the Facts Store."""
    matches = [record for record in read_records(path) if record.get("kind") == FAILURE_KIND]
    return matches[-max(1, limit):]


def format_failure(record: dict[str, Any]) -> str:
    request = record.get("request") or {}
    response = record.get("response") or {}
    meta = record.get("meta") or {}
    source = response.get("source", "?")
    lines = [
        f"[{record.get('ts', '?')}] {source} {response.get('status', '?')} "
        f"model={request.get('model') or '?'} path={request.get('path') or '?'}"
    ]
    if meta.get("limit_dimension"):
        lines.append(f"  limit: {meta['limit_dimension']} retry_after={meta.get('retry_after', '?')}s")
    if meta.get("estimated_input_tokens") is not None:
        lines.append(f"  estimated_input_tokens: {meta['estimated_input_tokens']:,}")
    body = response.get("body")
    if body:
        lines.append(f"  body: {body}")
    return "\n".join(lines)
