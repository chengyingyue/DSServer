# The Bridge replays Gemini thoughts into reasoning_content, not the Client

WorkBuddy can request a thinking strength and renders a thinking panel, but
Google's OpenAI-compatible endpoint does not surface thought text in a
streaming response (see `../gemini-openai-thinking.md`). The Client is a closed
product we cannot patch, so the Bridge converts a streaming request **that
asks for a specific `reasoning_effort`** into a non-streaming call with a
`thinking_config`, then replays the completion as SSE with thought text split
out of `<thought>` blocks into `reasoning_content` deltas. Requests without an
explicit effort, and `reasoning_effort = "none"`, stay native streams — a
default session must not silently get slower or get a different strength than
the model chose.

The behaviour is gated by `gemini_thinking` in `config-gemini.toml` (off by
default), so the DeepSeek Bridge keeps ADR 0001's full transparency.

## Considered Options

- **Bridge-side conversion + SSE replay** (chosen): no Client change; the
  thought text reaches the existing `reasoning_content` renderer; cost is
  confined to requests that explicitly picked a thinking strength.
- **Client-side `models.json` fields**: fixed the earlier thinking-toggle and
  `thought_signature` failures, but cannot make the Client ask for thought
  text the endpoint never streams.
- **Switch to Gemini's native `generateContent` / Interactions API**: native
  streaming carries thought deltas, but requires a full protocol translation
  (including tool-call signature round-tripping) — disproportionate for a
  display-only gap.
- **Prompt the model to write thoughts into the answer body**: the thinking
  panel still has no `reasoning_content` to render, so the UI is unchanged.

## Consequences

ADR 0001's transparency is relaxed for the Gemini instance only, and only for
effort-bearing requests: such a response is **not truly streamed**, so
time-to-first-token rises while the Bridge waits for the full completion.
`reasoning_effort` is translated to `thinking_level` because Google rejects a
request carrying both; the mapping and its limits are recorded in
`../gemini-openai-thinking.md`. Tool-call signatures are preserved in the
replayed deltas, so multi-turn tool calling still works. The synthesized SSE
is stored as the exchange's `raw_sse` when `keep_raw_sse` is set, so the
replay is inspectable.
