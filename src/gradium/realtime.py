"""Speech connections driven message by message.

Where the streams of `gradium.speech` run one request from a known input, a
realtime connection leaves both directions to the caller: send text or audio
whenever it is available, read what comes back in another task. It also keeps
its socket for several requests when the setup sets `close_ws_on_eos=False`,
each one tagged with its own `client_req_id`.

Example:
    >>> setup = TTSSetup(voice_id=VoiceId("YTpq7expH9539ERJ"))
    >>> async with client.tts_realtime(setup) as tts:
    ...     async def send():
    ...         for word in "Hello world".split():
    ...             await tts.send_text(word)
    ...         await tts.send_eos()
    ...
    ...     async def receive():
    ...         async for event in tts:
    ...             if isinstance(event, AudioChunk):
    ...                 play(event.audio)
    ...
    ...     await asyncio.gather(send(), receive())
"""

import contextlib
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any, Generic, TypeAlias, TypeVar

from . import audio as audio_lib
from ._exchange import log_notices, log_server_message, raise_server_error
from .api import (
    UNSET,
    Unset,
    WebSocketStream,
    encode_audio,
    s2s,
    stt,
    tts,
)
from .api.messages import (
    AudioRequest,
    AudioResponse,
    EndOfStreamRequest,
    ErrorResponse,
    LogResponse,
    UnknownResponse,
)
from .api.types import ClientReqId, FlushId
from .errors import ConnectionClosedError, GradiumError, ProtocolError
from .speech import AudioChunk, S2SSetup, STTSetup, TTSSetup, wire_setup

TTSRealtimeEvent: TypeAlias = (
    AudioChunk
    | tts.ReadyResponse
    | tts.TextResponse
    | tts.FlushedResponse
    | tts.LogResponse
    | tts.EndOfStreamResponse
    | UnknownResponse
)
"""What a realtime text-to-speech connection receives."""

STTRealtimeEvent: TypeAlias = (
    stt.ReadyResponse
    | stt.TextResponse
    | stt.EndTextResponse
    | stt.StepResponse
    | stt.FlushedResponse
    | stt.LogResponse
    | stt.EndOfStreamResponse
    | UnknownResponse
)
"""What a realtime speech-to-text connection receives."""

S2SRealtimeEvent: TypeAlias = (
    AudioChunk
    | s2s.ReadyResponse
    | s2s.TextResponse
    | s2s.LogResponse
    | s2s.EndOfStreamResponse
    | UnknownResponse
)
"""What a realtime speech-to-speech connection receives."""

SetupT = TypeVar("SetupT", TTSSetup, STTSetup, S2SSetup)
ReadyT = TypeVar(
    "ReadyT", tts.ReadyResponse, stt.ReadyResponse, s2s.ReadyResponse
)
EventT = TypeVar("EventT")

OptionalReqId: TypeAlias = "ClientReqId | None | Unset"


