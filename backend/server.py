"""
server.py

Entrypoint for the packaged binary and for the Tauri desktop sidecar.

Flags are translated into the environment variables that settings.py reads, and only
then is the FastAPI app imported -- settings.py resolves the data directory and the
signing key at import time, so configuration has to be in place first.

    unifiedsysmon-backend                          # serve on 0.0.0.0:8000, JWT login
    unifiedsysmon-backend --port 8080 --open       # and open a browser at it
    UNIFIEDSYSMON_LOCAL_TOKEN=<tok> unifiedsysmon-backend --mode desktop --port 0   # Tauri sidecar

The desktop shell passes the token in the environment because command-line arguments
are visible to every local user (ps, /proc). `--local-token <tok>` still works as a
fallback, but the value is then visible in the process list.

With `--port 0` a free port is chosen by the OS and reported on stdout, which is how
the desktop shell learns where to point the window.
"""

import argparse
import json
import os
import socket
import sys
import threading
import time
import webbrowser


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _exit_with_parent(pid: int) -> None:
    """
    Stop when the desktop shell goes away, however it went.

    The shell does kill its sidecar on exit, but a PyInstaller one-file binary is a
    bootloader with the real server as its child, so that kill only reaches the
    bootloader and the server is left running. A crashed or force-killed shell never
    gets to kill anything at all. Watching the shell's PID covers every case.
    """
    import psutil

    try:
        parent = psutil.Process(pid)
        # PIDs get reused, so pin the identity to the start time as well.
        started = parent.create_time()
    except psutil.Error:
        os._exit(0)

    def watch():
        while True:
            time.sleep(1)
            try:
                if parent.create_time() == started and parent.is_running():
                    continue
            except psutil.Error:
                pass
            os._exit(0)

    threading.Thread(target=watch, name="parent-watch", daemon=True).start()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="unifiedsysmon-backend", description="Unified system monitor backend")
    parser.add_argument("--host", default=None, help="interface to bind (default: 127.0.0.1 in desktop mode, 0.0.0.0 otherwise)")
    parser.add_argument("--port", type=int, default=None, help="port to bind, or 0 to pick a free one")
    parser.add_argument("--mode", choices=["server", "desktop"], default=None, help="desktop mode trusts --local-token on loopback; server mode ignores the token")
    parser.add_argument("--local-token", default=None, help="fallback for UNIFIEDSYSMON_LOCAL_TOKEN (visible in the process list; prefer the environment variable)")
    parser.add_argument("--data-dir", default=None, help="where to keep the database, logs and signing key")
    parser.add_argument("--open", action="store_true", help="open the UI in the default browser once the server is up")
    parser.add_argument("--parent-pid", type=int, default=None, help="exit as soon as this process is gone (set by the desktop shell)")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)

    # Populate the environment before settings.py (and therefore the app) is imported.
    if args.mode:
        os.environ["UNIFIEDSYSMON_MODE"] = args.mode
    if args.local_token:
        os.environ["UNIFIEDSYSMON_LOCAL_TOKEN"] = args.local_token
    if args.data_dir:
        os.environ["UNIFIEDSYSMON_DATA_DIR"] = args.data_dir
    if args.host:
        os.environ["UNIFIEDSYSMON_HOST"] = args.host
    # Installed copies do not publish the API documentation; UNIFIEDSYSMON_DOCS=1 does.
    # An empty value counts as not set, like every other variable.
    if not os.environ.get("UNIFIEDSYSMON_DOCS"):
        os.environ["UNIFIEDSYSMON_DOCS"] = "0"

    port = args.port if args.port is not None else int(os.environ.get("UNIFIEDSYSMON_PORT") or os.environ.get("PORTSCANNER_PORT") or "8000")
    if port == 0:
        port = _free_port()
    os.environ["UNIFIEDSYSMON_PORT"] = str(port)

    if args.parent_pid:
        _exit_with_parent(args.parent_pid)

    # A frozen binary has no importable module path for its own directory, so make
    # `import settings` / `import main` work the same way they do from source.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

    import settings  # noqa: E402  (imported after the environment is configured)
    import uvicorn  # noqa: E402

    from main import app  # noqa: E402
    from utils.logger import uvicorn_log_config  # noqa: E402

    host = settings.HOST
    display_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    url = f"http://{display_host}:{port}"

    # Machine-readable handshake for the desktop shell, plus a human-readable line.
    print(json.dumps({"event": "ready", "url": url, "port": port, "mode": settings.MODE}), flush=True)
    print(f"{settings.APP_NAME} {settings.APP_VERSION} listening on {url} (mode: {settings.MODE})", flush=True)
    print(f"data directory: {settings.DATA_DIR}", flush=True)

    if args.open:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    # proxy_headers=False: otherwise a caller on loopback could choose the address the
    # login lockout counts just by sending X-Forwarded-For.
    uvicorn.run(app, host=host, port=port, log_level="info", log_config=uvicorn_log_config(),
                proxy_headers=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
