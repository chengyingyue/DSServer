# A Pool member cools down after an upstream refusal instead of being picked again

On 2026-12-01 between 19:43 and 19:56 Beijing time the `gemini-3-flash` Pool sent ten requests to `gemini-3.8-flash`; every one came back 503 "experiencing high demand", and the two siblings each served a request in the same window. Ten of fifteen Pool attempts — 67% — went to a model that could not answer, and the Owner paid 7 minutes of waiting for them. The cause is not load balancing: `rpd_counts` deliberately counts only `kind == "chat"` Records (ADR 0010 derives RPD from success, because a refusal is as likely a capacity spike as an exhausted quota), so a member that always refuses keeps the **lowest** count and `choose_member` ranks it first for every single request. Failure makes a member look freer. We therefore add a short, in-memory **Cooldown**: after an Upstream 429 or 5xx, that real model is ranked last for `cooldown_seconds` (default 60).

## Considered Options

- **Count failures as RPD consumption**: the honest fix if a refusal really is spent quota, but it conflates "used quota" with "model unavailable" before the Bridge can tell them apart, and it penalises a model for the rest of the day over one spike. Deferred until the Owner decides whether a Failure counts as consumption; that decision changes `rpd_counts`, not this mechanism.
- **Exclude cooling members outright**: when every member is cooling the Pool has no candidate, and the Bridge would answer a local 429 for traffic that might have succeeded — turning an upstream wobble into our own outage. Rejected: cooling ranks, it does not wall.
- **Retry the failed request against a sibling inside the Bridge**: already rejected in ADR 0010 and still rejected. A silent retry can repeat a very large tool-heavy request, which is the pattern that produced the original burst.
- **Honour the Upstream's `retry-after` verbatim**: most 503s carry none, and the `retry-after` on a quota 429 can be hours. Taking a member out of rotation for hours on one sample is a bigger claim than one refusal supports.
- **Cool on 400/401/403 too**: a bad request or a bad key is the Client's or the config's fault. Cooling a healthy sibling for it would spread one broken request across the whole Pool. Rejected.

## Consequences

- The Cooldown is keyed by real model name and lives in memory only. It is not a Record: the Failure itself is already one, and a restart is a legitimate fresh opinion about a model. `cooldown_seconds = 0` disables the mechanism and restores the old always-pick-the-freest rule.
- Only 429/500/502/503/504 mark a member. A local admission wall never does — that says the Bridge is saturated, not that a model is unwell, and `RateLimiter` already owns that expiry.
- A transport failure marks a member too. When no HTTP response arrives at all — `httpx.RemoteProtocolError`, `ConnectError`, `ReadError`, or any `TimeoutException` — the Bridge has no upstream body to forward, so it answers the Client an OpenAI-style 502 (504 for a timeout) and cools the member exactly as for a refusal. 502 and 504 are already in `COOLABLE_STATUSES`, so no new status vocabulary was introduced, and nothing is retried: the Cooldown only changes the next routing decision.
- The Client still receives the Upstream error verbatim (ADR 0010). Cooling changes the *next* routing decision, never the current response, so no request is retried anywhere.
- Every transition prints `[cool] <model> | status=<code> | <seconds>` so a Cooldown is visible in the console log; nothing else about the Failure log format changes.
- A sticky Conversation that names a real model keeps that model (ADR 0001). Its own refusal still cools the name, so the next Pool request avoids a sibling that was just proven unhealthy.
- `rpd_counts` is untouched. If failures turn out to be consumption, that is a separate decision with its own ADR.
