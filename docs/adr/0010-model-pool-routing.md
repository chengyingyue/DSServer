# Model Pools spread Gemini quota pressure across sibling models

The owner's Gemini 429s were mostly DSServer's own 180K TPM admission firing before Google's 250K quota; the upstream exposes **per-model** RPM/TPM/RPD (Gemini 4 Hydrogen 0/5, 3.6 Flash 5/20, 3 Flash 15/20), so sibling models are independent pools rather than one shared budget. ADR 0007 deliberately set the local ceiling below the published quota to absorb tokenizer drift, but ADR 0009 narrowed that drift enough that the ceiling became the binding wall. We therefore add an opt-in **Model Pool**: a `pool:`-prefixed virtual model name that the Bridge resolves to a real model per Conversation, drifting among members of one family and tier by local RPD/TPM/RPM signals, while a real model name stays byte-for-byte transparent and gives a strictly sticky Conversation.

## Considered Options

- **Rewrite every request's `model` to the least-loaded sibling**: breaks ADR 0001 transparency for all traffic and makes a named model a lie in the Facts Store. Rejected: the owner must be able to pin a model by naming it.
- **Strictly sticky per Conversation even inside a Pool**: holds the signature risk at zero, but forbids exactly the move that relieves an exhausted member; the owner can already get this by naming a real model. Rejected as the Pool default, retained as the real-model path.
- **Auto-retry upstream 429/503 inside the Bridge**: the Bridge cannot distinguish an RPD exhaustion from a temporary capacity spike, and a silent retry can repeat a very large tool-heavy request — the pattern that produced the original burst. Rejected: local admission walls are retried internally, upstream errors are returned to the Client.
- **Track RPD from live Google quota endpoints**: no such per-key usage API is exposed to the Bridge. Rejected: derive RPD from the local Facts Store instead (counts survive a restart; ADR 0007's in-memory limiter does not).

## Consequences

- A real model name is still forwarded unchanged (ADR 0001) and is strictly sticky. Only `pool:` names enter the routing path; the `model` field is rewritten in the forwarded body, and the Record preserves both the requested pool name and the resolved real model so the log does not lie.
- Pool membership is constrained to one family and tier. Drifting across `Flash ↔ Flash-Lite` or `Gemini 3 ↔ Gemini 4` would drop prior turns' thoughts on an incompatible `thought_signature` — the request would still succeed, so the degradation would be silent (see the Thought Signature glossary entry).
- Route choice is computed from local signals only: RPD estimated from that day's Records per real model, then the existing rolling-window TPM/RPM admission. "That day" is Google's RPD day expressed in Beijing time — 16:00–15:59:59 CST (08:00Z–07:59:59Z), labelled by its Beijing start date — not a UTC calendar day. These are estimates; they can diverge from Google's published table.
- A second pool, `pool:gemini-3-flash-lite`, joins `gemini-3.5-flash-lite` and `gemini-3.1-flash-lite` (both family `3`, tier `lite`). Google documents one signature generation for Gemini 3 models versus Gemini 2.5, so minor-version drift stays inside the family/tier boundary; cross-version reasoning continuity is not guaranteed by Google. A live 3.5 → 3.1 tool round-trip on 2026-11-30 confirmed the signature is accepted (200 with the tool result applied).
- A local TPM/RPM rejection is retried inside the Bridge against another pool member before any upstream call. An upstream 429/503 is returned verbatim to the Client for its own retry policy.
- The local TPM ceiling moves from 180K to 230K for every model as a first step, keeping roughly 8% headroom under Google's 250K for tokenizer drift and output tokens; per-model tuning is deferred until routing is live.
- ADR 0008's thinking rewrite and ADR 0009's accounting both still apply; the routing rewrite is a second, separate body modification and must compose with them.
