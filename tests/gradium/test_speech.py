"""Buffered and streamed speech requests of the high level client."""

import asyncio
import base64
import logging

import numpy as np
import pytest

from gradium import (
    AudioChunk,
    ConnectionClosedError,
    GradiumClient,
    ProtocolError,
    S2SSetup,
    ServerError,
    STTSetup,
    TextWithTimestamps,
    TTSSetup,
)
from gradium.api import stt
from gradium.types import AudioFormat, ClientReqId, Seconds, StreamId, VoiceId
from gradium_testing.fake_api import (
    CLOSE_TIMEOUT_S,
    FakeApi,
    FakeSocket,
    pcm_base64,
    speech_script,
)
from gradium_testing.messages import (
    END_OF_STREAM,
    LOG,
    LOW_CREDITS,
    STT_READY,
    TTS_READY,
)

SETUP = TTSSetup(voice_id=VoiceId("v1"), output_format=AudioFormat("pcm"))


def _audio(samples: list[int], start_s: float) -> dict:
    return {
        "type": "audio",
        "audio": pcm_base64(samples),
        "start_s": start_s,
        "stop_s": start_s + 0.08,
    }


def _logged(caplog: pytest.LogCaptureFixture) -> list[tuple[int, str]]:
    return [(r.levelno, r.getMessage()) for r in caplog.records]


async def test_tts_returns_the_audio_and_its_timestamps(
    api: FakeApi, client: GradiumClient
):
    # The buffered request is the simplest way in: text goes out, and the
    # caller gets the whole audio, its sample rate and the place of each
    # word, ready to save or to play.
    api.websocket(
        "speech/tts",
        speech_script(
            {"type": "text", "text": "Hello", "start_s": 0.0, "stop_s": 0.4},
            _audio([1, 2], 0.0),
            {"type": "text", "text": "world", "start_s": 0.4},
            _audio([3], 0.08),
            ready=TTS_READY,
        ),
    )

    result = await client.tts(SETUP, "Hello world")

    assert api.messages == [
        {"type": "setup", "voice_id": "v1", "output_format": "pcm"},
        {"type": "text", "text": "Hello world"},
        {"type": "end_of_stream"},
    ]
    assert result.pcm16().tolist() == [1, 2, 3]
    assert result.pcm().dtype == np.float32
    assert (result.sample_rate, result.request_id) == (48000, "req-tts")
    assert result.output_format == "pcm"
    assert result.text_with_timestamps == [
        TextWithTimestamps(
            text="Hello", start_s=Seconds(0.0), stop_s=Seconds(0.4)
        ),
        # A text without an end is given the one of its start.
        TextWithTimestamps(
            text="world", start_s=Seconds(0.4), stop_s=Seconds(0.4)
        ),
    ]


@pytest.mark.parametrize("asynchronous", [False, True])
async def test_tts_sends_text_piece_by_piece(
    api: FakeApi, client: GradiumClient, asynchronous: bool
):
    # Text often comes from a language model, token after token: each piece
    # must reach the server as it is produced, as its own message.
    api.websocket("speech/tts", speech_script(ready=TTS_READY))
    pieces = ["Hello,", "this is", "streamed."]

    async def generate():
        for piece in pieces:
            yield piece

    await client.tts(SETUP, generate() if asynchronous else pieces)

    assert [m["text"] for m in api.messages_of_type("text")] == pieces


async def test_json_config_is_sent_as_a_json_string(
    api: FakeApi, client: GradiumClient
):
    # Callers write settings as a dict. Self-hosted deployments only take
    # the JSON-encoded form, which the hosted API takes as well.
    api.websocket("speech/tts", speech_script(ready=TTS_READY))
    setup = TTSSetup(json_config={"padding_bonus": -1.5})

    await client.tts(setup, "Hello")

    assert api.messages[0]["json_config"] == '{"padding_bonus": -1.5}'
    # The caller's setup is left as it was.
    assert setup.json_config == {"padding_bonus": -1.5}


