# 04 — Raise the local TPM ceiling from 180K to 230K

**Status:** resolved

In `config-gemini.toml`, raise the `tpm` value in every `[rate_limits."<model>"]` block from 180000 to 230000. Keep RPM unchanged. This is a uniform first step; per-model tuning is deliberately deferred until routing is live.

Rationale: Google's quota is 250K TPM per model; ADR 0009 narrowed the estimator gap to roughly 4%, so 180K (28% below quota) was leaving too much unused and firing before the real wall. 230K keeps about 8% headroom for tokenizer drift and output tokens.

Update any test or documentation that asserts the 180K value (`docs/agents/gemini-admission.md` worked example, README, and tests). Note in the docs that 230K is provisional.

Tests: config reports 230K for all five models; admission admits a 200K estimate that was previously rejected at 180K; `scripts/check.py` passes.

Depends on: none (independent of the routing work; may ship first).
