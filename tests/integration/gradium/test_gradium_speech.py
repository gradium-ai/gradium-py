"""Speech requests against the live API, through the high level client."""

import asyncio
import logging

import numpy as np
import pytest
from integration.conftest import EXPECTED_WORDS, SENTENCE, VOICE_ID, words

from gradium import (
    AudioChunk,
    GradiumClient,
    S2SSetup,
    ServerError,
    STTSetup,
    TTSSetup,
)
from gradium.api import stt, tts
from gradium.types import (
    AudioFormat,
    FlushId,
    LogLevel,
    ModelName,
    VoiceId,
)

ENGLISH = {"language": "en"}


async def test_tts_then_stt_round_trip(
    client: GradiumClient, spoken_wav: bytes
):
    # The two halves of the product checked against each other: what was
    # synthesized from a sentence transcribes back to its words, and each
    # piece of the transcript has a start and an end in the audio.
    setup = STTSetup(input_format=AudioFormat("wav"), json_config=ENGLISH)

    result = await client.stt(setup, spoken_wav)

    assert EXPECTED_WORDS <= words(result.text), (SENTENCE, result.text)
    assert result.request_id
    timed = result.text_with_timestamps
    assert all(t.stop_s is not None and t.stop_s >= t.start_s for t in timed)
    assert [t.start_s for t in timed] == sorted(t.start_s for t in timed)


async def test_tts_pcm_result_matches_its_timestamps(client: GradiumClient):
    # PCM output is what audio pipelines consume: the samples, the sample
    # rate and the word timestamps have to agree with each other.
    setup = TTSSetup(voice_id=VOICE_ID, output_format=AudioFormat("pcm"))

    result = await client.tts(setup, "Hello, this is a test.")

    assert result.sample_rate == 48000
    samples = result.pcm16()
    duration = len(samples) / result.sample_rate
    assert 0.5 < duration < 15
    assert float(np.abs(result.pcm()).max()) > 0.01
    assert words(" ".join(t.text for t in result.text_with_timestamps)) >= {
        "hello",
        "test",
    }
    last = result.text_with_timestamps[-1]
    assert last.stop_s is not None and last.stop_s <= duration + 0.5


async def test_tts_stream_from_an_async_text_source(client: GradiumClient):
    # Text arriving piece by piece, as from a language model, is spoken as
    # it comes: audio is produced without waiting for the whole text.
    async def pieces():
        for piece in ["Hello,", "this text", "arrives in pieces."]:
            yield piece
            await asyncio.sleep(0.05)

    setup = TTSSetup(voice_id=VOICE_ID, output_format=AudioFormat("pcm"))

    async with await client.tts_stream(setup, pieces()) as stream:
        chunks = [chunk async for chunk in stream.iter_bytes()]

    assert len(chunks) > 1
    assert stream.request_id
    assert words(" ".join(t.text for t in stream.text_with_timestamps)) >= {
        "hello",
        "pieces",
    }


async def test_invalid_voice_raises_the_server_error(client: GradiumClient):
    # The refusal of the server becomes an exception with its reason.
    setup = TTSSetup(voice_id=VoiceId("this-voice-does-not-exist"))

    with pytest.raises(ServerError) as error:
        await client.tts(setup, "Hello.")

    assert error.value.message and error.value.code is not None


async def test_server_warnings_reach_the_logger(
    client: GradiumClient, caplog: pytest.LogCaptureFixture
):
    # With `log_level`, a misspelt setting shows up in the application's
    # logs instead of being silently ignored.
    caplog.set_level(logging.WARNING, logger="gradium")
    setup = TTSSetup(
        voice_id=VOICE_ID,
        json_config={"tmep": 0.3},
        log_level=LogLevel("warning"),
    )

    await client.tts(setup, "Hello.")

    assert any("tmep" in record.getMessage() for record in caplog.records)


async def test_realtime_text_to_speech(client: GradiumClient):
    # Sending and receiving run side by side on a realtime connection.
    setup = TTSSetup(voice_id=VOICE_ID, output_format=AudioFormat("pcm"))

    async with client.tts_realtime(setup) as connection:

        async def send() -> None:
            for word in "Hello from the realtime connection.".split():
                await connection.send_text(word)
            await connection.send_eos()

        async def receive() -> list:
            return [event async for event in connection]

        _, events = await asyncio.gather(send(), receive())

    assert isinstance(connection.ready, tts.ReadyResponse)
    assert (
        sum(len(e.audio) for e in events if isinstance(e, AudioChunk)) > 48000
    )
    assert any(isinstance(e, tts.EndOfStreamResponse) for e in events)


async def test_realtime_speech_to_text(
    client: GradiumClient, spoken_wav: bytes
):
    # Audio is pushed chunk by chunk, a flush is acknowledged, and the
    # transcript and the voice activity steps come back on the connection.
    setup = STTSetup(input_format=AudioFormat("wav"), json_config=ENGLISH)

    async with client.stt_realtime(
        setup, wait_for_ready_on_start=True
    ) as connection:
        assert connection.ready is not None and connection.ready.request_id
        for start in range(0, len(spoken_wav), 4096):
            await connection.send_audio(spoken_wav[start : start + 4096])
        await connection.send_flush(FlushId(3))
        await connection.send_eos()
        events = [event async for event in connection]

    transcript = " ".join(
        e.text for e in events if isinstance(e, stt.TextResponse)
    )
    assert EXPECTED_WORDS <= words(transcript), (SENTENCE, transcript)
    assert [
        e.flush_id for e in events if isinstance(e, stt.FlushedResponse)
    ] == [3]
    assert any(isinstance(e, stt.StepResponse) for e in events)


async def test_speech_to_speech(client: GradiumClient, spoken_wav: bytes):
    # English speech in, French speech and its text out.
    setup = S2SSetup(
        model_name=ModelName("s2s-translate"),
        stt_model_name=ModelName("stt-translate"),
        tts_model_name=ModelName("default"),
        input_format=AudioFormat("wav"),
        output_format=AudioFormat("pcm"),
        voice_id=VOICE_ID,
        json_config={"target_language": "fr"},
    )

    result = await client.s2s(setup, spoken_wav)

    assert result.text.strip()
    assert result.sample_rate and len(result.pcm16()) > result.sample_rate // 2
    assert result.request_id