async def test_multiplexed_setup_tags_the_whole_request(
    api: FakeApi, client: GradiumClient
):
    # A setup with a `client_req_id` opens a multiplexed request: the server
    # routes every later message by that id.
    api.websocket("speech/tts", speech_script(ready=TTS_READY))

    await client.tts(TTSSetup(client_req_id=ClientReqId("a")), "Hello")

    assert [m.get("client_req_id") for m in api.messages] == ["a", "a", "a"]


async def test_tts_stream_yields_audio_as_it_arrives(
    api: FakeApi, client: GradiumClient
):
    # Streaming exists for latency: the first chunk must be in the caller's
    # hands while the server is still producing the rest.
    release = asyncio.Event()

    async def slow(socket: FakeSocket) -> None:
        await socket.receive_until("setup")
        await socket.send(TTS_READY, _audio([1], 0.0))
        await release.wait()
        await socket.send(_audio([2], 0.08), END_OF_STREAM)
        await socket.close()

    api.websocket("speech/tts", slow)

    stream = await client.tts_stream(SETUP, "Hello")
    chunks = stream.iter_bytes()
    first = await anext(chunks)
    release.set()
    rest = [chunk async for chunk in chunks]

    assert first == b"\x01\x00"
    assert rest == [b"\x02\x00"]
    assert stream.sample_rate == 48000


async def test_stream_ends_with_the_request_not_with_the_socket(
    api: FakeApi, client: GradiumClient
):
    # With `close_ws_on_eos=False` the server keeps the socket open after
    # `end_of_stream`. The request is over all the same: waiting for a close
    # that never comes would hang the caller.
    api.websocket(
        "speech/tts",
        speech_script(_audio([1], 0.0), ready=TTS_READY, close=False),
    )

    result = await asyncio.wait_for(
        client.tts(TTSSetup(close_ws_on_eos=False), "Hello"), timeout=5
    )

    assert result.raw_data == b"\x01\x00"


async def test_refused_setup_raises_the_server_error(
    api: FakeApi, client: GradiumClient
):
    # The reason and the code the server gives are what lets a caller tell
    # a bad voice id from a quota problem.
    async def refuse(socket: FakeSocket) -> None:
        await socket.receive()
        await socket.send(
            {"type": "error", "message": "Invalid voice", "code": 1008}
        )
        await socket.close(code=1008)

    api.websocket("speech/tts", refuse)

    with pytest.raises(ServerError, match="Invalid voice") as error:
        await client.tts(SETUP, "Hello")

    assert (error.value.message, error.value.code) == ("Invalid voice", 1008)


async def test_error_in_the_middle_of_a_stream_is_raised(
    api: FakeApi, client: GradiumClient
):
    # A request that fails halfway must not pass for a short but complete
    # one: the audio received so far is followed by the error.
    async def fail_midway(socket: FakeSocket) -> None:
        await socket.receive_until("setup")
        await socket.send(
            TTS_READY,
            _audio([1], 0.0),
            {"type": "error", "message": "Session is too long", "code": 1008},
        )
        await socket.close(code=1008)

    api.websocket("speech/tts", fail_midway)
    stream = await client.tts_stream(SETUP, "Hello")
    received = []

    with pytest.raises(ServerError, match="Session is too long"):
        async for chunk in stream.iter_bytes():
            received.append(chunk)

    assert received == [b"\x01\x00"]


