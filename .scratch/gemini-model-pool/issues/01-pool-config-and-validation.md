# 01 — Pool config and validation

**Status:** resolved

Add a `[pools]` section to `config-gemini.toml` declaring named pools, each with an explicit ordered member list of real model names. A `pool:` prefix is reserved for virtual names; a real model name that begins with `pool:` is invalid.

Validation at config load:

- A pool's members must all share one family and tier. Reject a pool mixing Flash with Flash-Lite, or Gemini 3 with Gemini 4, with a clear error naming the offending pair.
- Reject empty pools, unknown member names (not present in `[rate_limits]`), and duplicate virtual names.
- A real model name stays valid when not prefixed; no default pool is applied to unprefixed names.

Tests: config loads a valid single-family pool; rejects mixed-tier, mixed-family, empty, unknown-member, and duplicate-name pools; a `pool:`-prefixed real model name is rejected.

Depends on: none.
