"""Messages of the speech-to-speech endpoint.

`GET /speech/s2s` is a WebSocket that pairs the input side of speech-to-text
with the output side of text-to-speech: the client sends `SetupRequest`, then
`AudioRequest` messages, then `EndOfStreamRequest`. The server answers with
`ReadyResponse`, then `TextResponse` and `AudioResponse` messages, then
`EndOfStreamResponse`.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, TypeAlias

from . import _model
from ._model import UNSET, Unset
from .messages import (
    AudioRequest,
    AudioResponse,
    EndOfStreamRequest,
    EndOfStreamResponse,
    ErrorResponse,
    LogResponse,
    Notice,
    SpokenTextResponse,
    UnknownResponse,
    response_decoder,
)
from .types import (
    AudioFormat,
    ClientReqId,
    EmbeddingId,
    Hertz,
    JsonConfig,
    LogLevel,
    ModelExt,
    ModelName,
    RequestId,
    Residency,
    Samples,
    Seconds,
    StreamName,
    VoiceEmbedding,
    VoiceId,
    VoiceName,
)

__all__ = [
    "AudioRequest",
    "AudioResponse",
    "EndOfStreamRequest",
    "EndOfStreamResponse",
    "ErrorResponse",
    "LogResponse",
    "Notice",
    "ReadyResponse",
    "Request",
    "Response",
    "SetupRequest",
    "TextResponse",
    "UnknownResponse",
    "decode_response",
]

TextResponse: TypeAlias = SpokenTextResponse

# -- Client to server --------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class SetupRequest(_model.Request):
    """First message of a request: how to transcribe and what to speak with.

    Attributes:
        model_name: Speech-to-speech model alias.
        stt_model_name: Model that transcribes the input.
        tts_model_name: Model that synthesizes the output.
        input_format: Encoding of the audio that will be sent.
        output_format: Encoding of the audio sent back.
        voice_id: Voice of the synthesized output.
        voice: Voice name, used when no `voice_id` is given.
        voice_emb: Voice embedding to speak with.
        json_config: Advanced settings, e.g. `{"target_language": "en"}`.
        client_req_id: Correlates the messages of a multiplexed request.
        close_ws_on_eos: Whether the server closes the socket once the
            request is complete.
        retry_for_s: How long the server may retry to allocate a worker.
        log_level: Lowest level of `log` messages to receive. The server
            sends none when unset.
    """

    model_name: ModelName | Unset = UNSET
    stt_model_name: ModelName | None | Unset = UNSET
    tts_model_name: ModelName | None | Unset = UNSET
    input_format: AudioFormat | Unset = UNSET
    output_format: AudioFormat | Unset = UNSET
    voice_id: VoiceId | EmbeddingId | None | Unset = UNSET
    voice: VoiceName | None | Unset = UNSET
    voice_emb: VoiceEmbedding | None | Unset = UNSET
    json_config: JsonConfig | Unset = UNSET
    client_req_id: ClientReqId | None | Unset = UNSET
    close_ws_on_eos: bool | Unset = UNSET
    retry_for_s: Seconds | None | Unset = UNSET
    log_level: LogLevel | None | Unset = UNSET
    type: Literal["setup"] = "setup"


# -- Server to client --------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class ReadyResponse(_model.Response):
    """The server accepted the setup.

    Attributes:
        request_id: Id of the request, for logs and support.
        model_name: The requested model alias.
        model_ext: The model the alias resolved to.
        sample_rate: Sample rate of the output audio.
        frame_size: Size of an output frame, in samples.
        residency: Data residency the session got.
        notices: What to know about the account or the session, e.g. low
            credits. Empty when there is nothing to report.
    """

    request_id: RequestId
    model_name: ModelName
    sample_rate: Hertz
    frame_size: Samples
    model_ext: ModelExt | None = None
    audio_stream_names: list[StreamName] = field(default_factory=list)
    text_stream_names: list[StreamName] = field(default_factory=list)
    residency: Residency | None = None
    notices: list[Notice] = field(default_factory=list)
    client_req_id: ClientReqId | None = None
    type: Literal["ready"] = "ready"


Request: TypeAlias = SetupRequest | AudioRequest | EndOfStreamRequest
"""What a client may send on the WebSocket."""

Response: TypeAlias = (
    ReadyResponse
    | AudioResponse
    | TextResponse
    | LogResponse
    | ErrorResponse
    | EndOfStreamResponse
    | UnknownResponse
)
"""What the server may send on the WebSocket."""

decode_response: Callable[[Any], Response] = response_decoder(
    {
        "ready": ReadyResponse,
        "audio": AudioResponse,
        "text": TextResponse,
        "log": LogResponse,
        "error": ErrorResponse,
        "end_of_stream": EndOfStreamResponse,
    }
)
