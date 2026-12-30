"""Messages of the speech-to-text endpoints.

`GET /speech/asr` is a WebSocket: the client sends `SetupRequest`, then
`AudioRequest` and `FlushRequest` messages, then `EndOfStreamRequest`. The
server answers with `ReadyResponse`, then `TextResponse`, `EndTextResponse`,
`StepResponse` and `FlushedResponse` messages, then `EndOfStreamResponse`.

`POST /speech/asr` takes the whole audio as its body and streams back the same
server messages, one JSON document per line.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, TypeAlias

from . import _model
from ._model import UNSET, Unset
from .messages import (
    AudioRequest,
    EndOfStreamRequest,
    EndOfStreamResponse,
    ErrorResponse,
    LogResponse,
    Notice,
    UnknownResponse,
    response_decoder,
)
from .types import (
    AudioFormat,
    ClientReqId,
    FlushId,
    Frames,
    Hertz,
    JsonConfig,
    KeywordBoostId,
    LogLevel,
    ModelExt,
    ModelName,
    Probability,
    RequestId,
    Residency,
    Samples,
    Seconds,
    StepIndex,
    StreamId,
    StreamName,
)

__all__ = [
    "AudioRequest",
    "EndOfStreamRequest",
    "EndOfStreamResponse",
    "EndTextResponse",
    "ErrorResponse",
    "FlushRequest",
    "FlushedResponse",
    "LogResponse",
    "Notice",
    "ReadyResponse",
    "Request",
    "Response",
    "SetupRequest",
    "StepResponse",
    "TextResponse",
    "UnknownResponse",
    "VadPrediction",
    "decode_response",
]

# -- Client to server --------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class SetupRequest(_model.Request):
    """First message of a request: how to transcribe.

    Attributes:
        model_name: Model alias.
        input_format: Encoding of the audio that will be sent.
        json_config: Model settings, e.g. `{"language": "en"}`.
        keyword_boost_id: Stored keyword boost set to apply.
        client_req_id: Correlates the messages of a multiplexed request.
        close_ws_on_eos: Whether the server closes the socket once the
            request is complete.
        retry_for_s: How long the server may retry to allocate a worker.
        log_level: Lowest level of `log` messages to receive. The server
            sends none when unset.
    """

    model_name: ModelName | Unset = UNSET
    input_format: AudioFormat | Unset = UNSET
    json_config: JsonConfig | Unset = UNSET
    keyword_boost_id: KeywordBoostId | None | Unset = UNSET
    client_req_id: ClientReqId | None | Unset = UNSET
    close_ws_on_eos: bool | Unset = UNSET
    retry_for_s: Seconds | None | Unset = UNSET
    log_level: LogLevel | None | Unset = UNSET
    type: Literal["setup"] = "setup"


@dataclass(frozen=True, kw_only=True)
class FlushRequest(_model.Request):
    """Asks the server to transcribe the audio it has buffered.

    Attributes:
        flush_id: Echoed by the matching `FlushedResponse`.
    """

    flush_id: FlushId
    client_req_id: ClientReqId | None | Unset = UNSET
    type: Literal["flush"] = "flush"


# -- Server to client --------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class ReadyResponse(_model.Response):
    """The server accepted the setup.

    Attributes:
        request_id: Id of the request, for logs and support.
        model_name: The requested model alias.
        model_ext: The model the alias resolved to.
        sample_rate: Sample rate of the model. The input is resampled to it.
        frame_size: Size of a model frame, in samples.
        delay_in_frames: Delay of the model, in frames.
        residency: Data residency the session got.
        notices: What to know about the account or the session, e.g. low
            credits. Empty when there is nothing to report.
    """

    request_id: RequestId
    model_name: ModelName
    sample_rate: Hertz
    frame_size: Samples = Samples(0)
    delay_in_frames: Frames = Frames(0)
    model_ext: ModelExt | None = None
    text_stream_names: list[StreamName] = field(default_factory=list)
    residency: Residency | None = None
    notices: list[Notice] = field(default_factory=list)
    client_req_id: ClientReqId | None = None
    type: Literal["ready"] = "ready"


@dataclass(frozen=True, kw_only=True)
class TextResponse(_model.Response):
    """A piece of transcript.

    Attributes:
        start_s: Start time of the piece in the input audio.
    """

    text: str
    start_s: Seconds
    stream_id: StreamId | None = None
    client_req_id: ClientReqId | None = None
    type: Literal["text"] = "text"


@dataclass(frozen=True, kw_only=True)
class EndTextResponse(_model.Response):
    """The end time of the previous `TextResponse`.

    Attributes:
        stop_s: Stop time of the piece in the input audio.
    """

    stop_s: Seconds
    stream_id: StreamId | None = None
    client_req_id: ClientReqId | None = None
    type: Literal["end_text"] = "end_text"


@dataclass(frozen=True, kw_only=True)
class VadPrediction(_model.Response):
    """One voice activity prediction.

    Attributes:
        horizon_s: How far ahead the prediction looks.
        inactivity_prob: Probability that the speaker stays silent for the
            next `horizon_s`.
    """

    horizon_s: Seconds
    inactivity_prob: Probability


@dataclass(frozen=True, kw_only=True)
class StepResponse(_model.Response):
    """Voice activity predictions, sent for every frame of input audio.

    Attributes:
        vad: One prediction per horizon, shortest first.
        step_idx: Index of the frame.
        step_duration_s: Duration of a frame.
        total_duration_s: Duration of the audio processed so far.
        type: `step`, or `vad` on older servers.
    """

    step_idx: StepIndex
    step_duration_s: Seconds
    total_duration_s: Seconds
    vad: list[VadPrediction] = field(default_factory=list)
    client_req_id: ClientReqId | None = None
    type: Literal["step", "vad"] = "step"


@dataclass(frozen=True, kw_only=True)
class FlushedResponse(_model.Response):
    """The audio received before the matching `FlushRequest` is transcribed."""

    flush_id: FlushId
    client_req_id: ClientReqId | None = None
    type: Literal["flushed"] = "flushed"


Request: TypeAlias = (
    SetupRequest | AudioRequest | FlushRequest | EndOfStreamRequest
)
"""What a client may send on the WebSocket."""

Response: TypeAlias = (
    ReadyResponse
    | TextResponse
    | EndTextResponse
    | StepResponse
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
        "text": TextResponse,
        "end_text": EndTextResponse,
        "step": StepResponse,
        "vad": StepResponse,
        "flushed": FlushedResponse,
        "log": LogResponse,
        "error": ErrorResponse,
        "end_of_stream": EndOfStreamResponse,
    }
)
