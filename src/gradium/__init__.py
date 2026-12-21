"""Gradium Python client.

An async client of the Gradium API for speech synthesis, speech recognition,
speech-to-speech, voice management and usage tracking. It is built on
`gradium.api`, the subpackage that mirrors the HTTP and WebSocket API, and adds
what an application needs on top: buffered and streamed requests, audio as
bytes or numpy arrays, errors as exceptions.

Main components:
    GradiumClient: The client. Every operation is one of its methods.
    TTSSetup, STTSetup, S2SSetup: The settings of a speech request.
    speech: The streams and results of the speech requests.
    realtime: Speech connections driven message by message.
    api: The HTTP and WebSocket API, one method per endpoint.
    types: The named scalar types (`VoiceId`, `AudioFormat`, ...).
    schemas: The data structures of the HTTP endpoints.
    tts, stt, s2s: The messages of the speech endpoints.

Example:
    >>> import asyncio
    >>> from gradium import GradiumClient, TTSSetup
    >>> from gradium.types import VoiceId
    >>>
    >>> async def main():
    ...     client = GradiumClient()  # reads GRADIUM_API_KEY
    ...     result = await client.tts(
    ...         TTSSetup(voice_id=VoiceId("YTpq7expH9539ERJ")),
    ...         "Hello, world!",
    ...     )
    ...     with open("hello.wav", "wb") as f:
    ...         f.write(result.raw_data)
    >>>
    >>> asyncio.run(main())
"""

from . import (
    api,
    audio,
    errors,
    realtime,
    s2s,
    schemas,
    speech,
    stt,
    tts,
    types,
)
from .api import UNSET, Unset
from .client import GradiumClient
from .errors import (
    ApiError,
    ConnectionClosedError,
    DecodeError,
    GradiumError,
    ProtocolError,
    ServerError,
)
from .realtime import S2SRealtime, STTRealtime, TTSRealtime
from .speech import (
    AudioChunk,
    S2SResult,
    S2SSetup,
    S2SStream,
    STTResult,
    STTSetup,
    STTStream,
    TextWithTimestamps,
    TTSResult,
    TTSSetup,
    TTSStream,
)
from .version import __version__

__all__ = [
    "UNSET",
    "ApiError",
    "AudioChunk",
    "ConnectionClosedError",
    "DecodeError",
    "GradiumClient",
    "GradiumError",
    "ProtocolError",
    "S2SRealtime",
    "S2SResult",
    "S2SSetup",
    "S2SStream",
    "STTRealtime",
    "STTResult",
    "STTSetup",
    "STTStream",
    "ServerError",
    "TTSRealtime",
    "TTSResult",
    "TTSSetup",
    "TTSStream",
    "TextWithTimestamps",
    "Unset",
    "__version__",
    "api",
    "audio",
    "errors",
    "realtime",
    "s2s",
    "schemas",
    "speech",
    "stt",
    "tts",
    "types",
]
