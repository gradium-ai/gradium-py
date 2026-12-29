"""The speech WebSockets: messages in, messages out, and how they end."""

import pytest

from gradium.api import (
    ApiKeyAuth,
    DecodeError,
    GradiumApiClient,
    decode_audio,
    encode_audio,
    s2s,
    stt,
    tts,
)
from gradium.api.types import (
    ApiKey,
    AudioFormat,
    BaseUrl,
    ClientReqId,
    FlushId,
    TempToken,
    UrlPath,
    VoiceId,
)
from gradium.version import __version__
from gradium_testing.fake_api import FakeApi, FakeSocket, speech_script

TTS_READY = {
    "type": "ready",
    "request_id": "r1",
    "model_name": "default",
    "sample_rate": 48000,
    "frame_size": 3840,
}
STT_READY = {
    "type": "ready",
    "request_id": "r1",
    "model_name": "default",
    "sample_rate": 24000,
    "frame_size": 1920,
    "delay_in_frames": 10,
}


async def test_text_to_speech_exchange(api: FakeApi, client: GradiumApiClient):
    # The whole protocol of a request, both ways: the client messages reach
    # the server as the JSON the API documents, and the server messages come
    # back as their dataclasses, in order.
    api.websocket(
        "speech/tts",
        speech_script(
            {"type": "text", "text": "Hello", "start_s": 0.0, "stop_s": 0.4},
            {"type": "audio", "audio": "AAEC", "start_s": 0.0, "stop_s": 0.08},
            ready=TTS_READY,
        ),
    )

    async with client.stream_text_to_speech() as stream:
        await stream.send(
            tts.SetupRequest(
                voice_id=VoiceId("v1"), output_format=AudioFormat("pcm")
            )
        )
        await stream.send(tts.TextRequest(text="Hello"))
        await stream.send(tts.EndOfStreamRequest())
        messages = [message async for message in stream]

    assert api.messages == [
        {"type": "setup", "voice_id": "v1", "output_format": "pcm"},
        {"type": "text", "text": "Hello"},
        {"type": "end_of_stream"},
    ]
    ready, text, audio, end = messages
    assert isinstance(ready, tts.ReadyResponse) and ready.sample_rate == 48000
    assert isinstance(text, tts.TextResponse) and text.stop_s == 0.4
    assert isinstance(audio, tts.AudioResponse)
    assert decode_audio(audio.audio) == b"\x00\x01\x02"
    assert isinstance(end, tts.EndOfStreamResponse)
    assert stream.close_code == 1000


async def test_speech_to_text_exchange(api: FakeApi, client: GradiumApiClient):
    # Audio and flushes go out base64-encoded and numbered as given; the
    # transcript, its end times and the flush acknowledgement come back typed.
    api.websocket(
        "speech/asr",
        speech_script(
            {"type": "text", "text": "Hello", "start_s": 0.5, "stream_id": 0},
            {"type": "end_text", "stop_s": 0.9, "stream_id": 0},
            {"type": "flushed", "flush_id": 7},
            ready=STT_READY,
        ),
    )

    async with client.stream_speech_to_text() as stream:
        await stream.send(stt.SetupRequest(input_format=AudioFormat("pcm")))
        await stream.send(stt.AudioRequest(audio=encode_audio(b"\x00\x01")))
        await stream.send(stt.FlushRequest(flush_id=FlushId(7)))
        await stream.send(stt.EndOfStreamRequest())
        messages = [message async for message in stream]

    assert api.messages[1:3] == [
        {"type": "audio", "audio": "AAE="},
        {"type": "flush", "flush_id": 7},
    ]
    assert [type(m) for m in messages] == [
        stt.ReadyResponse,
        stt.TextResponse,
        stt.EndTextResponse,
        stt.FlushedResponse,
        stt.EndOfStreamResponse,
    ]
    ready, flushed = messages[0], messages[3]
    assert isinstance(ready, stt.ReadyResponse) and ready.delay_in_frames == 10
    assert isinstance(flushed, stt.FlushedResponse) and flushed.flush_id == 7


async def test_speech_to_speech_exchange(
    api: FakeApi, client: GradiumApiClient
):
    # Speech-to-speech takes audio in and gives audio and text back.
    api.websocket(
        "speech/s2s",
        speech_script(
            {"type": "text", "text": "Bonjour", "start_s": 0.0, "stop_s": 0.5},
            {
                "type": "audio",
                "audio": "AAEC",
                "start_s": 0.0,
                "stop_s": 0.08,
                "stream_id": 0,
            },
            ready=TTS_READY,
        ),
    )

    async with client.stream_speech_to_speech() as stream:
        await stream.send(
            s2s.SetupRequest(json_config={"target_language": "fr"})
        )
        await stream.send(s2s.AudioRequest(audio=encode_audio(b"\x00")))
        await stream.send(s2s.EndOfStreamRequest())
        messages = [message async for message in stream]

    assert api.messages[0] == {
        "type": "setup",
        "json_config": {"target_language": "fr"},
    }
    assert [type(m) for m in messages] == [
        s2s.ReadyResponse,
        s2s.TextResponse,
        s2s.AudioResponse,
        s2s.EndOfStreamResponse,
    ]


