"""WebSocket messages shared by several speech endpoints.

Each endpoint module (`tts`, `stt`, `s2s`) re-exports the ones it uses, next
to its own, and defines the `Request` and `Response` unions of the endpoint.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from ._model import UNSET, Request, Response, Unset, decode
from .types import (
    Base64Audio,
    ClientReqId,
    CloseCode,
    LogLevel,
    NoticeCode,
    Seconds,
    StreamId,
)

# -- Client to server --------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class AudioRequest(Request):
    """A chunk of input audio.

    Attributes:
        audio: The chunk, base64-encoded, in the `input_format` of the setup.
    """

    audio: Base64Audio
    client_req_id: ClientReqId | None | Unset = UNSET
    type: Literal["audio"] = "audio"


@dataclass(frozen=True, kw_only=True)
class EndOfStreamRequest(Request):
    """Tells the server that the request has no more input."""

    client_req_id: ClientReqId | None | Unset = UNSET
    type: Literal["end_of_stream"] = "end_of_stream"


# -- Server to client --------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class AudioResponse(Response):
    """A chunk of synthesized audio.

    Attributes:
        audio: The chunk, base64-encoded, in the `output_format` of the setup.
        start_s: Start time of the chunk in the output audio.
        stop_s: Stop time of the chunk in the output audio.
    """

    audio: Base64Audio
    start_s: Seconds | None = None
    stop_s: Seconds | None = None
    stream_id: StreamId | None = None
    client_req_id: ClientReqId | None = None
    type: Literal["audio"] = "audio"


@dataclass(frozen=True, kw_only=True)
class SpokenTextResponse(Response):
    """A piece of text and where it sits in the synthesized audio."""

    text: str | None = None
    start_s: Seconds | None = None
    stop_s: Seconds | None = None
    stream_id: StreamId | None = None
    client_req_id: ClientReqId | None = None
    type: Literal["text"] = "text"


@dataclass(frozen=True, kw_only=True)
class LogResponse(Response):
    """A server log line, sent when the setup asks for it with `log_level`.

    It does not end the request.
    """

    level: LogLevel
    message: str
    client_req_id: ClientReqId | None = None
    type: Literal["log"] = "log"


@dataclass(frozen=True, kw_only=True)
class Notice(Response):
    """Something to know about the account or the session, carried by the
    `ready` message, e.g. that the organization is low on credits.

    Attributes:
        code: Stable identifier, the one to test in a program. Ignore the
            codes you do not know: new ones may be added.
        message: Text for people. It may be reworded at any time.
    """

    code: NoticeCode
    message: str


@dataclass(frozen=True, kw_only=True)
class ErrorResponse(Response):
    """The request failed. The server closes the socket after it.

    Attributes:
        code: WebSocket close code the server is about to close with.
    """

    message: str
    code: CloseCode | None = None
    client_req_id: ClientReqId | None = None
    type: Literal["error"] = "error"


@dataclass(frozen=True, kw_only=True)
class EndOfStreamResponse(Response):
    """The request is complete."""

    client_req_id: ClientReqId | None = None
    type: Literal["end_of_stream"] = "end_of_stream"


@dataclass(frozen=True, kw_only=True)
class UnknownResponse(Response):
    """A message whose `type` this package does not know.

    Attributes:
        type: The `type` of the message, None when it has none.
        payload: The message as received.
    """

    type: str | None
    payload: Any


def response_decoder(
    by_type: Mapping[str, type[Response]],
) -> Callable[[Any], Any]:
    """Build the function that turns a JSON message into the dataclass
    registered for its `type`, or into an `UnknownResponse`."""

    def decode_response(payload: Any) -> Response:
        message_type = (
            payload.get("type") if isinstance(payload, dict) else None
        )
        if not isinstance(message_type, str):
            return UnknownResponse(type=None, payload=payload)
        cls = by_type.get(message_type)
        if cls is None:
            return UnknownResponse(type=message_type, payload=payload)
        return decode(cls, payload)

    return decode_response
