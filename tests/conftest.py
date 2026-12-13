from __future__ import annotations

import functools
import http.server
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest


class _FixtureRequestHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/slow.html":
            time.sleep(0.5)
        super().do_GET()

    def log_message(self, format: str, *args: object) -> None:
        pass


class _QuietThreadingHTTPServer(http.server.ThreadingHTTPServer):
    def handle_error(self, request: object, client_address: object) -> None:
        pass


@pytest.fixture(scope="session")
def browser_test_server() -> Iterator[str]:
    fixture_directory = Path(__file__).parent / "fixtures" / "browser_runtime"
    handler = functools.partial(_FixtureRequestHandler, directory=fixture_directory)
    server = _QuietThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address

    try:
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