async def test_slow_reader_still_gets_the_server_error(
    api: FakeApi, client: GradiumClient
):
    # A caller that plays audio in real time reads slower than the server
    # sends. When the server ends the request with an error and closes,
    # the next piece of input fails to send: the caller must still get
    # the audio that arrived and the server's reason, not a bare
    # connection reset.
    async def fail(socket: FakeSocket) -> None:
        await socket.receive_until("setup")
        await socket.send(
            TTS_READY,
            _audio([1], 0.0),
            {"type": "error", "message": "quota exceeded", "code": 1008},
        )
        await socket.close(code=1008)

    api.websocket("speech/tts", fail)

    async def endless():
        while True:
            yield "word"
            await asyncio.sleep(0.01)

    stream = await client.tts_stream(SETUP, endless())
    # Long enough for the server to give up on the close handshake and
    # drop the connection, which makes the client's next send fail.
    await asyncio.sleep(3 * CLOSE_TIMEOUT_S)
    received = []

    with pytest.raises(ServerError, match="quota exceeded"):
        async for chunk in stream.iter_bytes():
            received.append(chunk)

    assert received == [b"\x01\x00"]


@pytest.mark.parametrize("whole_input_sent", [True, False])
async def test_clean_close_without_end_of_stream(
    api: FakeApi, client: GradiumClient, whole_input_sent: bool
):
    # Some deployments close the socket normally without a final
    # `end_of_stream`. Once the whole input is in, that is the end of the
    # request. Before that, the output is cut short and returning it as a
    # result would hide the truncation.
    async def close_early(socket: FakeSocket) -> None:
        await socket.receive_until("setup")
        await socket.send(TTS_READY, _audio([1], 0.0))
        if whole_input_sent:
            await socket.receive_until("end_of_stream")
        await socket.close(code=1000)

    api.websocket("speech/tts", close_early)

    async def endless():
        while True:
            yield "word"
            await asyncio.sleep(0.01)

    if whole_input_sent:
        result = await client.tts(SETUP, "Hello")
        assert result.raw_data == b"\x01\x00"
    else:
        with pytest.raises(ConnectionClosedError):
            await asyncio.wait_for(client.tts(SETUP, endless()), timeout=5)


async def test_failed_request_releases_its_connection(
    api: FakeApi, client: GradiumClient
):
    # A buffered request that fails while reading must close its socket
    # there and then, not when the garbage collector gets to it.
    closed = asyncio.Event()

    async def malformed(socket: FakeSocket) -> None:
        await socket.receive_until("setup")
        await socket.send(TTS_READY, {"type": "audio", "audio": None})
        while await socket.receive() is not None:
            pass
        closed.set()

    api.websocket("speech/tts", malformed)

    with pytest.raises(TypeError) as error:
        await client.tts(SETUP, "Hello")

    # The error is still referenced, as it is in an `except` block or an
    # error tracker: its traceback must not be what keeps the socket open.
    await asyncio.wait_for(closed.wait(), timeout=5)
    assert error.value is not None


async def test_dropped_connection_is_an_error(
    api: FakeApi, client: GradiumClient
):
    # A connection that drops before `end_of_stream` leaves truncated audio.
    # Returning it as a result would hide the failure.
    async def drop(socket: FakeSocket) -> None:
        await socket.receive_until("setup")
        await socket.send(TTS_READY, _audio([1], 0.0))
        await socket.close(code=1011, reason="worker lost")

    api.websocket("speech/tts", drop)

    with pytest.raises(ConnectionClosedError, match="worker lost") as error:
        await client.tts(SETUP, "Hello")

    assert error.value.code == 1011


async def test_anything_but_ready_after_the_setup_is_a_protocol_error(
    api: FakeApi, client: GradiumClient
):
    # A server that does not answer the setup with `ready` is not speaking
    # the protocol: carrying on would misread everything that follows.
    async def skip_ready(socket: FakeSocket) -> None:
        await socket.receive()
        await socket.send(_audio([1], 0.0))
        await socket.receive()

    api.websocket("speech/tts", skip_ready)

    with pytest.raises(ProtocolError, match="ready"):
        await client.tts_stream(SETUP, "Hello")


