#!/usr/bin/env python3
"""Tests for tools/serve.py GET and HEAD handling."""
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
import threading

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import serve  # noqa: E402


class QuietHandler(serve.Handler):
    def log_message(self, fmt, *args):
        pass


def request(port, method, path):
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path)
        resp = conn.getresponse()
        body = resp.read()
        headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, headers, body
    finally:
        conn.close()


def run_mode(allow_rom):
    class ModeHandler(QuietHandler):
        pass

    ModeHandler.allow_rom = allow_rom
    server = ThreadingHTTPServer(("127.0.0.1", 0), ModeHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # /healthz
        gs, gh, gb = request(port, "GET", "/healthz")
        hs, hh, hb = request(port, "HEAD", "/healthz")
        assert gs == hs == 200, (gs, hs)
        assert gb == b"ok\n" and hb == b"", (gb, hb)
        assert hh["content-length"] == gh["content-length"] == str(len(gb))
        assert hh["content-type"] == gh["content-type"]

        # / and /index.html
        for route in ("/", "/index.html"):
            gs, gh, gb = request(port, "GET", route)
            hs, hh, hb = request(port, "HEAD", route)
            assert gs == hs == 200, (route, gs, hs)
            assert len(gb) > 0 and hb == b""
            assert hh["content-length"] == gh["content-length"] == str(len(gb))
            assert hh["content-type"] == gh["content-type"]
            assert hh["cache-control"] == "no-store"
            assert hh["x-content-type-options"] == "nosniff"

        # /rom
        has_rom = serve.find_rom() is not None
        gs, gh, gb = request(port, "GET", "/rom")
        hs, hh, hb = request(port, "HEAD", "/rom")
        if allow_rom and has_rom:
            assert gs == hs == 200, (gs, hs)
            assert len(gb) > 0 and hb == b""
            assert hh["content-length"] == gh["content-length"] == str(len(gb))
            assert hh["x-rom-name"] == gh["x-rom-name"]
        else:
            assert gs == hs == 404, (allow_rom, has_rom, gs, hs)
            assert hb == b""

        # Missing file
        gs, _, _ = request(port, "GET", "/does-not-exist")
        hs, _, hb = request(port, "HEAD", "/does-not-exist")
        assert gs == hs == 404 and hb == b"", (gs, hs)

        # Path traversal attempt (normalized inside web/ or forbidden)
        gs, _, _ = request(port, "GET", "/../README.md")
        hs, _, hb = request(port, "HEAD", "/../README.md")
        assert gs == hs and gs in (403, 404) and hb == b"", (gs, hs)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def main():
    run_mode(allow_rom=False)
    run_mode(allow_rom=True)
    print("test_serve OK: GET and HEAD match for hosted and loopback modes")


if __name__ == "__main__":
    main()
