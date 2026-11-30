# Gemini model pools: spread quota pressure across sibling models

## Context

Recent Gemini failures were dominated by DSServer's own 180K TPM admission, not Google's quota. Google's published table shows quotas are **per model** (each Flash model has its own 5 RPM / 250K TPM / 20 RPD; Flash-Lite 15 RPM / 500 RPD), so sibling models under one key are independent budgets. The local ceiling was set low in ADR 0007 to absorb tokenizer drift; ADR 0009 narrowed the drift enough that the ceiling became the first wall.

Decisions are recorded in `docs/adr/0010-model-pool-routing.md`; glossary terms in `GLOSSARY.md` (Model Pool, Quota, Thought Signature, Token Estimate, Rate Limit). The observed quota snapshot is in `docs/agents/gemini-quota-snapshot.md`.

## User stories

1. As the owner, I want to name a real model and have it forwarded unchanged, so that I can pin a Conversation to a known model with zero signature risk.
2. As the owner, I want to name a `pool:` virtual model and have the Bridge pick a real sibling with the most remaining quota, so that one model's exhaustion does not stall my work.
3. As the owner, I want a Pool Conversation to drift within the pool as quotas shift, so that routing keeps its full usefulness without crossing a signature boundary.
4. As the owner, I want a locally rejected request (TPM/RPM wall) retried against another pool member before forwarding, so that a self-imposed wall never becomes a user-visible 429.
5. As the owner, I want an upstream 429/503 returned to the Client untouched, so that the Bridge does not silently repeat a large tool-heavy request on a guess about the cause.
6. As the owner, I want the Record to hold both the requested virtual name and the resolved real model, so that the log tells the truth about what was actually called.
7. As the owner, I want RPD inferred from the day's Records, so that the "RPD first" choice survives a Bridge restart.
8. As the owner, I want the local TPM ceiling raised from 180K to 230K, so that the self-imposed wall stops firing well before Google's 250K.

## Scope

- Gemini Bridge instance only (`config-gemini.toml`, port 8788, `data-gemini`). The DeepSeek instance keeps ADR 0001 full transparency.
- Opt-in by name: a real model name is transparent; only `pool:`-prefixed names enter routing. Pools are declared and configured in `config-gemini.toml` with an explicit member list.
- Pool membership is constrained to one model family and tier; configuration must refuse a pool mixing Flash with Flash-Lite, or Gemini 3 with Gemini 4.
- Selection signal: local RPD estimate from the day's Records per real model (primary), then the existing rolling-window TPM/RPM admission (secondary). Ties break deterministically.
- The forwarded `model` field is rewritten to the chosen real model; `inject_thinking` (ADR 0008) still composes on top.
- Both the requested name and the resolved real model are persisted in the Failure Record / Exchange Record.

## Out of scope

- Reading Google's live quota table (no per-key usage API exposed to the Bridge).
- Cross-family or cross-tier pools, or drifting a single Conversation outside its pool.
- Automatic retry of upstream 429/503 inside the Bridge.
- Changing the Client or its tool list.
- Per-model tuning of the TPM ceiling beyond the uniform 230K first step.

## Acceptance criteria

- A request naming a real model is forwarded byte-for-byte (same `model`), and stays on that model for the whole Conversation.
- A request naming an unknown `pool:` name (not in config) is rejected locally with a clear error, not forwarded.
- A Pool resolves to a member of one family/tier; config validation rejects a mixed-family or mixed-tier pool.
- A local TPM/RPM rejection causes an in-Bridge retry with another pool member before any upstream call; the Client sees one response.
- An upstream 429/503 is returned verbatim to the Client with no in-Bridge retry.
- The Record stores the requested virtual name and the resolved real model separately; rendered Views show which real model answered.
- RPD for selection is derived from that day's Records and survives a restart.
- Configured TPM ceiling is 230K for all five models; `scripts/check.py` passes with new tests covering each ticket.

## Issues

- [01-pool-config-and-validation](./issues/01-pool-config-and-validation.md)
- [02-pool-routing-and-record](./issues/02-pool-routing-and-record.md)
- [03-local-retry-and-upstream-passthrough](./issues/03-local-retry-and-upstream-passthrough.md)
- [04-raise-tpm-ceiling](./issues/04-raise-tpm-ceiling.md)