async def test_failing_input_surfaces_to_the_caller(
    api: FakeApi, client: GradiumClient
):
    # The input is sent by a background task. If the caller's generator
    # fails, the caller must see that failure, and promptly: the server
    # would otherwise wait forever for an end that is never sent.
    async def wait_for_input(socket: FakeSocket) -> None:
        await socket.receive_until("setup")
        await socket.send(TTS_READY)
        await socket.receive_until("end_of_stream")

    api.websocket("speech/tts", wait_for_input)

    async def broken():
        yield "Hello"
        raise LookupError("the language model went away")

    with pytest.raises(LookupError, match="went away"):
        await asyncio.wait_for(client.tts(SETUP, broken()), timeout=5)


async def test_abandoned_stream_stops_sending(
    api: FakeApi, client: GradiumClient
):
    # A caller that stops listening, e.g. on a barge-in, closes the stream.
    # The input must stop flowing and the connection be released.
    closed = asyncio.Event()

    async def serve(socket: FakeSocket) -> None:
        await socket.receive_until("setup")
        await socket.send(TTS_READY, _audio([1], 0.0))
        while await socket.receive() is not None:
            pass
        closed.set()

    api.websocket("speech/tts", serve)

    async def endless():
        while True:
            yield "word"
            await asyncio.sleep(0.01)

    async with await client.tts_stream(SETUP, endless()) as stream:
        await anext(stream.iter_bytes())

    await asyncio.wait_for(closed.wait(), timeout=5)
    assert not api.messages_of_type("end_of_stream")


async def test_log_messages_go_to_the_logger_not_to_the_result(
    api: FakeApi, client: GradiumClient, caplog: pytest.LogCaptureFixture
):
    # Server warnings, e.g. a misspelt setting, are asked for with
    # `log_level`. The buffered and streamed helpers return audio, not
    # messages: the warning must reach the application through logging, at
    # the level the server gave it.
    caplog.set_level(logging.DEBUG, logger="gradium")

    async def with_logs(socket: FakeSocket) -> None:
        await socket.receive_until("setup")
        await socket.send(LOG, TTS_READY)
        await socket.receive_until("end_of_stream")
        await socket.send(
            {**LOG, "level": "info", "message": "late"},
            _audio([1], 0.0),
            {**LOG, "level": "something-new", "message": "odd"},
            END_OF_STREAM,
        )
        await socket.close()

    api.websocket("speech/tts", with_logs)

    result = await client.tts(SETUP, "Hello")

    assert result.raw_data == b"\x01\x00"
    assert _logged(caplog) == [
        (logging.WARNING, "server: unused json_config keys: tmep"),
        (logging.INFO, "server: late"),
        # A level this client does not know is not dropped.
        (logging.WARNING, "server: odd"),
    ]


async def test_stt_returns_the_transcript_with_its_timestamps(
    api: FakeApi, client: GradiumClient
):
    # The server announces the end of a piece of transcript after the piece
    # itself, in an `end_text`. The result must pair them, per text stream.
    api.websocket(
        "speech/asr",
        speech_script(
            {"type": "text", "text": "Hello", "start_s": 0.5, "stream_id": 0},
            {
                "type": "step",
                "step_idx": 1,
                "step_duration_s": 0.08,
                "total_duration_s": 0.08,
                "vad": [],
            },
            {"type": "end_text", "stop_s": 0.9, "stream_id": 0},
            {"type": "text", "text": "world", "start_s": 1.0, "stream_id": 0},
            {"type": "end_text", "stop_s": 1.4, "stream_id": 0},
            ready=STT_READY,
        ),
    )
    setup = STTSetup(
        input_format=AudioFormat("wav"), json_config={"language": "en"}
    )

    result = await client.stt(setup, b"R" * 5000)

    assert api.messages[0] == {
        "type": "setup",
        "input_format": "wav",
        "json_config": '{"language": "en"}',
    }
    sent = b"".join(
        base64.b64decode(m["audio"]) for m in api.messages_of_type("audio")
    )
    assert sent == b"R" * 5000
    assert result.text == "Hello world"
    assert [(t.start_s, t.stop_s) for t in result.text_with_timestamps] == [
        (0.5, 0.9),
        (1.0, 1.4),
    ]
    assert result.request_id == "req-stt"


