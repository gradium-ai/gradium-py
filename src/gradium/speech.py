"""Text-to-speech, speech-to-text and speech-to-speech requests.

Each kind of request comes in two forms on `GradiumClient`: a buffered one
(`tts`, `stt`, `s2s`) that returns once the server is done, and a streamed one
(`tts_stream`, `stt_stream`, `s2s_stream`) that hands over the output as it
arrives. This module holds the setups they take and the streams and results
they return.

A stream owns a WebSocket. Reading it to the end closes it; to stop early, use
the stream as an async context manager or call `aclose`.
"""

import dataclasses
import json
from collections.abc import (
    AsyncGenerator,
    AsyncIterable,
    AsyncIterator,
    Iterable,
    Mapping,
)
from dataclasses import dataclass
from typing import Any, TypeAlias

import numpy as np
import numpy.typing as npt

from . import audio as audio_lib
from ._exchange import Exchange
from .api import UNSET, Unset, decode_audio, encode_audio, s2s, stt, tts
from .api.messages import (
    AudioRequest,
    AudioResponse,
    EndOfStreamRequest,
    Notice,
    SpokenTextResponse,
    UnknownResponse,
)
from .api.types import (
    AudioFormat,
    ClientReqId,
    Frames,
    Hertz,
    JsonEncoded,
    RequestId,
    Samples,
    Seconds,
    StreamId,
)

TTSSetup: TypeAlias = tts.SetupRequest
"""Settings of a text-to-speech request: voice, model, output format."""

STTSetup: TypeAlias = stt.SetupRequest
"""Settings of a speech-to-text request: model, input format, language."""

S2SSetup: TypeAlias = s2s.SetupRequest
"""Settings of a speech-to-speech request: models, formats, voice."""

SetupT = Any

TextInput: TypeAlias = str | Iterable[str] | AsyncIterable[str]
"""Text to synthesize: a string, or the pieces of a text as they come."""

AudioStreamInput: TypeAlias = (
    audio_lib.AudioInput
    | Iterable[audio_lib.AudioInput]
    | AsyncIterable[audio_lib.AudioInput]
)
"""Audio to send: a whole recording, or its chunks as they come."""


@dataclass(frozen=True, kw_only=True)
class AudioChunk:
    """A chunk of output audio, decoded.

    Attributes:
        audio: The audio bytes, in the output format of the request.
        start_s: Start time of the chunk in the output audio.
        stop_s: Stop time of the chunk in the output audio.
        stream_id: The audio stream the chunk belongs to.
        client_req_id: The request the chunk belongs to, on a multiplexed
            connection.
    """

    audio: bytes
    start_s: Seconds | None = None
    stop_s: Seconds | None = None
    stream_id: StreamId | None = None
    client_req_id: ClientReqId | None = None

    @classmethod
    def from_response(cls, message: AudioResponse) -> "AudioChunk":
        return cls(
            audio=decode_audio(message.audio),
            start_s=message.start_s,
            stop_s=message.stop_s,
            stream_id=message.stream_id,
            client_req_id=message.client_req_id,
        )


@dataclass(frozen=True, kw_only=True)
class TextWithTimestamps:
    """A piece of text and where it sits in the audio.

    Attributes:
        text: The text.
        start_s: Start time in the audio.
        stop_s: Stop time in the audio. None for a piece of transcript whose
            end the server has not announced yet.
        client_req_id: The request the text belongs to, on a multiplexed
            connection.
        stream_id: The text stream the piece belongs to.
    """

    text: str
    start_s: Seconds
    stop_s: Seconds | None
    client_req_id: ClientReqId | None = None
    stream_id: StreamId | None = None


TTSEvent: TypeAlias = (
    AudioChunk | tts.TextResponse | tts.FlushedResponse | UnknownResponse
)
"""What a text-to-speech stream yields."""

STTEvent: TypeAlias = (
    stt.TextResponse
    | stt.EndTextResponse
    | stt.StepResponse
    | stt.FlushedResponse
    | UnknownResponse
)
"""What a speech-to-text stream yields."""

S2SEvent: TypeAlias = AudioChunk | s2s.TextResponse | UnknownResponse
"""What a speech-to-speech stream yields."""


def wire_setup(setup: SetupT) -> SetupT:
    """The setup as it is sent.

    `json_config` goes out as a JSON string, the one encoding every
    deployment takes.
    """
    config = setup.json_config
    if isinstance(config, Mapping):
        return dataclasses.replace(
            setup, json_config=JsonEncoded(json.dumps(config))
        )
    return setup


