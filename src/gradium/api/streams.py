"""The two kinds of streams the speech endpoints hand back.

`WebSocketStream` is an open WebSocket that speaks the dataclasses of one
endpoint. `HttpStream` is the body of a streamed HTTP response, read either as
raw bytes or as one JSON message per line.
"""

import json
from collections.abc import AsyncIterator, Callable, Mapping
from typing import Any, Generic, TypeVar

import aiohttp

from ._model import Request, encode
from .errors import DecodeError, WebSocketError
from .types import CloseCode, ContentType, HeaderName, HeaderValue, HttpStatus

RequestT = TypeVar("RequestT", bound=Request)
ResponseT = TypeVar("ResponseT")

_CLOSING = (
    aiohttp.WSMsgType.CLOSE,
    aiohttp.WSMsgType.CLOSING,
    aiohttp.WSMsgType.CLOSED,
)


def _parse(data: str | bytes) -> Any:
    try:
        return json.loads(data)
    except ValueError as error:
        raise DecodeError(
            f"the server sent something that is not JSON: {error}",
            payload=data,
        ) from error


class WebSocketStream(Generic[RequestT, ResponseT]):
    """An open WebSocket of a speech endpoint.

    Messages go out with `send` and come in with `receive`, or by iterating
    over the stream. Nothing is interpreted: an `error` message is returned
    like any other, and the caller decides when the exchange is over.

    Attributes:
        close_code: Code the socket was closed with, None while it is open.
        close_reason: Reason given with the close code, if any.
    """

    def __init__(
        self,
        ws: "aiohttp.ClientWebSocketResponse[Any]",
        decode_response: Callable[[Any], ResponseT],
    ) -> None:
        self._ws = ws
        self._decode_response = decode_response
        self.close_code: CloseCode | None = None
        self.close_reason: str | None = None

    async def send(self, message: RequestT) -> None:
        """Send one message."""
        await self._ws.send_str(json.dumps(encode(message)))

    async def receive(self) -> ResponseT | None:
        """Wait for the next message.

        Returns:
            The message, or None once the socket is closed.

        Raises:
            WebSocketError: If the connection failed.
            DecodeError: If the message is not JSON, or lacks a field the
                API documents as always present.
        """
        while True:
            frame = await self._ws.receive()
            if frame.type in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                return self._decode_response(_parse(frame.data))
            if frame.type in _CLOSING:
                self._record_close(frame)
                return None
            if frame.type is aiohttp.WSMsgType.ERROR:
                raise WebSocketError(
                    f"WebSocket connection failed: {self._ws.exception()!r}"
                ) from self._ws.exception()
            # Anything else (ping, pong, continuation) is not a message.

    def _record_close(self, frame: aiohttp.WSMessage) -> None:
        if self.close_code is not None:
            return
        code = (
            frame.data if isinstance(frame.data, int) else self._ws.close_code
        )
        if code is not None:
            self.close_code = CloseCode(code)
        if isinstance(frame.extra, str) and frame.extra:
            self.close_reason = frame.extra

    @property
    def closed(self) -> bool:
        return self._ws.closed

    async def close(self) -> None:
        """Close the socket. Leaving the `async with` block does it too."""
        await self._ws.close()

    def __aiter__(self) -> AsyncIterator[ResponseT]:
        return self

    async def __anext__(self) -> ResponseT:
        message = await self.receive()
        if message is None:
            raise StopAsyncIteration
        return message


class HttpStream(Generic[ResponseT]):
    """The body of a streamed HTTP response.

    Read it once, with either `iter_bytes` (raw audio) or `iter_messages`
    (one JSON message per line).

    Attributes:
        status: HTTP status code.
        headers: Response headers, e.g. `x-gradium-residency`.
        content_type: MIME type of the body.
    """

    def __init__(
        self,
        response: aiohttp.ClientResponse,
        decode_response: Callable[[Any], ResponseT],
    ) -> None:
        self._response = response
        self._decode_response = decode_response
        self.status = HttpStatus(response.status)
        self.content_type = ContentType(response.content_type)

    @property
    def headers(self) -> Mapping[HeaderName, HeaderValue]:
        # A case-insensitive mapping of plain strings at runtime.
        return self._response.headers  # ty: ignore[invalid-explicit-return]

    async def iter_bytes(self) -> AsyncIterator[bytes]:
        """Yield the body as it arrives."""
        async for chunk in self._response.content.iter_any():
            if chunk:
                yield chunk

    async def read(self) -> bytes:
        """Read the whole body."""
        return await self._response.read()

    async def iter_messages(self) -> AsyncIterator[ResponseT]:
        """Yield the messages of a newline-delimited JSON body.

        A stream that ends without an `end_of_stream` message was cut short
        by an error on the server.

        Raises:
            DecodeError: If a line is not JSON, or lacks a field the API
                documents as always present.
        """
        buffer = b""
        async for chunk in self.iter_bytes():
            buffer += chunk
            *lines, buffer = buffer.split(b"\n")
            for line in lines:
                if line.strip():
                    yield self._decode_response(_parse(line))
        if buffer.strip():
            yield self._decode_response(_parse(buffer))
