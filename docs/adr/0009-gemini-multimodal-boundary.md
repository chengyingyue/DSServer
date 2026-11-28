# Gemini multimodal stays with the Upstream

The owner's image request reached Gemini and was interpreted correctly; the failure was DSServer's local TPM admission (429), not a missing multimodal feature. The Bridge keeps forwarding OpenAI-style Image Parts unchanged, declares that boundary in the Glossary and in tests, counts tool definitions plus an approximate image allowance in the Token Estimate, and computes `retry-after` from when enough tokens actually leave the window. Keeping the Bridge transport-transparent avoids the protocol translation that ADR 0008 already rejected as disproportionate.

## Considered Options

- Translate `image_url` to native `generateContent` `inline_data`: would require full tool-call signature round-tripping; disproportionate (ADR 0008).
- Per-model capability table with early 400 for image-less models: no reliable capability source, and the Client is closed source (ADR 0008).
- Runtime `[multimodal]` config switch: no behaviour to toggle, since the Bridge never rewrites image parts.

## Consequences

- Token Estimate now includes tool definitions and an approximate per-image allowance; **Usage** remains authoritative. Same-image retries stop being admitted blindly on a text-only estimate.
- Image bytes stay inline in the Facts Store log (ADR 0002); the 19 MB log size is accepted.
- Conversation Key, Title, and the Save-only reply never contain image bytes: content carrying an Image Part contributes only its text parts, and an image-only message yields a `[图片]` placeholder. Content without an Image Part keeps its historical JSON signature, so records already in the Facts Store keep replaying into the same Conversations.
- `retry-after` now reports the real wait until the rolling window can admit the request, instead of the time until the oldest event merely expires.