def _spoken_text(message: SpokenTextResponse) -> TextWithTimestamps:
    start_s = Seconds(0.0) if message.start_s is None else message.start_s
    return TextWithTimestamps(
        text=message.text or "",
        start_s=start_s,
        stop_s=start_s if message.stop_s is None else message.stop_s,
        client_req_id=message.client_req_id,
        stream_id=message.stream_id,
    )


def _joined(texts: list[TextWithTimestamps]) -> str:
    return " ".join(piece.text for piece in texts)


def _require_pcm(output_format: AudioFormat | None) -> None:
    if output_format is None or not output_format.startswith("pcm"):
        raise ValueError(
            f"the audio is `{output_format}`, not PCM: it has to be decoded"
            " before its samples can be read"
        )


async def tts_requests(
    setup: TTSSetup, text: TextInput
) -> AsyncGenerator[tts.Request, None]:
    """The messages of a text-to-speech request, in order."""
    client_req_id = setup.client_req_id
    yield wire_setup(setup)
    if isinstance(text, str):
        text = [text]
    if isinstance(text, AsyncIterable):
        async for piece in text:
            yield tts.TextRequest(text=piece, client_req_id=client_req_id)
    else:
        for piece in text:
            yield tts.TextRequest(text=piece, client_req_id=client_req_id)
    yield EndOfStreamRequest(client_req_id=client_req_id)


async def audio_requests(
    setup: "STTSetup | S2SSetup", audio: AudioStreamInput
) -> AsyncGenerator[Any, None]:
    """The messages of a request that takes audio, in order."""
    client_req_id = setup.client_req_id
    yield wire_setup(setup)
    async for chunk in audio_lib.chunks(audio):
        yield AudioRequest(
            audio=encode_audio(chunk), client_req_id=client_req_id
        )
    yield EndOfStreamRequest(client_req_id=client_req_id)


class _Stream:
    """What the streams share: they own the socket of one request."""

    _exchange: Exchange[Any]

    async def aclose(self) -> None:
        """Abandon the request and close its connection."""
        await self._exchange.aclose()

    async def __aenter__(self):  # noqa: ANN204
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()


class TTSStream(_Stream):
    """The output of a text-to-speech request, as it arrives.

    Attributes:
        ready: The server's answer to the setup.
        text_with_timestamps: The pieces of text synthesized so far, with
            their place in the audio. It fills up as the stream is read.
    """

    def __init__(
        self,
        exchange: Exchange[tts.Response],
        ready: tts.ReadyResponse,
        setup: TTSSetup,
    ) -> None:
        self._exchange = exchange
        self._messages = exchange.messages()
        self._setup = setup
        self.ready = ready
        self.text_with_timestamps: list[TextWithTimestamps] = []

    @property
    def sample_rate(self) -> Hertz:
        """Sample rate of the output audio."""
        return self.ready.sample_rate

    @property
    def request_id(self) -> RequestId:
        """Id of the request, for logs and support."""
        return self.ready.request_id

    @property
    def notices(self) -> list[Notice]:
        """What to know about the account or the session, e.g. low credits."""
        return self.ready.notices

    @property
    def output_format(self) -> AudioFormat | None:
        """The output format the setup asked for, None if it named none."""
        return _set_or_none(self._setup.output_format)

    async def iter_events(self) -> AsyncIterator[TTSEvent]:
        """Yield everything the server sends: audio, text and the rest.

        Raises:
            ServerError: If the server ends the request with an error.
            ConnectionClosedError: If the connection drops before the end.
        """
        async for message in self._messages:
            if isinstance(message, AudioResponse):
                yield AudioChunk.from_response(message)
            elif isinstance(message, SpokenTextResponse):
                self.text_with_timestamps.append(_spoken_text(message))
                yield message
            elif isinstance(message, tts.FlushedResponse | UnknownResponse):
                yield message

    async def iter_bytes(self) -> AsyncIterator[bytes]:
        """Yield the audio, in the output format of the setup.

        The text that comes along is collected in `text_with_timestamps`.

        Example:
            >>> stream = await client.tts_stream(setup, "Hello world")
            >>> with open("output.wav", "wb") as f:
            ...     async for chunk in stream.iter_bytes():
            ...         f.write(chunk)
        """
        async for event in self.iter_events():
            if isinstance(event, AudioChunk):
                yield event.audio


