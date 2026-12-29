"""The HTTP and WebSocket API of Gradium, endpoint by endpoint.

This subpackage stays as close as possible to the HTTP and WebSocket API: one
method per endpoint on `GradiumApiClient`, one dataclass per request, message
and response, with the names and the fields of the API reference.

It makes no assumption about what the server accepts. Nothing is validated
before it is sent, and the fields this subpackage does not know yet go through
`extra`. `gradium.GradiumClient` is the higher level client built on it, and
exposes a `GradiumApiClient` as `GradiumClient.api`.

Modules:
    auth: The credentials a client authenticates with.
    schemas: Requests and responses of the HTTP endpoints.
    tts, stt, s2s: Messages of the speech endpoints.
    types: The named scalar types used by all of them.

Example:
    >>> import asyncio
    >>> from gradium.api import ApiKeyAuth, GradiumApiClient, decode_audio, tts
    >>> from gradium.api.types import ApiKey, AudioFormat, VoiceId
    >>>
    >>> async def main():
    ...     auth = ApiKeyAuth(ApiKey("gd_..."))
    ...     async with GradiumApiClient(auth=auth) as client:
    ...         async with client.stream_text_to_speech() as stream:
    ...             await stream.send(
    ...                 tts.SetupRequest(
    ...                     voice_id=VoiceId("YTpq7expH9539ERJ"),
    ...                     output_format=AudioFormat("wav"),
    ...                 )
    ...             )
    ...             await stream.send(tts.TextRequest(text="Hello, world!"))
    ...             await stream.send(tts.EndOfStreamRequest())
    ...             audio = b""
    ...             async for message in stream:
    ...                 if isinstance(message, tts.AudioResponse):
    ...                     audio += decode_audio(message.audio)
    ...                 elif isinstance(message, tts.ErrorResponse):
    ...                     raise RuntimeError(message.message)
    >>>
    >>> asyncio.run(main())
"""

from . import auth, s2s, schemas, stt, tts, types
from ._model import UNSET, Request, Response, Unset, decode, encode
from .audio import decode_audio, encode_audio
from .auth import AccessTokenAuth, ApiKeyAuth, Auth, HeaderAuth
from .client import API_SOURCE, DEFAULT_BASE_URL, GradiumApiClient
from .errors import ApiError, DecodeError, GradiumApiError, WebSocketError
from .streams import HttpStream, WebSocketStream

__all__ = [
    "API_SOURCE",
    "DEFAULT_BASE_URL",
    "UNSET",
    "AccessTokenAuth",
    "ApiError",
    "ApiKeyAuth",
    "Auth",
    "DecodeError",
    "GradiumApiClient",
    "GradiumApiError",
    "HeaderAuth",
    "HttpStream",
    "Request",
    "Response",
    "Unset",
    "WebSocketError",
    "WebSocketStream",
    "auth",
    "decode",
    "decode_audio",
    "encode",
    "encode_audio",
    "s2s",
    "schemas",
    "stt",
    "tts",
    "types",
]
