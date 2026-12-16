"""One speech request on its own WebSocket.

The input is sent by a background task while the caller reads the output, so
that the server can answer while it is still being fed.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager
from typing import Any, Generic, TypeVar

from gradium_raw import WebSocketStream
from gradium_raw.messages import (
    EndOfStreamResponse,
    ErrorResponse,
    LogResponse,
)
from gradium_raw.types import CloseCode

from .errors import ConnectionClosedError, ProtocolError, ServerError

logger = logging.getLogger("gradium")

NORMAL_CLOSURE = CloseCode(1000)

_LOG_LEVELS = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}

ResponseT = TypeVar("ResponseT")
ReadyT = TypeVar("ReadyT")


def log_server_message(message: LogResponse) -> None:
    """Write a server `log` message to the `gradium` logger, at its level.

    The server sends these, e.g. setup warnings, only when the setup asks for
    them with `log_level`.
    """
    level = _LOG_LEVELS.get(str(message.level).lower(), logging.WARNING)
    logger.log(level, "server: %s", message.message)


def raise_server_error(message: ErrorResponse) -> None:
    raise ServerError(message.message, message.code, message.client_req_id)


class Exchange(Generic[ResponseT]):
    """A request in progress: its socket and the task that feeds it."""

    def __init__(
        self,
        stack: contextlib.AsyncExitStack,
        stream: WebSocketStream[Any, ResponseT],
    ) -> None:
        self._stack = stack
        self._stream = stream
        self._send_error: Exception | None = None
        self._sender: asyncio.Task[None] | None = None
        self._closed = False

    @classmethod
    async def start(
        cls,
        connection: AbstractAsyncContextManager[
            WebSocketStream[Any, ResponseT]
        ],
        requests: AsyncIterator[Any],
    ) -> "Exchange[ResponseT]":
        """Connect and start sending `requests` in the background."""
        stack = contextlib.AsyncExitStack()
        try:
            stream = await stack.enter_async_context(connection)
        except BaseException:
            await stack.aclose()
            raise
        exchange = cls(stack, stream)
        exchange._sender = asyncio.create_task(exchange._pump(requests))
        return exchange

    async def _pump(self, requests: AsyncIterator[Any]) -> None:
        try:
            async for request in requests:
                await self._stream.send(request)
        except Exception as error:
            # The reader is the one the caller awaits: hand it the error, and
            # close the socket so that it stops waiting for the server.
            self._send_error = error
            with contextlib.suppress(Exception):
                await self._stream.close()

    async def _receive(self) -> ResponseT:
        """The next message that is neither a log line nor the end.

        Raises:
            ServerError: On an `error` message.
            ConnectionClosedError: If the socket closed and the request had
                not completed.
        """
        while True:
            message = await self._stream.receive()
            if message is None:
                if self._send_error is not None:
                    raise self._send_error
                raise ConnectionClosedError(
                    self._stream.close_code, self._stream.close_reason
                )
            if isinstance(message, ErrorResponse):
                raise_server_error(message)
            if isinstance(message, LogResponse):
                log_server_message(message)
                continue
            return message

    async def ready(self, ready_type: type[ReadyT]) -> ReadyT:
        """Wait for the answer to the setup.

        Raises:
            ProtocolError: If the server answers with anything else.
        """
        try:
            message = await self._receive()
            if not isinstance(message, ready_type):
                raise ProtocolError(
                    f"expected a `ready` message, got {message!r}"
                )
            return message
        except BaseException:
            await self.aclose()
            raise

    async def messages(self) -> AsyncIterator[ResponseT]:
        """Yield the output of the request, up to its `end_of_stream`.

        The socket is closed when the iteration ends, however it ends.
        """
        try:
            while True:
                try:
                    message = await self._receive()
                except ConnectionClosedError as closed:
                    # A server that closes cleanly without `end_of_stream`
                    # has said all it had to say.
                    if closed.code == NORMAL_CLOSURE:
                        return
                    raise
                if isinstance(message, EndOfStreamResponse):
                    return
                yield message
        finally:
            await self.aclose()

    async def aclose(self) -> None:
        """Stop sending and close the socket."""
        if self._closed:
            return
        self._closed = True
        if self._sender is not None:
            self._sender.cancel()
            await asyncio.gather(self._sender, return_exceptions=True)
        await self._stack.aclose()
