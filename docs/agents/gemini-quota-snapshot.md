# Gemini quota snapshot (Google AI Studio)

Each cell is `used / allowed` in the current window (RPM, TPM) or the current
day (RPD). These are dashboard snapshots, not a live view. Kept alongside
`docs/agents/gemini-admission.md` (diagnostics) and ADR 0010 (routing).

## 2026-11-30 10:05 CST (latest)

| Model | Category | RPM | TPM | RPD |
| --- | --- | --- | --- | --- |
| Gemini 4 Hydrogen | Text-out models | 3 / 5 | 218.93K / 250K | 3 / 20 |
| Gemini 3.6 Flash | Text-out models | 2 / 5 | 230.38K / 250K | 20 / 20 |
| Gemini 3.8 Flash | Text-out models | 1 / 5 | 190.28K / 250K | 21 / 20 |
| Gemini 3 Flash | Text-out models | 1 / 5 | 231.49K / 250K | 11 / 20 |
| Gemini 3.5 Flash Lite | Text-out models | 1 / 15 | 187.78K / 250K | 3 / 500 |

## 2026-11-29 (previous capture, kept for comparison)

| Model | Category | RPM | TPM | RPD |
| --- | --- | --- | --- | --- |
| Gemini 3.6 Flash | Text-out models | 3 / 5 | 164.91K / 250K | 5 / 20 |
| Gemini 3.8 Flash | Text-out models | 2 / 5 | 175.22K / 250K | 11 / 20 |
| Gemini 3 Flash | Text-out models | 2 / 5 | 194.28K / 250K | 15 / 20 |
| Gemini 3.5 Flash Lite | Text-out models | 4 / 15 | 209.16K / 250K | 9 / 500 |
| Genie 4 | Multi-modal generative models | 0 / 0 | 0 / 0 | 0 / 0 |
| Gemini 4 Neon | Text-out models | 0 / 0 | 0 / 0 | 0 / 0 |
| Gemini 4 Hydrogen | Text-out models | 0 / 5 | 0 / 250K | 0 / 20 |

## When RPD resets

- Google resets RPD at **midnight Pacific Time** — **08:00 UTC / 16:00 China
  time** (PST in November). Google's rate-limits doc states: "Rate limits are
  applied per project, not per API key. Requests per day (RPD) quotas reset at
  midnight Pacific time."
  <https://ai.google.dev/gemini-api/docs/rate-limits>
- The Bridge's own logs confirm the exact boundary indirectly. An RPD 429
  carries `Please retry in ...` in `response.body`:
  - `gemini-4-hydrogen`, `ts=2026-11-27T16:04:54Z`, "limit: 20 ... retry in
    15h55m6.83s" → **2026-11-28T08:00:00Z**.
  - `gemini-3.8-flash` (resolved from `pool:gemini-3-flash`),
    `ts=2026-11-30T01:34:56Z`, "limit: 20 ... retry in 6h25m3.22s" →
    **2026-11-30T08:00:00Z**.
  The plain `dsserver-gemini-prod.log` has **no reset event**; the RPD reset is
  only recoverable from the failure Records in `data-gemini/exchanges.jsonl`
  (or by watching the dashboard across 16:00 CST). RPM/TPM use rolling
  windows and never reset at a fixed time.
- **Bridge day boundary:** `pool.py::_day_key` now uses the same day as Google,
  expressed purely in **Beijing time**: the RPD day runs **16:00 CST →
  15:59:59 CST next day** (08:00Z → 07:59:59Z) and is labelled by its Beijing
  start date. No Pacific-timezone lookup and no owner-facing Pacific-time
  conversion. An RPD 429 at 09:34 CST still belongs to the previous day until
  16:00 CST. Caveat: the boundary is the fixed PST offset (UTC-8); if Google
  switches to PDT (UTC-7) in summer the reset becomes 15:00 CST and the
  constant needs revisiting.

## What the tables establish

- Quotas are **per model**: each model has its own RPM/TPM/RPD counters. This
  contradicted the earlier assumption that all Flash models share one quota
  pool (ADR 0010). Google applies the limits **per project**, so all API keys
  under the project share the counters, but the dashboard breaks them out per
  model.
- Google still allows **250K TPM** per model. The local ceiling is **230K**
  (`config-gemini.toml`, ADR 0010), but the latest capture has 3 Flash at
  231.49K and 3.6 Flash at 230.38K — the local wall now bites as often as
  Google's. No config change from this snapshot; per-model tuning is still
  deferred until routing has more history.
- Non-lite Flash models have **20 RPD**; Flash Lite has **500 RPD**. 3.6 Flash
  is at 20/20 and 3.8 Flash reports 21/20 (past the published cap — dashboard
  counters can lag or include in-flight/rejected calls; treat both as
  exhausted). Flash Lite has ample daily headroom again after the reset.
- Gemini 4 Hydrogen is no longer idle: 3/5 RPM, 218.93K TPM, 3/20 RPD.

## Other nonzero quotas in the full table (2026-11-30)

Rows showing `0 / 0` are not available to this project/key; they add nothing.
The remaining nonzero rows, and whether the current Bridge can use them:

| Model | RPM | TPM | RPD | Through the Bridge's chat endpoint? |
| --- | --- | --- | --- | --- |
| Gemini 3.1 Flash Lite | 15 | 250K | 500 | **Yes** — stable ID `gemini-3.1-flash-lite`, currently 0 used |
| Gemini 2.5 Flash | 5 | 250K | 20 | Yes, but family 2: cannot share a pool with Gemini 3 |
| Gemini 2.5 Flash Lite | 10 | 250K | 20 | Yes, family 2 / lite: separate from the 3.x lite tier |
| Gemma 4 26B / 31B | 30 | 16K | 14.4K | Maybe — 16K TPM only fits small jobs; verify the model IDs |
| Gemini Decision 1 | 200 | 50K | 10K | No — Decisions API, not chat completions |
| Antigravity | 60 | 100K | 100 | No — Agents surface |
| Flash TTS 2.5 / 3.1 / 3.8 | 3 | 10K | 10 | No — speech endpoint |
| Gemini 3.5 Transcribe | 3 | 10K | 25 | No — Live API |
| Live / native-audio models | Unlimited | 20K–1M | Unlimited | No — realtime WebSocket API |
| Gemini Embedding 1 / 2 | 100 | 30K | 1K | No — embeddings endpoint needs a new route |

**Done (2026-11-30):** `gemini-3.1-flash-lite` (15 RPM / 250K TPM / 500 RPD,
untouched at capture) is configured at the same 12 RPM / 230K local ceiling as
3.5, and `pool:gemini-3-flash-lite` routes between 3.5 and 3.1 — 1000 RPD/day
of Lite budget. Compatibility: ADR 0010 requires one family and tier, and both
models evaluate to family `3`, tier `lite`. Google's thought-signature docs
treat Gemini 3 models as one generation (mandatory signature on function
calls, strict validation only inside the current tool turn); the documented
break is Gemini 2.5 vs 3/4, not 3.1 vs 3.5. Google does not promise that the
encrypted reasoning state from one minor version carries over. **Live check
2026-11-30 10:48 CST:** a tool call on 3.5 emitted a 204-char
`thought_signature`; echoing it unchanged to 3.1 with the tool result returned
200 and the correct answer, and the pool's first chat routed to 3.1. So the
cross-model signature is accepted end-to-end; only long-term reasoning
continuity remains unverified.
