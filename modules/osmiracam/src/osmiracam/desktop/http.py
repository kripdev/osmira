"""Local HTTP API, the same as osmiracam-player's (player/src/http.c):
/status, /select/N, /output/M/select/N, /tally/N/off|pvw|pgm, /label/N, /input/N.
GET, POST and PUT alike; form fields in the query string or an url-encoded body.
"""

import json
import logging
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from osmiracam.desktop.engine import Engine

log = logging.getLogger(__name__)

ROUTES = "routes: /status /select/N /output/M/select/N /tally/N/off|pvw|pgm /label/N /input/N"


class _Handler(BaseHTTPRequestHandler):
    server: "EngineServer"

    def do_GET(self) -> None:
        self._handle()

    def do_POST(self) -> None:
        self._handle()

    def do_PUT(self) -> None:
        self._handle()

    def log_message(self, format: str, *args: object) -> None:
        log.debug("%s %s", self.address_string(), format % args)

    def _handle(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode("utf-8", "replace") if length else ""
        parts = urlsplit(self.path)
        query = parse_qs(parts.query, keep_blank_values=True)
        form = parse_qs(body, keep_blank_values=True)
        engine = self.server.engine

        def field(key: str) -> str | None:
            values = query.get(key) or form.get(key)
            return values[0] if values else None

        path = parts.path
        try:
            if path in ("/", "/status"):
                pass
            elif m := re.fullmatch(r"/select/(\d+)", path):
                engine.select(1, int(m[1]))
            elif m := re.fullmatch(r"/output/(\d+)/select/(\d+)", path):
                engine.select(int(m[1]), int(m[2]))
            elif m := re.fullmatch(r"/tally/(\d+)/([a-zA-Z]+)", path):
                engine.set_tally(int(m[1]), m[2])
            elif m := re.fullmatch(r"/label/(\d+)", path):
                text = field("text")
                if text is None:
                    if not body:
                        return self._reply(400, _error("missing text (?text=... or request body)"))
                    text = body  # raw body, as the C player accepts
                engine.set_label(int(m[1]), text)
            elif m := re.fullmatch(r"/input/(\d+)", path):
                url, latency = field("url"), field("latency_ms")
                if url is None and latency is None:
                    return self._reply(400, _error("missing url and/or latency_ms"))
                latency_ms = int(latency) if latency else None
                if latency_ms is not None and not 0 <= latency_ms <= 10000:
                    return self._reply(400, _error("latency_ms: 0 to 10000"))
                engine.set_input(int(m[1]), url, latency_ms)
            else:
                return self._reply(404, _error(ROUTES))
        except ValueError as exc:
            return self._reply(400, _error(str(exc)))
        self._reply(200, engine.status())

    def _reply(self, code: int, data: dict[str, Any]) -> None:
        payload = (json.dumps(data) + "\n").encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def _error(message: str) -> dict[str, Any]:
    return {"ok": False, "error": message}


class EngineServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, engine: Engine, bind: str, port: int) -> None:
        self.engine = engine
        super().__init__((bind, port), _Handler)
