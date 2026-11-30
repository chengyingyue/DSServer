# 02 — Resolve a Pool name to a real model and record both

**Status:** resolved

When a chat request's `model` starts with `pool:` and matches a configured pool, choose a real member before admission and forwarding. Selection signal, in order:

1. RPD estimate for each member from the current day's Records in `data-gemini/exchanges.jsonl` (count of requests actually forwarded for that real model). Lower count wins.
2. The existing rolling-window TPM/RPM admission state for that member. More headroom wins.
3. Deterministic tie-break by the pool's configured member order.

Rewrite the forwarded request's `model` to the chosen real model; keep the virtual name available. `inject_thinking` (ADR 0008) runs after resolution and composes with it.

Persist both names in the Exchange Record: the requested `model` (virtual) and the resolved real model in a separate field. Rendering and diagnostics show both, so a reader can see which model actually answered. A Failure Record for a routed request also carries both.

An unprefixed real model is forwarded unchanged — no resolution, no rewriting — preserving ADR 0001 transparency.

Tests: a `pool:` name resolves to the member with fewest same-day Records; TPM headroom breaks ties; resolved model is written to the Record and shown in diagnostics; an unprefixed name passes through untouched; config-listed order breaks full ties deterministically.

Depends on: 01.
