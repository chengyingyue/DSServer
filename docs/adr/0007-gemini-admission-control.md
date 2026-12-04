# Admission control lives in a dedicated Gemini instance

The owner's Gemini quota is tight (5 RPM / 250K TPM / 20 RPD on the Flash models). An agent task sends many requests in a short burst, so two requests carrying a large context can exhaust the per-minute token ceiling and produce 429/503 from Google. We decided to run a **second Bridge instance** for Gemini (`config-gemini.toml`, port 8788, upstream Google, `data-gemini`) that admits requests through a rolling 60-second window per model, and to keep the original DeepSeek instance a transparent proxy.

## Considered Options

- **Dedicated instance with admission control** (chosen): only Gemini traffic is shaped; the DeepSeek Bridge keeps ADR 0001's transparency; limits are config-driven and reversible by pointing the Client back at Google.
- **Add rejection logic to the shared Bridge**: would break transparency for DeepSeek traffic too, and mix two providers' Records in one Facts Store.
- **Client-side rate limiting**: the Client is a closed product; there is no supported hook, and the previous attempt at global environment variables was rolled back because it changed behaviour for every model.
- **No limit, observe only**: does not prevent the quota exhaustion that motivated the work.

## Consequences

ADR 0001's transparency is deliberately relaxed **for the Gemini instance only**: it may answer 429 locally without contacting the Upstream. Rejected requests and Upstream failures are persisted as a new `failure` Record kind in the Gemini instance's Facts Store, with the raw response body, so failures are inspectable via `dsserver failures --config config-gemini.toml`. Rendering ignores this kind, so Conversations are unaffected.

Input tokens are **estimated** with the DeepSeek tokenizer before forwarding. Google's **TPM rate counts input tokens only** — its rate-limits documentation defines TPM as "Tokens per minute (input)"; output tokens are charged against a separate spend-based rate limit (a 10-minute rolling window), not TPM. The configured ceilings (4 RPM / 180K TPM for Flash, 12 RPM / 180K for Lite) leave a margin for estimation drift only, but are not a guarantee. The limiter is in-memory and resets on restart. The 60-second window smooths bursts; it does not reduce the daily request total, so a 20 RPD model can still be exhausted across a longer session.

**Correction (2026-12-03):** an earlier version of this ADR stated that "Google counts input and output tokens together" and justified part of the margin with output tokens. That was the author's assumption, not Google's documented definition. The admission code (`ratelimit.py`) has always accumulated only `input_tokens`, so the implementation already matched Google's input-only TPM; only this prose was wrong. The margin's purpose is tokenizer drift, not output headroom.
