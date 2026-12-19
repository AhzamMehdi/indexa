"""Start the local server and open the browser: what plain `indexa` does."""

from __future__ import annotations

import socket
import threading
import time
import webbrowser

DEFAULT_PORT = 8484
HOST = "127.0.0.1"  # never another interface: the server holds the user's keys


class PortUnavailableError(RuntimeError):
    pass


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((HOST, port))
        except OSError:
            return False
    return True


def choose_port(requested: int | None) -> int:
    """An explicit port must be free; otherwise take the first free one from 8484."""
    if requested is not None:
        if not port_free(requested):
            raise PortUnavailableError(f"port {requested} is already in use")
        return requested
    for port in range(DEFAULT_PORT, DEFAULT_PORT + 20):
        if port_free(port):
            return port
    raise PortUnavailableError(f"no free port between {DEFAULT_PORT} and {DEFAULT_PORT + 19}; pass --port")


def run(*, port: int | None = None, open_browser: bool = True, allow_private: bool = False) -> None:
    import uvicorn

    from indexa.server.app import ServerSettings, create_app

    port = choose_port(port)
    url = f"http://localhost:{port}/"
    app = create_app(ServerSettings(allow_private=allow_private))
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, log_level="warning"))

    print(f"Indexa is running at {url}", flush=True)
    if allow_private:
        print("Private and local addresses can be checked (--allow-private).")
    print("Press Ctrl+C to stop.", flush=True)
    if open_browser:
        threading.Thread(target=_open_when_ready, args=(server, url), daemon=True).start()
    server.run()


def _open_when_ready(server, url: str) -> None:
    deadline = time.monotonic() + 15
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.1)
    if server.started:
        webbrowser.open(url)
