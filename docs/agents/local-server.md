# Local server

Operational reference for `dsserver` processes. `AGENTS.md` points here when a
session needs to start, restart, stop or debug one.

A background `dsserver` may still be bound to a port with an **older build** —
restart it after code changes, and confirm it serves current code before
debugging against it. Run `uv run python scripts/status.py` first: it prints
each port's PID, process start time, a warning when the process predates the
last commit, and the location plus tail of its log file. The log line is not
reliable for readiness; confirm with
`Invoke-WebRequest -UseBasicParsing http://127.0.0.1:<port>/`. Canonical port
map: `README.md` §Configure.

Console diagnostics (`prompt=`, `status=`, `est=`, `gap=`, and `[failure]`
lines) are emitted by `log_chat_tokens` / `log_failure` in `src/dsserver/app.py`.
Task Scheduler-launched processes have no console, so `start_persistent.py`
redirects stdout/stderr to `dsserver-<label>-<env>.log` / `.err.log`; `__main__.py`
forces UTF-8 on both streams.

For a service that must survive agent tool calls, use
`uv run python scripts/start_persistent.py --env prod` (uv fallback:
`.venv\Scripts/python.exe scripts/start_persistent.py --env prod`). It launches
through Task Scheduler, so the process is not reaped when the calling tool
exits. `scripts/restart.py` is fine from a manual shell, but in agent sessions
its detached process tree dies on tool exit. Use `scripts/restart.py --env test`
for testing and `--env prod` only when the owner asks; add `--restart` to
replace a listener. **Do not use `Start-Process` with redirected stdout/stderr
plus `Start-Sleep`** — it has repeatedly hung this environment.

The test server shares `data/` with production; use it for read-only checks and
keep write tests in pytest temp stores. Stop servers before `uv sync` if
`.venv/Scripts/dsserver.exe` is locked (`--stop --env all`).

Before changing thinking, streaming, or upstream request shape on the Gemini
Bridge (8788), read `docs/gemini-openai-thinking.md` and ADR 0008 — the
endpoint's streaming/non-streaming difference is not visible from the code.

Remote Clients (opencode on this PC, the phone) reach the Bridge through
Tailscale. When one of them cannot connect, run
`uv run python scripts/check_remote.py` first: it checks the tailnet state, the
Serve rule and the HTTPS path in one command. See `README.md` §Going remote.

Diagnosing a Gemini 429 or a token-estimate gap: see `docs/agents/gemini-admission.md`.

## Stopping a stuck request

A request can sit on the Upstream for the full 600s timeout. The GUI's
**Active requests** panel polls `GET /api/active` and each row has a **Stop**
button (`POST /api/active/{id}/stop`). Hanging up the Client — WorkBuddy's own
Stop button — also stops the request after a 2s grace period. Either way the
Bridge writes a `failure` Record with status 499 and `reached_upstream=True`
(so RPD still counts it) plus an interruption marker in the conversation
markdown; see ADR 0012. The console prints `[interrupted] … | by=manual|client`.
