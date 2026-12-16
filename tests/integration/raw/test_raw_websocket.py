"""The speech WebSockets of the live API, through `gradium_raw`."""

import json

from integration.conftest import (
    EXPECTED_WORDS,
    SENTENCE,
    VOICE_ID,
    words,
)

from gradium_raw import (
    GradiumRawClient,
    decode_audio,
    encode_audio,
    s2s,
    stt,
    tts,
)
from gradium_raw.types import (
    AudioFormat,
    BaseUrl,
    ClientReqId,
    FlushId,
    JsonEncoded,
    LogLevel,
    ModelName,
    VoiceId,
)

CHUNK = 4096


def _chunks(audio: bytes) -> list[bytes]:
    return [audio[i : i + CHUNK] for i in range(0, len(audio), CHUNK)]


async def test_text_to_speech(client: GradiumRawClient):
    # The whole documented exchange: `ready` first, then audio with its
    # timing and the text it speaks, then `end_of_stream`.
    messages = []
    async with client.stream_text_to_speech() as stream:
        await stream.send(
            tts.SetupRequest(
                voice_id=VOICE_ID, output_format=AudioFormat("pcm")
            )
        )
        for piece in ["Hello,", "this is a test."]:
            await stream.send(tts.TextRequest(text=piece))
        await stream.send(tts.EndOfStreamRequest())
        async for message in stream:
            messages.append(message)

    ready = messages[0]
    assert isinstance(ready, tts.ReadyResponse)
    assert ready.request_id and ready.sample_rate == 48000
    audio = [m for m in messages if isinstance(m, tts.AudioResponse)]
    texts = [m for m in messages if isinstance(m, tts.TextResponse)]
    assert sum(len(decode_audio(m.audio)) for m in audio) > 48000
    assert all(m.start_s is not None and m.stop_s is not None for m in audio)
    assert words(" ".join(m.text or "" for m in texts)) >= {"hello", "test"}
    assert any(isinstance(m, tts.EndOfStreamResponse) for m in messages)
    assert not any(isinstance(m, tts.ErrorResponse) for m in messages)
    assert stream.close_code == 1000


async def test_text_to_speech_refusal_is_an_error_message(
    client: GradiumRawClient,
):
    # An unknown voice is refused by the server with an `error` message
    # that says why, followed by a close with the same code. The raw client
    # hands the message over instead of raising.
    async with client.stream_text_to_speech() as stream:
        await stream.send(
            tts.SetupRequest(voice_id=VoiceId("this-voice-does-not-exist"))
        )
        await stream.send(tts.TextRequest(text="Hello."))
        await stream.send(tts.EndOfStreamRequest())
        messages = [message async for message in stream]

    errors = [m for m in messages if isinstance(m, tts.ErrorResponse)]
    assert errors and all(error.message for error in errors)
    assert not any(isinstance(m, tts.AudioResponse) for m in messages)
    assert stream.close_code == errors[-1].code


async def test_log_messages_are_opt_in(client: GradiumRawClient):
    # A misspelt setting is silently ignored unless the setup asks for the
    # server's warnings with `log_level`.
    async with client.stream_text_to_speech() as stream:
        await stream.send(
            tts.SetupRequest(
                voice_id=VOICE_ID,
                json_config={"tmep": 0.3},
                log_level=LogLevel("warning"),
            )
        )
        await stream.send(tts.TextRequest(text="Hello."))
        await stream.send(tts.EndOfStreamRequest())
        messages = [message async for message in stream]

    logs = [m for m in messages if isinstance(m, tts.LogResponse)]
    assert any("tmep" in log.message for log in logs), messages
    assert any(isinstance(m, tts.EndOfStreamResponse) for m in messages)


async def test_connection_with_a_temporary_token(
    client: GradiumRawClient, base_url: BaseUrl
):
    # The browser flow: a backend swaps its key for a token, and a client
    # that holds no key connects with it.
    token = await client.generate_temp_token()
    keyless = GradiumRawClient(base_url=base_url)

    async with keyless.stream_text_to_speech(token=token.token) as stream:
        await stream.send(tts.SetupRequest(voice_id=VOICE_ID))
        ready = await stream.receive()

    assert token.expires_at
    assert isinstance(ready, tts.ReadyResponse)


