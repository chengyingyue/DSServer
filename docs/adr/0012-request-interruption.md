# A request can be stopped by hand, and a hung-up Client stops it by itself

Gemini's OpenAI-compatible endpoint can hold a request for the full
`UPSTREAM_TIMEOUT` of 600 seconds. On 2026-12-05 the Owner reported waiting a
solid ten minutes for a stuck answer before it finally timed out. WorkBuddy's
own Stop button only hangs up the TCP connection; the Bridge kept waiting on
Google all the same, so "stop" changed nothing and the next request still had
to queue behind the orphan.

**Decision:** the Bridge keeps an in-memory `ActiveRequestRegistry` of Requests
that are currently blocked on an Upstream. Two ways in:

- **Client disconnect** — a watcher task probes `request.is_disconnected()` and
  treats a hangup as a Stop. This is the path WorkBuddy's Stop button already
  uses; the Bridge now notices it.
- **GUI Stop** — the panel polls `GET /api/active` every two seconds and posts
  `POST /api/active/{id}/stop`. This is the last resort when the Client is
  stuck and cannot signal a disconnect at all.

Both call `asyncio.Task.cancel()`, the only primitive that reaches an in-flight
`httpx` send. Every blocking Upstream phase (`client.send`, body reads) goes
through `interruptible()`, which converts the cancellation into Records before
re-raising. The Registry entry is removed by a done callback, so it covers
returns, errors and cancels alike.

## The stopped Request still spends RPD

Google charges a Request the moment it arrives, whether or not anybody reads
the answer. Stopping cannot un-spend it, and hiding that from `rpd_counts`
would make Pool routing believe a member is freer than it is (ADR 0011). The
interruption therefore writes two Records:

1. A `failure` with a manufactured status **499**, `source="upstream"` and
   `meta.reached_upstream = True`. `pool.py` counts that flag toward RPD even
   though 499 is not a normal chargeable status. It does **not** cool a Pool
   member: an interrupted answer says nothing about model health.
2. A `chat` Record carrying "⚠️ Request interrupted by …", so the marker shows
   up in the conversation markdown the Owner actually reads. It is tagged
   `meta.rpd_exempt = True` so the single Google Request is counted once, not
   twice.

`log_failure` prints the 499 as `[failure] … status=499 source=upstream`, and
an extra `[interrupted] <model> | by=<manual|client> | <ms>` line makes the
cause explicit in the console.

## Considered Options

- **Shorten `UPSTREAM_TIMEOUT`**: rejected. Long thinking answers are
  legitimate, and a shorter ceiling trades ten minutes of waiting for
  truncated successful answers. The problem is the inability to stop early,
  not the length of the ceiling.
- **Only detect the Client disconnect**: covers WorkBuddy's Stop button but
  leaves no escape hatch when the Client itself is wedged — exactly when the
  Owner most wants to take a different model. Rejected.
- **Only a manual GUI button**: would leave every ordinary Stop in the Client
  as an orphaned Upstream call. Rejected.
- **Silently drop the interrupted Request**: would lose an RPD the Owner
  already paid for and leave no explanation in the conversation. Rejected.
- **Return a normal 200 with a partial answer**: dishonest. 499 ("client
  closed request") says plainly that this answer was cut short. The task's
  `CancelledError` is re-raised after the Records are written, so the Client
  sees a dropped connection rather than a fabricated completion.

## Consequences

- A short `DISCONNECT_GRACE_SECONDS` (2s) delay precedes disconnect probing.
  Fast requests finish before the probe runs, and in-process ASGI clients —
  whose `receive()` reports a synthetic disconnect once the body is consumed
  — do not cancel every test request. Tests that need the probe can set it to
  zero and stub `Request.is_disconnected`.
- `create_app(..., enable_disconnect_watch=False)` disables the probe for
  isolated tests; production uses the default.
- The Registry is in memory only. A restart clears it, which is fine: a
  stopped Request has already written its Records, and the Upstream call dies
  with the process.
- A Stop during an already-open SSE stream cancels the ASGI task and the
  stream ends, but the interruption marker is only written for the blocking
  header/body phases. By streaming time the response has started and the
  conversation is already being persisted by `tee_sse`'s `on_complete`.
- RPD day boundaries stay Beijing 16:00 → 15:59:59 (ADR 0011); no timezone
  logic was added here.

## Live stream preview (added same day)

To decide *whether* to stop, the Owner needs to see what the Upstream is
actually producing. Each active Request now keeps a rolling 2000-character
tail of decoded `content` and `reasoning_content` deltas, exposed as
`preview` in `GET /api/active`. `tee_sse` takes an optional synchronous
`on_delta(kind, text)` callback — synchronous so the relay is not slowed by a
waiting await. The GUI's Active panel has an eye button per row that opens a
dialog following that request: reasoning and answer stream into two panes,
auto-scrolling while the reader is at the bottom, with its own Stop button.

Two upstream shapes, two preview behaviours:

- A native SSE stream (`tee_sse`) fills the preview delta by delta, so the
  viewer is genuinely live.
- Gemini's thinking replay (`gemini_thinking = true`) is a **non-streaming**
  call: the whole answer arrives before any delta exists. Its preview is
  filled from the parsed result once, and the stage reads `replay`. There is
  nothing to watch during the wait itself — but the elapsed counter and stage
  in the Active panel are exactly the signal that the request is stuck.

The preview is in memory only, capped and never persisted. The authoritative
record stays the conversation markdown plus `raw_sse` in the Facts Store
(`keep_raw_sse = true`).

## Token counts in the Active panel (added same day)

Each row of the Active panel and the live-stream dialog now also shows
`in N · out N`:

- **in** is `estimated_input_tokens`, the same local estimate already used by
  admission and the console log. It may be `—` when the tokenizer could not
  size the request.
- **out** is counted incrementally in `ActiveRequest.feed_delta` via
  `counter.count(delta)`. Counting each short delta is cheap; re-encoding the
  whole growing preview on every chunk would be quadratic. Because a token can
  straddle a delta boundary, the total is an **estimate**, not the exact
  `completion_tokens` the Upstream reports at the end — it is a liveness signal
  for the Owner, not a billing figure.

`ActiveRequest.public()` exposes both under `tokens`, and the Registry is
given the same `Counter` the Bridge uses for admission. Counting is in memory
only; no Record schema changed.
