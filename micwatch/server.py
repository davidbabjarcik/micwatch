"""Lokálny server: statické súbory UI a WebSocket so stavom. Počúva len na 127.0.0.1."""

from __future__ import annotations

import asyncio
import json
import secrets
import threading
from urllib.parse import parse_qs, urlsplit

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response

from .paths import ui_dir

TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml"}


class Server:
    def __init__(self, controller, port: int = 0, token: str | None = None):
        self.controller = controller
        self.port = port
        self.token = token or secrets.token_urlsafe(24)
        self.ready = threading.Event()
        self.files = {p.name: p for p in ui_dir().iterdir() if p.suffix in TYPES}

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?token={self.token}"

    def _respond(self, status: int, reason: str, content_type: str, body: bytes) -> Response:
        headers = Headers(
            {
                "Content-Type": f"{content_type}; charset=utf-8",
                "Content-Length": str(len(body)),
                "Cache-Control": "no-store",
                "Connection": "close",
            }
        )
        return Response(status, reason, headers, body)

    def process_request(self, connection, request):
        url = urlsplit(request.path)
        if url.path == "/ws":
            # token a pôvod chránia pred inou stránkou otvorenou v prehliadači
            token = parse_qs(url.query).get("token", [""])[0]
            origin = request.headers.get("Origin")
            if secrets.compare_digest(token.encode(), self.token.encode()) and origin in (None, f"http://127.0.0.1:{self.port}"):
                return None
            return self._respond(403, "Forbidden", "text/plain", b"Forbidden")
        file = self.files.get(url.path.lstrip("/") or "index.html")
        if file is None:
            return self._respond(404, "Not Found", "text/plain", b"Not found")
        return self._respond(200, "OK", TYPES[file.suffix], file.read_bytes())

    async def _client(self, websocket) -> None:
        async def push():
            while True:
                await websocket.send(self.controller.latest())
                await asyncio.sleep(0.1)

        sender = asyncio.create_task(push())
        try:
            async for text in websocket:
                try:
                    command = json.loads(text)
                except ValueError:
                    continue
                if isinstance(command, dict) and "cmd" in command:
                    self.controller.commands.put(command)
        except ConnectionClosed:
            pass
        finally:
            sender.cancel()

    async def run(self) -> None:
        async with serve(self._client, "127.0.0.1", self.port, process_request=self.process_request) as server:
            self.port = server.sockets[0].getsockname()[1]
            self.ready.set()
            await server.serve_forever()

    def start(self) -> None:
        threading.Thread(target=lambda: asyncio.run(self.run()), daemon=True).start()
        if not self.ready.wait(10.0):
            raise RuntimeError("Server sa nespustil")