class _Realtime(Generic[SetupT, ReadyT, EventT]):
    """An open speech WebSocket and the conventions every endpoint shares."""

    _ready_type: type[ReadyT]

    def __init__(
        self,
        connect: Callable[
            [], AbstractAsyncContextManager[WebSocketStream[Any, Any]]
        ],
        setup: SetupT,
        *,
        send_setup_on_start: bool = True,
        wait_for_ready_on_start: bool = False,
    ) -> None:
        self._connect = connect
        self._setup = setup
        self._send_setup_on_start = send_setup_on_start
        self._wait_for_ready_on_start = wait_for_ready_on_start
        self._stack: contextlib.AsyncExitStack | None = None
        self._stream: WebSocketStream[Any, Any] | None = None
        self._ready: ReadyT | None = None

    async def __aenter__(self):  # noqa: ANN204
        stack = contextlib.AsyncExitStack()
        try:
            self._stream = await stack.enter_async_context(self._connect())
            self._stack = stack
            self._ready = None
            if self._send_setup_on_start:
                await self.send_setup(self._setup)
                if self._wait_for_ready_on_start:
                    await self.wait_for_ready()
        except BaseException:
            self._stream = None
            self._stack = None
            await stack.aclose()
            raise
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        stack, self._stack, self._stream = self._stack, None, None
        if stack is not None:
            await stack.aclose()

    def _open_stream(self) -> WebSocketStream[Any, Any]:
        if self._stream is None:
            raise GradiumError(
                "connection not open: use the object in an `async with` block"
            )
        return self._stream

    @property
    def ready(self) -> ReadyT | None:
        """The first `ready` message received, None before it arrives."""
        return self._ready

    async def send_setup(self, setup: SetupT) -> None:
        """Send the setup of a request.

        Done on entry unless the connection was made with
        `send_setup_on_start=False`. On a multiplexed connection, send one
        setup per request, each with its own `client_req_id`.
        """
        await self._open_stream().send(wire_setup(setup))

    async def send_eos(self, client_req_id: OptionalReqId = UNSET) -> None:
        """Tell the server that a request has no more input.

        Args:
            client_req_id: The request to end, on a multiplexed connection.
        """
        await self._open_stream().send(
            EndOfStreamRequest(client_req_id=client_req_id)
        )

    async def _receive(self) -> Any | None:
        """The next message, or None once the socket is closed.

        Raises:
            ServerError: On an `error` message.
        """
        message = await self._open_stream().receive()
        if isinstance(message, ErrorResponse):
            raise_server_error(message)
        if isinstance(message, self._ready_type):
            # One per request on a multiplexed connection: each has notices.
            log_notices(message)
            if self._ready is None:
                self._ready = message
        return message

    async def wait_for_ready(self) -> ReadyT:
        """Wait for the server's answer to the setup.

        The `log` messages that come before it cannot be returned from here:
        they are written to the `gradium` logger.

        Raises:
            ServerError: If the server refuses the setup.
            ProtocolError: If the server answers with anything else.
            ConnectionClosedError: If the connection closes first.
        """
        while True:
            message = await self._receive()
            if message is None:
                stream = self._open_stream()
                raise ConnectionClosedError(
                    stream.close_code, stream.close_reason
                )
            if isinstance(message, LogResponse):
                log_server_message(message)
                continue
            if not isinstance(message, self._ready_type):
                raise ProtocolError(
                    f"expected a `ready` message, got {message!r}"
                )
            return message

    async def recv(self) -> EventT | None:
        """Wait for the next message of the server.

        `log` messages are returned like the others, and are not written to
        the logger. The notices of a `ready` message are both returned with
        it and written to the logger.

        Returns:
            The message, with its audio decoded, or None once the connection
            is closed.

        Raises:
            ServerError: If the server sends an error.
        """
        message = await self._receive()
        if isinstance(message, AudioResponse):
            return AudioChunk.from_response(message)  # ty: ignore[invalid-explicit-return]
        return message

    def __aiter__(self):  # noqa: ANN204
        return self

    async def __anext__(self) -> EventT:
        message = await self.recv()
        if message is None:
            raise StopAsyncIteration
        return message


class TTSRealtime(_Realtime[TTSSetup, tts.ReadyResponse, TTSRealtimeEvent]):
    """A realtime text-to-speech connection.

    Send text as it comes with `send_text`, end the request with `send_eos`,
    and iterate over the connection to receive audio and text.
    """

    _ready_type = tts.ReadyResponse

    async def send_text(
        self, text: str, client_req_id: OptionalReqId = UNSET
    ) -> None:
        """Send a piece of text to synthesize.

        The server joins consecutive pieces with a space: split on
        whitespace, never inside a word.

        Args:
            text: The piece of text.
            client_req_id: The request it belongs to, on a multiplexed
                connection.
        """
        await self._open_stream().send(
            tts.TextRequest(text=text, client_req_id=client_req_id)
        )


class _AudioInput(_Realtime[SetupT, ReadyT, EventT]):
    async def send_audio(
        self,
        audio: audio_lib.AudioInput,
        client_req_id: OptionalReqId = UNSET,
    ) -> None:
        """Send a chunk of input audio.

        Args:
            audio: Bytes in the input format of the setup, or an array of
                PCM samples (`int16`, or floating point in [-1, 1]).
            client_req_id: The request it belongs to, on a multiplexed
                connection.
        """
        await self._open_stream().send(
            AudioRequest(
                audio=encode_audio(audio_lib.to_bytes(audio)),
                client_req_id=client_req_id,
            )
        )


class STTRealtime(_AudioInput[STTSetup, stt.ReadyResponse, STTRealtimeEvent]):
    """A realtime speech-to-text connection.

    Send audio as it is captured with `send_audio`, end the request with
    `send_eos`, and iterate over the connection to receive the transcript and
    the voice activity steps.
    """

    _ready_type = stt.ReadyResponse

    async def send_flush(
        self,
        flush_id: FlushId = FlushId(0),  # noqa: B008
        client_req_id: OptionalReqId = UNSET,
    ) -> None:
        """Ask the server to transcribe the audio it has buffered.

        Args:
            flush_id: Echoed by the `flushed` message that answers.
            client_req_id: The request to flush, on a multiplexed connection.
        """
        await self._open_stream().send(
            stt.FlushRequest(flush_id=flush_id, client_req_id=client_req_id)
        )


class S2SRealtime(_AudioInput[S2SSetup, s2s.ReadyResponse, S2SRealtimeEvent]):
    """A realtime speech-to-speech connection.

    Send audio as it is captured with `send_audio`, end the request with
    `send_eos`, and iterate over the connection to receive the output audio
    and its text.
    """

    _ready_type = s2s.ReadyResponse
