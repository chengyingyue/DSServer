# Gemini multimodal: keep the transport, fix the accounting

## Context

Sending a clipboard image through WorkBuddy to the Gemini Bridge (127.0.0.1:8788) produced two 429s. The Facts Store shows the image was forwarded and interpreted by Gemini (chat 200, model describes a weight-log screenshot); the 429s came from DSServer's own TPM admission, not from the Upstream. The Bridge has no image code at all: `app.py` forwards the request body byte-for-byte, and `thinking.py` only touches top-level fields.

Decisions are recorded in `docs/adr/0009-gemini-multimodal-boundary.md`. Terms are in `GLOSSARY.md` (Image Part, Native Multimodal, Bridge Instance).

## User stories

1. As the owner, I want images to keep reaching Gemini unchanged, so that Native Multimodal works through the Bridge without a protocol translation layer.
2. As the owner, I want the local Token Estimate to include tool definitions and an approximate Image Part allowance, so that TPM admission is not blindly optimistic on image requests.
3. As the owner, I want a rejected request to report the real wait time, so that a client retry after `retry-after` seconds actually clears the admission window.
4. As the owner, I want Conversation Identity and Titles derived from text parts only, so that base64 never leaks into human-facing metadata.
5. As the owner, I want Save-only replies to echo a readable marker for image messages, so that an image-only exchange is still recognisable in the rendered view.

## Scope

- Gemini Bridge instance only (`config-gemini.toml`, port 8788, `data-gemini`). The DeepSeek instance keeps ADR 0001 full transparency.
- No request-body rewriting: no `image_url` → `inline_data` translation, no capability switch, no per-model rejection table.
- Image bytes stay inline in the Facts Store Record (ADR 0002); no sidecar files.
- Usage from the Upstream remains the authoritative token measurement.

## Out of scope

- Provider-specific exact image token counting.
- Changes to the Client or its tool list.
- Rendering image bytes inside the Markdown view as embedded images.

## Acceptance criteria

- `exchanges.jsonl` still records the original `image_url` part verbatim; `inject_thinking` leaves `messages` untouched.
- Token Estimate for a request counts text, tool definitions, and a bounded per-image allowance; Usage remains authoritative.
- `retry-after` equals the wait until the rolling window can actually admit the request, not merely until its oldest event expires.
- Conversation key and title ignore Image Parts; an image-only user message yields a stable placeholder.
- Save-only replies echo a readable text marker for image messages.
- `scripts/check.py` passes with new tests covering each ticket.

## Issues

- [01-token-estimate-image-parts](./issues/01-token-estimate-image-parts.md)
- [02-honest-retry-after](./issues/02-honest-retry-after.md)
- [03-conversation-identity-ignores-images](./issues/03-conversation-identity-ignores-images.md)
- [04-save-only-image-marker](./issues/04-save-only-image-marker.md)
