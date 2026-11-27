# DSServer — Agent Guide

## Read first

Orient yourself before starting work:

- Project overview and setup: `README.md`
- Domain vocabulary: `GLOSSARY.md`
- Decision history: `docs/adr/`
- Current feature work (specs + tickets): `.scratch/<feature>/`
- Baseline: run `git status` and `uv run python scripts/check.py` before changing
  code; surface a red baseline before building on it. If `uv` is not on PATH,
  use `.venv/Scripts/python.exe scripts/check.py` instead.

## Local server

A background `dsserver` may still be bound to a port with an **older build** —
restart it after code changes, and confirm it serves current code before
debugging against it. The log line is not reliable; confirm readiness with
`Invoke-WebRequest -UseBasicParsing http://127.0.0.1:<port>/`. Canonical port
map: `README.md` §Configure.

For a service that must survive agent tool calls, use
`uv run python scripts/start_persistent.py --env prod` (uv fallback:
`.venv\Scripts\python.exe scripts/start_persistent.py --env prod`). It launches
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

## Agent skills

### Issue tracker

Issues and specs live as local markdown files under `.scratch/`. See `docs/agents/issue-tracker.md`.

### Triage labels

The five canonical triage roles map to identically-named labels. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