async def test_multiplexed_text_to_speech(client: GradiumRawClient):
    # Two requests on one socket: the server tags its answers with the id
    # of the request they belong to, and keeps the socket open in between.
    ids = [ClientReqId("first"), ClientReqId("second")]
    ended: list[ClientReqId | None] = []
    audio: dict[ClientReqId | None, int] = {}

    async with client.stream_text_to_speech() as stream:
        for req in ids:
            await stream.send(
                tts.SetupRequest(
                    voice_id=VOICE_ID, close_ws_on_eos=False, client_req_id=req
                )
            )
            await stream.send(tts.TextRequest(text="Hello.", client_req_id=req))
            await stream.send(tts.EndOfStreamRequest(client_req_id=req))
        async for message in stream:
            assert not isinstance(message, tts.ErrorResponse), message
            if isinstance(message, tts.AudioResponse):
                audio[message.client_req_id] = audio.get(
                    message.client_req_id, 0
                ) + len(message.audio)
            elif isinstance(message, tts.EndOfStreamResponse):
                ended.append(message.client_req_id)
                if len(ended) == len(ids):
                    break

    assert sorted(ended, key=str) == sorted(ids)
    assert all(audio.get(req, 0) > 0 for req in ids)


async def test_speech_to_text(client: GradiumRawClient, spoken_wav: bytes):
    # A recording goes in chunk by chunk. The transcript comes back in
    # pieces with a start, each closed by an `end_text`, along with voice
    # activity steps and the answer to a flush.
    messages = []
    async with client.stream_speech_to_text() as stream:
        await stream.send(
            stt.SetupRequest(
                input_format=AudioFormat("wav"),
                json_config=JsonEncoded(json.dumps({"language": "en"})),
            )
        )
        for chunk in _chunks(spoken_wav):
            await stream.send(stt.AudioRequest(audio=encode_audio(chunk)))
        await stream.send(stt.FlushRequest(flush_id=FlushId(7)))
        await stream.send(stt.EndOfStreamRequest())
        async for message in stream:
            messages.append(message)

    assert not any(isinstance(m, stt.ErrorResponse) for m in messages), messages
    ready = messages[0]
    assert isinstance(ready, stt.ReadyResponse) and ready.sample_rate > 0
    texts = [m for m in messages if isinstance(m, stt.TextResponse)]
    transcript = " ".join(m.text for m in texts)
    assert EXPECTED_WORDS <= words(transcript), (SENTENCE, transcript)
    assert any(isinstance(m, stt.EndTextResponse) for m in messages)
    steps = [m for m in messages if isinstance(m, stt.StepResponse)]
    assert steps and all(0 <= p.inactivity_prob <= 1 for p in steps[-1].vad)
    flushed = [m for m in messages if isinstance(m, stt.FlushedResponse)]
    assert [m.flush_id for m in flushed] == [7]
    assert isinstance(messages[-1], stt.EndOfStreamResponse)


async def test_speech_to_speech(client: GradiumRawClient, spoken_wav: bytes):
    # English speech goes in, French speech and its text come out.
    messages = []
    async with client.stream_speech_to_speech() as stream:
        await stream.send(
            s2s.SetupRequest(
                model_name=ModelName("s2s-translate"),
                stt_model_name=ModelName("stt-translate"),
                tts_model_name=ModelName("default"),
                input_format=AudioFormat("wav"),
                output_format=AudioFormat("pcm"),
                voice_id=VOICE_ID,
                json_config={"target_language": "fr"},
            )
        )
        for chunk in _chunks(spoken_wav):
            await stream.send(s2s.AudioRequest(audio=encode_audio(chunk)))
        await stream.send(s2s.EndOfStreamRequest())
        async for message in stream:
            messages.append(message)

    assert not any(isinstance(m, s2s.ErrorResponse) for m in messages), messages
    assert isinstance(messages[0], s2s.ReadyResponse)
    assert any(isinstance(m, s2s.AudioResponse) for m in messages)
    assert any(isinstance(m, s2s.TextResponse) and m.text for m in messages)
    assert any(isinstance(m, s2s.EndOfStreamResponse) for m in messages)
