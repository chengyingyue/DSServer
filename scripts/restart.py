from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
# Every console program this module spawns must carry this flag. Without it a
# child of a console-less parent (pythonw, the sandbox runner behind an agent
# tool call) gets a brand-new console window, which is the black window that
# used to flash for ~80ms whenever netstat or taskkill ran.
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def port_for(env: str, config_name: str = "config.toml") -> int:
    path = ROOT / config_name
    if not path.exists():
        return 8789 if env == "test" else 8787
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    default = 8789 if env == "test" else 8787
    return int(data.get("test_port" if env == "test" else "port", default))


def command(env: str, config_name: str = "config.toml") -> list[str]:
    executable = Path(sys.executable).with_name("dsserver.exe" if os.name == "nt" else "dsserver")
    base = [str(executable)] if executable.exists() else [sys.executable, "-m", "dsserver"]
    return [*base, "serve", "--config", config_name, "--env", env]


def find_pid_on_port(port: int) -> int | None:
    try:
        if os.name == "nt":
            output = subprocess.run(
                ["netstat", "-ano", "-p", "tcp"],
                capture_output=True,
                text=True,
                errors="replace",
                creationflags=NO_WINDOW,
            ).stdout
            if output is None:
                return None
            for line in output.splitlines():
                fields = line.split()
                if (
                    len(fields) >= 5
                    and fields[0].upper() == "TCP"
                    and fields[1].endswith(f":{port}")
                    and fields[3].upper() == "LISTENING"
                ):
                    try:
                        return int(fields[4])
                    except ValueError:
                        continue
            return None
        output = subprocess.run(
            ["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"],
            capture_output=True,
            text=True,
            creationflags=NO_WINDOW,
        ).stdout
        for line in output.splitlines():
            try:
                return int(line.strip())
            except ValueError:
                continue
    except OSError:
        return None
    return None


def lifecycle(message: str) -> None:
    """Record a start or stop in a file nothing else holds open.

    The per-run log is opened by the wrapper's ``>>`` redirection for the whole
    life of the server, which locks it against every other writer: appending
    there raises PermissionError and turns a successful stop into a crash.
    This file is only ever opened for the duration of one append, so it is the
    one place an audit line can land. Best effort — losing the note is better
    than failing a stop that already happened.
    """
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        with (ROOT / "dsserver-lifecycle.log").open("a", encoding="utf-8") as handle:
            handle.write(f"[{stamp}] {message}\n")
    except OSError:
        pass


def stop_pid(pid: int, config_name: str = "config.toml", env: str = "prod") -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/F"],
            capture_output=True,
            creationflags=NO_WINDOW,
        )
    else:
        os.kill(pid, signal.SIGTERM)
    lifecycle(f"stopped pid={pid} config={config_name} env={env} by=restart.py")


def wait_for_port(port: int, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if find_pid_on_port(port) is None:
            return True
        time.sleep(0.2)
    return find_pid_on_port(port) is None


def wait_for_http(port: int, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    url = f"http://127.0.0.1:{port}/"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as response:
                if response.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(0.2)
    return False


def stop(env: str, config_name: str = "config.toml") -> None:
    for name in ("prod", "test") if env == "all" else (env,):
        port = port_for(name, config_name)
        pid = find_pid_on_port(port)
        if pid is None:
            print(f"no dsserver listening on port {port} ({name})")
            continue
        stop_pid(pid, config_name, name)
        if wait_for_port(port):
            print(f"stopped dsserver ({name}) on port {port}, pid {pid}")
        else:
            print(f"port {port} is still in use after stopping pid {pid}")


def start(env: str, port: int, config_name: str = "config.toml") -> None:
    label = Path(config_name).stem.replace("config", "dsserver")
    log_path = ROOT / f"{label}-{env}.log"
    error_path = ROOT / f"{label}-{env}.err.log"
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with log_path.open("ab") as output, error_path.open("ab") as error:
        for handle in (output, error):
            handle.write(f"\n--- launched {stamp} ({env}) ---\n".encode())
            handle.flush()
        if os.name == "nt":
            process = subprocess.Popen(
                command(env, config_name),
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=error,
                close_fds=True,
                creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
            )
        else:
            process = subprocess.Popen(
                command(env, config_name),
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=error,
                close_fds=True,
                start_new_session=True,
            )
    print(f"started dsserver ({env}) on port {port}, pid {process.pid}")
    lifecycle(
        f"started pid={process.pid} config={config_name} env={env} port={port} by=restart.py"
    )
    print(f"logs: {log_path.name}, {error_path.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Start or restart a detached dsserver.")
    parser.add_argument("--env", choices=["prod", "test", "all"], default="test")
    parser.add_argument("--config", default="config.toml")
    parser.add_argument("--restart", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--wait", action="store_true")
    args = parser.parse_args()

    if args.stop:
        stop(args.env, args.config)
        return
    if args.env == "all":
        parser.error("--env all is only valid with --stop")

    port = port_for(args.env, args.config)
    pid = find_pid_on_port(port)
    if pid is not None:
        if not args.restart:
            print(f"port {port} is already in use by pid {pid}; rerun with --restart")
            raise SystemExit(1)
        stop_pid(pid, args.config, args.env)
        if not wait_for_port(port):
            print(f"port {port} is still in use after stopping pid {pid}")
            raise SystemExit(1)
    start(args.env, port, args.config)
    if args.wait:
        if wait_for_http(port):
            print(f"ready: http://127.0.0.1:{port}/")
        else:
            print(f"not ready after 10s: http://127.0.0.1:{port}/")
            raise SystemExit(1)


if __name__ == "__main__":
    main()