async def test_stt_stream_gives_text_at_once_and_exposes_voice_activity(
    api: FakeApi, client: GradiumClient
):
    # Live captioning needs each word as soon as it is recognized, before
    # its end is known. Turn-taking needs the voice activity steps.
    api.websocket(
        "speech/asr",
        speech_script(
            {"type": "text", "text": "Hello", "start_s": 0.5},
            {
                "type": "step",
                "step_idx": 1,
                "step_duration_s": 0.08,
                "total_duration_s": 0.08,
                "vad": [{"horizon_s": 2.0, "inactivity_prob": 0.9}],
            },
            {"type": "end_text", "stop_s": 0.9},
            ready=STT_READY,
        ),
    )

    async def microphone():
        yield np.array([0, 1], dtype=np.int16)

    stream = await client.stt_stream(STTSetup(), microphone())
    events = [event async for event in stream.iter_events()]

    text, step, _ = events
    assert isinstance(text, stt.TextResponse)
    assert isinstance(step, stt.StepResponse)
    assert step.vad[0].inactivity_prob == 0.9
    assert stream.delay_in_frames == 10
    assert stream.text_with_timestamps[0].stop_s == 0.9


async def test_stt_iter_text_yields_pieces_before_their_end(
    api: FakeApi, client: GradiumClient
):
    # A piece is yielded when it is recognized: its end, not yet announced,
    # is None rather than a made-up value.
    api.websocket(
        "speech/asr",
        speech_script(
            {"type": "text", "text": "Hello", "start_s": 0.5},
            {"type": "end_text", "stop_s": 0.9},
            ready=STT_READY,
        ),
    )

    stream = await client.stt_stream(STTSetup(), b"audio")
    pieces = [piece async for piece in stream.iter_text()]

    assert pieces == [
        TextWithTimestamps(text="Hello", start_s=Seconds(0.5), stop_s=None)
    ]


@pytest.mark.parametrize(
    ("samples", "expected"),
    [
        (
            np.array([0, 1, -1, 32767, -32768], dtype=np.int16),
            [0, 1, -1, 32767, -32768],
        ),
        # Floats are scaled to 16 bits. Full scale and beyond must saturate:
        # wrapping around would turn the loudest samples into loud clicks.
        (
            np.array([0.0, 0.5, -0.5, 1.0, -1.0, 1.5], dtype=np.float32),
            [0, 16384, -16384, 32767, -32768, 32767],
        ),
        (
            np.array([0.5, 1.0, -1.0, 1.5], dtype=np.float16),
            [16384, 32767, -32768, 32767],
        ),
        (
            np.array([3e38, -3e38], dtype=np.float32),
            [32767, -32768],
        ),
        (np.array([0.25], dtype=np.float64), [8192]),
    ],
)
async def test_numpy_audio_is_sent_as_16_bit_pcm(
    api: FakeApi,
    client: GradiumClient,
    samples: np.ndarray,
    expected: list[int],
):
    # Audio pipelines hold samples in numpy arrays: they must reach the
    # server as the 16-bit little-endian PCM it reads.
    api.websocket("speech/asr", speech_script(ready=STT_READY))

    await client.stt(STTSetup(input_format=AudioFormat("pcm")), samples)

    sent = b"".join(
        base64.b64decode(m["audio"]) for m in api.messages_of_type("audio")
    )
    assert np.frombuffer(sent, dtype="<i2").tolist() == expected