async def test_error_message_is_returned_like_any_other(
    api: FakeApi, client: GradiumApiClient
):
    # The API client reports what the server says and leaves the judgement
    # to the caller: an `error` is a message, then the close code follows.
    async def refuse(socket: FakeSocket) -> None:
        await socket.receive()
        await socket.send(
            {"type": "error", "message": "Invalid voice", "code": 1008}
        )
        await socket.close(code=1008, reason="policy")

    api.websocket("speech/tts", refuse)

    async with client.stream_text_to_speech() as stream:
        await stream.send(tts.SetupRequest(voice_id=VoiceId("nope")))
        error = await stream.receive()
        after = await stream.receive()
        again = await stream.receive()

    assert isinstance(error, tts.ErrorResponse)
    assert (error.message, error.code) == ("Invalid voice", 1008)
    # Once closed, the stream keeps answering None instead of blocking.
    assert after is None and again is None
    assert (stream.close_code, stream.close_reason) == (1008, "policy")


async def test_malformed_message_is_reported(
    api: FakeApi, client: GradiumApiClient
):
    # Something that is not JSON cannot be handed over as a message: the
    # caller gets an error that holds what was received.
    async def garble(socket: FakeSocket) -> None:
        await socket.send_text("<html>bad gateway</html>")
        await socket.receive()

    api.websocket("speech/tts", garble)

    async with client.stream_text_to_speech() as stream:
        with pytest.raises(DecodeError) as error:
            await stream.receive()

    assert error.value.payload == "<html>bad gateway</html>"


async def test_multiplexed_messages_carry_their_request_id(
    api: FakeApi, client: GradiumApiClient
):
    # Several requests share one socket by tagging every message with a
    # `client_req_id`, which the server echoes on its answers.
    async def echo(socket: FakeSocket) -> None:
        while (message := await socket.receive()) is not None:
            if message["type"] == "end_of_stream":
                await socket.send(message)

    api.websocket("speech/tts", echo)
    req = ClientReqId("req-1")

    async with client.stream_text_to_speech() as stream:
        await stream.send(
            tts.SetupRequest(client_req_id=req, close_ws_on_eos=False)
        )
        await stream.send(tts.TextRequest(text="Hi", client_req_id=req))
        await stream.send(tts.EndOfStreamRequest(client_req_id=req))
        end = await stream.receive()

    assert all(message["client_req_id"] == "req-1" for message in api.messages)
    assert api.messages[0]["close_ws_on_eos"] is False
    assert isinstance(end, tts.EndOfStreamResponse)
    assert end.client_req_id == req


async def test_connection_with_a_temporary_token(api: FakeApi):
    # A browser-side client holds no API key: it connects with the token
    # its backend obtained, passed in the URL.
    api.websocket("speech/tts", speech_script(ready=TTS_READY))
    client = GradiumApiClient(base_url=BaseUrl(api.base_url))

    async with client.stream_text_to_speech(token=TempToken("tmp")) as stream:
        await stream.send(tts.SetupRequest())
        await stream.send(tts.EndOfStreamRequest())
        async for _ in stream:
            pass

    (handshake,) = api.handshakes
    assert handshake.query == {"token": "tmp"}
    assert "x-api-key" not in handshake.headers


async def test_temporary_token_skips_client_auth(api: FakeApi):
    # A temporary token authenticates the WebSocket on its own: the client's
    # `auth` is not asked for headers alongside it.
    api.websocket("speech/tts", speech_script(ready=TTS_READY))
    client = GradiumApiClient(
        auth=ApiKeyAuth(ApiKey("gd_test_key")), base_url=BaseUrl(api.base_url)
    )

    async with client.stream_text_to_speech(token=TempToken("tmp")) as stream:
        await stream.send(tts.SetupRequest())
        await stream.send(tts.EndOfStreamRequest())
        async for _ in stream:
            pass

    (handshake,) = api.handshakes
    assert handshake.query == {"token": "tmp"}
    assert "x-api-key" not in handshake.headers


async def test_websocket_is_authenticated_and_can_be_rerouted(api: FakeApi):
    # The API key goes in the handshake headers. A self-hosted deployment
    # serves the socket on another path, which the caller can name.
    api.websocket("custom/route", speech_script(ready=TTS_READY))
    client = GradiumApiClient(
        auth=ApiKeyAuth(ApiKey("gd_test_key")), base_url=BaseUrl(api.base_url)
    )

    async with client.stream_text_to_speech(
        path=UrlPath("custom/route")
    ) as stream:
        await stream.send(tts.SetupRequest())
        await stream.send(tts.EndOfStreamRequest())
        async for _ in stream:
            pass

    (handshake,) = api.handshakes
    assert handshake.path == "custom/route"
    assert handshake.headers["x-api-key"] == "gd_test_key"
    assert handshake.headers.getall("User-Agent") == [
        f"gradium-py/{__version__}"
    ]
