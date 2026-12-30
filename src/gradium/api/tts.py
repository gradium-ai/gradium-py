"""Messages of the text-to-speech endpoints.

`GET /speech/tts` is a WebSocket: the client sends `SetupRequest`, then
`TextRequest` messages, then `EndOfStreamRequest`. The server answers with
`ReadyResponse`, then `AudioResponse` and `TextResponse` messages, then
`EndOfStreamResponse`.

`POST /speech/tts` takes a `PostRequest` and streams back either the raw audio
or the same server messages, one JSON document per line.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, TypeAlias

from . import _model
from ._model import UNSET, Unset
from .messages import (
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
    PronunciationId,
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
    "AudioResponse",
    "EndOfStreamRequest",
    "EndOfStreamResponse",
    "ErrorResponse",
    "FlushedResponse",
    "LogResponse",
    "Notice",
    "PostRequest",
    "ReadyResponse",
    "Request",
    "Response",
    "SetupRequest",
    "TextRequest",
    "TextResponse",
    "UnknownResponse",
    "decode_response",
]

TextResponse: TypeAlias = SpokenTextResponse

# -- Client to server --------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class SetupRequest(_model.Request):
    """First message of a request: what to synthesize with.

    Attributes:
        model_name: Model alias.
        voice_id: Voice library or custom voice id, or a voice candidate id.
        voice: Voice name, used when no `voice_id` is given.
        voice_emb: Voice embedding to speak with.
        additional_voice_ids: Voices of the additional audio streams.
        additional_voice_embs: Embeddings of the additional audio streams.
        output_format: Encoding of the audio sent back.
        json_config: Advanced model settings.
        pronunciation_id: Pronunciation dictionary to apply.
        client_req_id: Correlates the messages of a multiplexed request.
        close_ws_on_eos: Whether the server closes the socket once the
            request is complete.
        retry_for_s: How long the server may retry to allocate a worker.
        log_level: Lowest level of `log` messages to receive. The server
            sends none when unset.
    """

    model_name: ModelName | Unset = UNSET
    voice_id: VoiceId | EmbeddingId | None | Unset = UNSET
    voice: VoiceName | None | Unset = UNSET
    voice_emb: VoiceEmbedding | None | Unset = UNSET
    additional_voice_ids: Sequence[VoiceId] | Unset = UNSET
    additional_voice_embs: Sequence[VoiceEmbedding] | Unset = UNSET
    output_format: AudioFormat | Unset = UNSET
    json_config: JsonConfig | Unset = UNSET
    pronunciation_id: PronunciationId | None | Unset = UNSET
    client_req_id: ClientReqId | None | Unset = UNSET
    close_ws_on_eos: bool | Unset = UNSET
    retry_for_s: Seconds | None | Unset = UNSET
    log_level: LogLevel | None | Unset = UNSET
    type: Literal["setup"] = "setup"


@dataclass(frozen=True, kw_only=True)
class TextRequest(_model.Request):
    """A chunk of text to synthesize.

    The server joins consecutive chunks with a space: split on whitespace,
    never inside a word.
    """

    text: str
    client_req_id: ClientReqId | None | Unset = UNSET
    type: Literal["text"] = "text"


@dataclass(frozen=True, kw_only=True)
class PostRequest(_model.Request):
    """JSON body of `POST /speech/tts`.

    Attributes:
        text: The text to synthesize.
        only_audio: When true the response body is the raw audio. Otherwise
            it is a stream of server messages, one JSON document per line.
    """

    text: str
    voice_id: VoiceId | EmbeddingId | None | Unset = UNSET
    voice: VoiceName | None | Unset = UNSET
    voice_emb: VoiceEmbedding | None | Unset = UNSET
    additional_voice_ids: Sequence[VoiceId] | Unset = UNSET
    additional_voice_embs: Sequence[VoiceEmbedding] | Unset = UNSET
    output_format: AudioFormat | Unset = UNSET
    model_name: ModelName | Unset = UNSET
    json_config: JsonConfig | Unset = UNSET
    pronunciation_id: PronunciationId | None | Unset = UNSET
    only_audio: bool | Unset = UNSET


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


@dataclass(frozen=True, kw_only=True)
class FlushedResponse(_model.Response):
    """The audio of a `<flush>` tag has all been sent."""

    client_req_id: ClientReqId | None = None
    type: Literal["flushed"] = "flushed"


Request: TypeAlias = SetupRequest | TextRequest | EndOfStreamRequest
"""What a client may send on the WebSocket."""

Response: TypeAlias = (
    ReadyResponse
    | AudioResponse
    | TextResponse
    | FlushedResponse
    | LogResponse
    | ErrorResponse
    | EndOfStreamResponse
    | UnknownResponse
)
"""What the server may send, on the WebSocket or in the POST stream."""

decode_response: Callable[[Any], Response] = response_decoder(
    {
        "ready": ReadyResponse,
        "audio": AudioResponse,
        "text": TextResponse,
        "flushed": FlushedResponse,
        "log": LogResponse,
        "error": ErrorResponse,
        "end_of_stream": EndOfStreamResponse,
    }
)
