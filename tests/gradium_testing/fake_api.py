"""A local stand-in for the Gradium API.

It records what a client sends and answers what the test scripted, so that a
test can state both halves of an exchange: the request that must go out on
the wire, and what the client makes of the answer.
"""

import asyncio
import contextlib
import dataclasses
import json
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from typing import Any

import aiohttp
import multidict
from aiohttp import web

Json = Any

CLOSE_TIMEOUT_S = 0.2


@dataclasses.dataclass
class Recorded:
    """An HTTP request, or the handshake of a WebSocket, as the server saw it."""

    method: str
    path: str
    query: dict[str, str]
    headers: multidict.CIMultiDictProxy[str]
    json: Json = None
    form: dict[str, Any] = dataclasses.field(default_factory=dict)
    body: bytes = b""


@dataclasses.dataclass
class Upload:
    """A file part of a multipart request."""

    filename: str | None
    content_type: str | None
    content: bytes


class FakeSocket:
    """The server side of a WebSocket, speaking JSON."""

    def __init__(self, ws: web.WebSocketResponse, received: list[Json]) -> None:
        self._ws = ws
        self.received = received

    async def send(self, *messages: Json) -> None:
        for message in messages:
            await self._ws.send_str(json.dumps(message))

    async def send_text(self, text: str) -> None:
        await self._ws.send_str(text)

    async def receive(self) -> Json | None:
        """The next client message, None once the client has closed."""
        frame = await self._ws.receive()
        if frame.type is not aiohttp.WSMsgType.TEXT:
            return None
        message = json.loads(frame.data)
        self.received.append(message)
        return message

    async def receive_until(self, message_type: str) -> Json | None:
        """Read the client messages up to the first one of `message_type`."""
        while (message := await self.receive()) is not None:
            if message.get("type") == message_type:
                return message
        return None

    async def close(self, code: int = 1000, reason: str = "") -> None:
        await self._ws.close(code=code, message=reason.encode())


SocketScript = Callable[[FakeSocket], Awaitable[None]]


def speech_script(
    *replies: Json, ready: Json, close: bool = True
) -> SocketScript:
    """The usual shape of a speech request, seen from the server.

    Answer the setup with `ready`, read the input up to `end_of_stream`, send
    `replies` and `end_of_stream`, then close the socket unless told not to.
    """

    async def script(socket: FakeSocket) -> None:
        await socket.receive_until("setup")
        await socket.send(ready)
        await socket.receive_until("end_of_stream")
        await socket.send(*replies, {"type": "end_of_stream"})
        if close:
            await socket.close()
        else:
            await socket.receive()

    return script


class FakeApi:
    """A scripted server, listening on a local port.

    Attributes:
        requests: The HTTP requests received, oldest first.
        handshakes: The WebSocket handshakes received, oldest first.
        messages: The WebSocket messages received, oldest first.
    """

    def __init__(self) -> None:
        self.requests: list[Recorded] = []
        self.handshakes: list[Recorded] = []
        self.messages: list[Json] = []
        self._replies: dict[tuple[str, str], list[web.Response]] = {}
        self._scripts: dict[str, SocketScript] = {}
        self._runner: web.AppRunner | None = None
        self._port = 0
        self._sockets: set[asyncio.Task[Any]] = set()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._port}/api/"

    def reply(
        self,
        method: str,
        path: str,
        *,
        status: int = 200,
        json: Json = None,
        body: bytes | None = None,
        content_type: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        """Script the answer to the next `method` request on `path`.

        Several answers to one route are served in the order they are
        scripted, and the last one is repeated.
        """
        if body is None:
            response = web.json_response(json, status=status, headers=headers)
        else:
            response = web.Response(
                body=body,
                status=status,
                content_type=content_type,
                headers=headers,
            )
        self._replies.setdefault((method, path), []).append(response)

    def websocket(self, path: str, script: SocketScript) -> None:
        """Script the server side of the WebSocket served on `path`."""
        self._scripts[path] = script

    async def _record(self, request: web.Request) -> Recorded:
        recorded = Recorded(
            method=request.method,
            path=request.path.removeprefix("/api/"),
            query=dict(request.query),
            headers=request.headers,
        )
        if request.content_type == "application/json":
            recorded.json = await request.json()
        elif request.content_type == "application/x-www-form-urlencoded":
            recorded.form = dict(await request.post())
        elif request.content_type == "multipart/form-data":
            reader = await request.multipart()
            while (part := await reader.next()) is not None:
                assert isinstance(part, aiohttp.BodyPartReader)
                assert part.name is not None
                content = bytes(await part.read())
                if part.filename is None:
                    recorded.form[part.name] = content.decode()
                else:
                    recorded.form[part.name] = Upload(
                        filename=part.filename,
                        content_type=part.headers.get("Content-Type"),
                        content=content,
                    )
        else:
            recorded.body = await request.read()
        return recorded

    async def _handle(self, request: web.Request) -> web.StreamResponse:
        recorded = await self._record(request)
        script = self._scripts.get(recorded.path)
        if script is not None and request.headers.get("Upgrade"):
            self.handshakes.append(recorded)
            # A real server does not wait long for a client that ignores its
            # close: it drops the connection.
            ws = web.WebSocketResponse(timeout=CLOSE_TIMEOUT_S)
            await ws.prepare(request)
            task = asyncio.current_task()
            assert task is not None
            self._sockets.add(task)
            try:
                await script(FakeSocket(ws, self.messages))
            finally:
                self._sockets.discard(task)
            return ws

        self.requests.append(recorded)
        replies = self._replies.get((recorded.method, recorded.path))
        if not replies:
            return web.json_response(
                {"detail": f"no reply scripted for {recorded.path}"}, status=501
            )
        response = replies.pop(0) if len(replies) > 1 else replies[0]
        # A response object can be sent once: answer with a copy.
        return web.Response(
            body=response.body,
            status=response.status,
            headers=response.headers,
        )

    async def start(self) -> None:
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", self._handle)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        self._port = self._runner.addresses[0][1]

    async def stop(self) -> None:
        for task in list(self._sockets):
            task.cancel()
        if self._runner is not None:
            await self._runner.cleanup()

    def messages_of_type(self, message_type: str) -> list[Json]:
        return [m for m in self.messages if m.get("type") == message_type]


@contextlib.asynccontextmanager
async def running() -> AsyncGenerator[FakeApi, None]:
    api = FakeApi()
    await api.start()
    try:
        yield api
    finally:
        await api.stop()


def pcm_base64(samples: Sequence[int]) -> str:
    """Base64 of 16-bit little-endian PCM samples, as an `audio` field."""
    import base64
    import struct

    return base64.b64encode(struct.pack(f"<{len(samples)}h", *samples)).decode()
