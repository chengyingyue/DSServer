# 03 — Retry local walls inside the Bridge, pass upstream errors through

**Status:** resolved

For a request that resolved through a Pool:

- If the chosen member is rejected by the Bridge's **local** TPM/RPM admission, try the next eligible member in the pool (same selection signal, excluding members already tried) before forwarding. The Client receives a single response; there is no user-visible local 429 while an eligible sibling remains.
- If every member is locally rejected, return the local 429 with a `retry-after` computed for the pool (earliest wait across members), not a per-model one.
- If the **Upstream** returns 429 or 503 (Google quota / capacity), return that response verbatim to the Client. Do not retry inside the Bridge: the Bridge cannot reliably distinguish RPD exhaustion from a temporary spike, and a silent retry would repeat a large tool-heavy request.
- A request naming a real model (not a Pool) keeps the current behaviour exactly: local 429 returned as today, upstream response passed through.

Record the attempted members and which wall stopped each one in the Failure Record, so the decision is auditable.

Tests: local TPM rejection on member A falls through to member B and the Client sees one 200; all-members-rejected yields one 429 with pool-level `retry-after`; upstream 429/503 is returned unchanged with no second upstream call; real-model path unchanged.

Depends on: 02.

## Answer

Implemented. One nuance worth recording: because `choose_member` ranks by
remaining headroom using the same limiter state that `admit` checks, the
first candidate almost always passes. The in-Bridge member-to-member retry
therefore rarely fires in practice — it is a defensive path for the case where
the largest-headroom member still cannot fit this request's estimate. When it
does fire, all members are typically rejected and the pool-level 429 is
returned. Tests cover both the headroom-preference path and the all-rejected
path.