@dataclass(frozen=True, kw_only=True)
class TTSResult:
    """The whole output of a text-to-speech request.

    Attributes:
        raw_data: The audio, in `output_format`.
        sample_rate: Sample rate of the audio, when the server reports it.
        output_format: The output format the request asked for, None if it
            named none.
        request_id: Id of the request, when the server reports it.
        text_with_timestamps: The pieces of text synthesized, with their
            place in the audio.
    """

    raw_data: bytes
    sample_rate: Hertz | None
    output_format: AudioFormat | None
    request_id: RequestId | None
    text_with_timestamps: list[TextWithTimestamps]

    def pcm16(self) -> npt.NDArray[np.int16]:
        """The samples as `int16`.

        Raises:
            ValueError: If the request did not ask for a PCM output format.
        """
        _require_pcm(self.output_format)
        return audio_lib.pcm16_array(self.raw_data)

    def pcm(self) -> npt.NDArray[np.float32]:
        """The samples as `float32` in [-1, 1).

        Raises:
            ValueError: If the request did not ask for a PCM output format.
        """
        _require_pcm(self.output_format)
        return audio_lib.pcm_array(self.raw_data)


class STTStream(_Stream):
    """The output of a speech-to-text request, as it arrives.

    Attributes:
        ready: The server's answer to the setup.
        text_with_timestamps: The pieces of transcript received so far. The
            `stop_s` of a piece is filled in when the server announces it.
    """

    def __init__(
        self,
        exchange: Exchange[stt.Response],
        ready: stt.ReadyResponse,
        setup: STTSetup,
    ) -> None:
        self._exchange = exchange
        self._messages = exchange.messages()
        self._setup = setup
        self.ready = ready
        self.text_with_timestamps: list[TextWithTimestamps] = []

    @property
    def request_id(self) -> RequestId:
        """Id of the request, for logs and support."""
        return self.ready.request_id

    @property
    def notices(self) -> list[Notice]:
        """What to know about the account or the session, e.g. low credits."""
        return self.ready.notices

    @property
    def sample_rate(self) -> Hertz:
        """Sample rate of the model. The input is resampled to it."""
        return self.ready.sample_rate

    @property
    def frame_size(self) -> Samples:
        """Size of a model frame, in samples."""
        return self.ready.frame_size

    @property
    def delay_in_frames(self) -> Frames:
        """Delay of the model, in frames."""
        return self.ready.delay_in_frames

    def _end_text(self, message: stt.EndTextResponse) -> None:
        """Give its end to the last piece of the stream that is missing one."""
        for index in range(len(self.text_with_timestamps) - 1, -1, -1):
            piece = self.text_with_timestamps[index]
            if piece.stream_id == message.stream_id:
                if piece.stop_s is None:
                    self.text_with_timestamps[index] = dataclasses.replace(
                        piece, stop_s=message.stop_s
                    )
                return

    async def iter_events(self) -> AsyncIterator[STTEvent]:
        """Yield everything the server sends: text, the end of each piece,
        voice activity steps and the rest.

        Raises:
            ServerError: If the server ends the request with an error.
            ConnectionClosedError: If the connection drops before the end.
        """
        async for message in self._messages:
            if isinstance(message, stt.TextResponse):
                self.text_with_timestamps.append(
                    TextWithTimestamps(
                        text=message.text,
                        start_s=message.start_s,
                        stop_s=None,
                        client_req_id=message.client_req_id,
                        stream_id=message.stream_id,
                    )
                )
                yield message
            elif isinstance(message, stt.EndTextResponse):
                self._end_text(message)
                yield message
            elif isinstance(
                message,
                stt.StepResponse | stt.FlushedResponse | UnknownResponse,
            ):
                yield message

    async def iter_text(self) -> AsyncIterator[TextWithTimestamps]:
        """Yield the pieces of transcript as they are recognized.

        A piece is yielded as soon as it is known, before its end is: its
        `stop_s` is None. The pieces in `text_with_timestamps` get theirs.

        Example:
            >>> stream = await client.stt_stream(setup, microphone())
            >>> async for piece in stream.iter_text():
            ...     print(f"[{piece.start_s:.2f}s] {piece.text}")
        """
        async for event in self.iter_events():
            if isinstance(event, stt.TextResponse):
                yield self.text_with_timestamps[-1]


@dataclass(frozen=True, kw_only=True)
class STTResult:
    """The whole output of a speech-to-text request.

    Attributes:
        text: The transcript, its pieces joined by spaces.
        text_with_timestamps: The pieces, with their place in the audio.
        request_id: Id of the request, for logs and support.
    """

    text: str
    text_with_timestamps: list[TextWithTimestamps]
    request_id: RequestId | None