@pytest.mark.parametrize(
    ("samples", "error"),
    [
        (np.zeros(4, dtype=np.int32), TypeError),
        (np.zeros((2, 4), dtype=np.int16), ValueError),
    ],
)
async def test_audio_that_cannot_be_encoded_is_refused(
    api: FakeApi,
    client: GradiumClient,
    samples: np.ndarray,
    error: type[Exception],
):
    # There is no telling what these arrays hold: sending their bytes would
    # produce noise that the server has no way to reject.
    api.websocket("speech/asr", speech_script(ready=STT_READY))

    with pytest.raises(error):
        await asyncio.wait_for(client.stt(STTSetup(), samples), timeout=5)


async def test_setup_values_are_left_to_the_server(
    api: FakeApi, client: GradiumClient
):
    # The client does not know which formats, rates or models the server
    # supports today: it must pass on whatever it is given.
    api.websocket("speech/asr", speech_script(ready=STT_READY))
    setup = STTSetup(input_format=AudioFormat("flac_96000"))

    await client.stt(setup, np.zeros(2, dtype=np.int16))

    assert api.messages[0]["input_format"] == "flac_96000"


async def test_s2s_returns_the_output_audio_and_its_text(
    api: FakeApi, client: GradiumClient
):
    # Speech-to-speech gives back the translated speech and what it says.
    api.websocket(
        "speech/s2s",
        speech_script(
            {
                "type": "text",
                "text": "Bonjour",
                "start_s": 0.0,
                "stop_s": 0.5,
                "stream_id": 0,
            },
            {**_audio([5, 6], 0.0), "stream_id": 0},
            ready=TTS_READY,
        ),
    )
    setup = S2SSetup(
        output_format=AudioFormat("pcm"), json_config={"target_language": "fr"}
    )

    result = await client.s2s(setup, np.array([1, 2], dtype=np.int16))

    assert api.messages[0]["json_config"] == '{"target_language": "fr"}'
    assert result.pcm16().tolist() == [5, 6]
    assert result.text == "Bonjour"
    assert (result.sample_rate, result.request_id) == (48000, "req-tts")


async def test_s2s_stream_events_carry_decoded_audio(
    api: FakeApi, client: GradiumClient
):
    # Callers that need the timing of each chunk read events, whose audio
    # is already decoded.
    api.websocket(
        "speech/s2s",
        speech_script({**_audio([5], 0.16), "stream_id": 0}, ready=TTS_READY),
    )

    stream = await client.s2s_stream(S2SSetup(), b"audio")
    (event,) = [event async for event in stream.iter_events()]

    assert event == AudioChunk(
        audio=b"\x05\x00",
        start_s=Seconds(0.16),
        stop_s=Seconds(0.24),
        stream_id=StreamId(0),
    )


def test_wav_audio_is_not_mistaken_for_samples():
    # Reading the bytes of a WAV or Opus file as PCM samples gives noise.
    from gradium import TTSResult

    result = TTSResult(
        raw_data=b"RIFF",
        sample_rate=None,
        output_format=AudioFormat("wav"),
        request_id=None,
        text_with_timestamps=[],
    )

    with pytest.raises(ValueError, match="not PCM"):
        result.pcm16()


async def test_notices_are_logged_once_and_kept_on_the_stream(
    api: FakeApi, client: GradiumClient, caplog: pytest.LogCaptureFixture
):
    # A low-credits warning comes on `ready` whatever the setup's
    # `log_level`. An application that only reads audio must still learn of
    # it, through logging, and one that cares can test its code.
    caplog.set_level(logging.DEBUG, logger="gradium")
    api.websocket(
        "speech/tts",
        speech_script(
            _audio([1], 0.0), ready={**TTS_READY, "notices": [LOW_CREDITS]}
        ),
    )

    stream = await client.tts_stream(SETUP, "Hello")
    async for _ in stream.iter_events():
        pass

    assert [notice.code for notice in stream.notices] == ["low_credits"]
    assert _logged(caplog) == [
        (logging.INFO, f"server notice (low_credits): {LOW_CREDITS['message']}")
    ]
