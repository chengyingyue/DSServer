from __future__ import annotations

import argparse
import socket
import sys
from pathlib import Path

import uvicorn

from .app import create_app
from .config import load_config
from .failures import DEFAULT_LIMIT, failure_records, format_failure
from .inspect import format_inspect, select_records, token_breakdown
from .markdown import render_all
from .store import read_records
from .tokens import TokenCounter


def refuse_busy_port(host: str, port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind((host, port))
        except OSError:
            print(
                f"Port {port} on {host} is already in use — another dsserver is probably"
                f" still running.\nStop it and retry, e.g.:  Stop-Process -Name dsserver -Force",
                file=sys.stderr,
            )
            raise SystemExit(1)


def name_console(title: str) -> None:
    """Label this process's console window, if it has one.

    Several dsserver instances and log followers run side by side, and every
    console starts out as an identical blank black window — impossible to tell
    apart in a taskbar or a Windows Terminal tab strip. Naming it here means
    the window says which port and config it belongs to. Best effort: a process
    started without a console (or off Windows) simply has nothing to name.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.kernel32.SetConsoleTitleW(title)
    except Exception:
        pass


def main() -> None:
    # A Task Scheduler-launched process has no console, so Python falls back to
    # the ANSI code page and mangles the separators and any non-ASCII body in
    # the diagnostics written to the redirected log files.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="dsserver")
    parser.add_argument(
        "command",
        nargs="?",
        default="serve",
        choices=["serve", "render", "failures", "inspect"],
    )
    parser.add_argument("--config", default="config.toml")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    parser.add_argument("--ts", help="inspect: timestamp prefix, e.g. 2026-11-28T23:46")
    parser.add_argument("--model", help="inspect: substring of the model name")
    parser.add_argument("--kind", help="inspect: record kind (chat, failure, other)")
    parser.add_argument(
        "--env",
        default="prod",
        choices=["prod", "test"],
        help="which port to serve on: prod (port) or test (test_port)",
    )
    args = parser.parse_args()

    config = load_config(args.config)

    if args.command == "render":
        count = render_all(config)
        print(f"Rendered {count} conversation(s) into {config.conversations_dir}")
        return

    if args.command == "failures":
        records = failure_records(config.log_path, args.limit)
        if not records:
            print(f"No failures in {config.log_path}")
            return
        for record in records:
            print(format_failure(record))
            print()
        return

    if args.command == "inspect":
        selected = select_records(
            read_records(config.log_path),
            ts=args.ts,
            model=args.model,
            kind=args.kind,
            last=args.limit,
        )
        if not selected:
            print("No matching records")
            return
        counter = TokenCounter(config.tokenizer_dir)
        for record in selected:
            print(format_inspect(record, token_breakdown(record, counter)))
            print()
        return

    port = config.port_for(args.env)
    label = Path(args.config).stem.replace("config-", "").replace("config", "dsserver")
    name_console(f"DSServer {port} · {label} · {args.env}")
    refuse_busy_port(config.bind, port)
    print(f"Serving on {config.bind}:{port} ({args.env})")
    # Our own [chat]/[failure] lines already log every proxied exchange with
    # richer detail; uvicorn's per-request access log would duplicate them.
    uvicorn.run(
        create_app(config), host=config.bind, port=port, workers=1,
        access_log=False,
    )


if __name__ == "__main__":
    main()