class S2SStream(_Stream):
    """The output of a speech-to-speech request, as it arrives.

    Attributes:
        ready: The server's answer to the setup.
        text_with_timestamps: The pieces of text spoken so far, with their
            place in the output audio. It fills up as the stream is read.
    """

    def __init__(
        self,
        exchange: Exchange[s2s.Response],
        ready: s2s.ReadyResponse,
        setup: S2SSetup,
    ) -> None:
        self._exchange = exchange
        self._messages = exchange.messages()
        self._setup = setup
        self.ready = ready
        self.text_with_timestamps: list[TextWithTimestamps] = []

    @property
    def sample_rate(self) -> Hertz:
        """Sample rate of the output audio."""
        return self.ready.sample_rate

    @property
    def frame_size(self) -> Samples:
        """Size of an output frame, in samples."""
        return self.ready.frame_size

    @property
    def request_id(self) -> RequestId:
        """Id of the request, for logs and support."""
        return self.ready.request_id

    @property
    def notices(self) -> list[Notice]:
        """What to know about the account or the session, e.g. low credits."""
        return self.ready.notices

    @property
    def output_format(self) -> AudioFormat | None:
        """The output format the setup asked for, None if it named none."""
        return _set_or_none(self._setup.output_format)

    async def iter_events(self) -> AsyncIterator[S2SEvent]:
        """Yield everything the server sends: audio, text and the rest.

        Raises:
            ServerError: If the server ends the request with an error.
            ConnectionClosedError: If the connection drops before the end.
        """
        async for message in self._messages:
            if isinstance(message, AudioResponse):
                yield AudioChunk.from_response(message)
            elif isinstance(message, SpokenTextResponse):
                self.text_with_timestamps.append(_spoken_text(message))
                yield message
            elif isinstance(message, UnknownResponse):
                yield message

    async def iter_audio(self) -> AsyncIterator[bytes]:
        """Yield the output audio, in the output format of the setup.

        The text that comes along is collected in `text_with_timestamps`.
        """
        async for event in self.iter_events():
            if isinstance(event, AudioChunk):
                yield event.audio


@dataclass(frozen=True, kw_only=True)
class S2SResult:
    """The whole output of a speech-to-speech request.

    Attributes:
        raw_data: The output audio, in `output_format`.
        sample_rate: Sample rate of the output audio.
        output_format: The output format the request asked for, None if it
            named none.
        request_id: Id of the request, for logs and support.
        text: The text spoken, its pieces joined by spaces.
        text_with_timestamps: The pieces, with their place in the audio.
    """

    raw_data: bytes
    sample_rate: Hertz | None
    output_format: AudioFormat | None
    request_id: RequestId | None
    text: str
    text_with_timestamps: list[TextWithTimestamps]

    def pcm16(self) -> npt.NDArray[np.int16]:
        """The output samples as `int16`.

        Raises:
            ValueError: If the request did not ask for a PCM output format.
        """
        _require_pcm(self.output_format)
        return audio_lib.pcm16_array(self.raw_data)

    def pcm(self) -> npt.NDArray[np.float32]:
        """The output samples as `float32` in [-1, 1).

        Raises:
            ValueError: If the request did not ask for a PCM output format.
        """
        _require_pcm(self.output_format)
        return audio_lib.pcm_array(self.raw_data)


def _set_or_none(value: "AudioFormat | Unset") -> AudioFormat | None:
    return None if value is UNSET else value


async def collect_tts(stream: TTSStream) -> TTSResult:
    """Read a text-to-speech stream to its end."""
    chunks = [chunk async for chunk in stream.iter_bytes()]
    return TTSResult(
        raw_data=b"".join(chunks),
        sample_rate=stream.sample_rate,
        output_format=stream.output_format,
        request_id=stream.request_id,
        text_with_timestamps=stream.text_with_timestamps,
    )


async def collect_stt(stream: STTStream) -> STTResult:
    """Read a speech-to-text stream to its end."""
    async for _ in stream.iter_events():
        pass
    return STTResult(
        text=_joined(stream.text_with_timestamps),
        text_with_timestamps=stream.text_with_timestamps,
        request_id=stream.request_id,
    )


async def collect_s2s(stream: S2SStream) -> S2SResult:
    """Read a speech-to-speech stream to its end."""
    chunks = [chunk async for chunk in stream.iter_audio()]
    return S2SResult(
        raw_data=b"".join(chunks),
        sample_rate=stream.sample_rate,
        output_format=stream.output_format,
        request_id=stream.request_id,
        text=_joined(stream.text_with_timestamps),
        text_with_timestamps=stream.text_with_timestamps,
    )
