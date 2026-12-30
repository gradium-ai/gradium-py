"""Speech connections driven message by message."""

import asyncio
import logging

import numpy as np
import pytest

from gradium import (
    AudioChunk,
    ConnectionClosedError,
    GradiumClient,
    GradiumError,
    ServerError,
    STTSetup,
    TTSSetup,
)
from gradium.api import stt, tts
from gradium.types import AudioFormat, ClientReqId, FlushId, Seconds, VoiceId
from gradium_testing.fake_api import FakeApi, FakeSocket, pcm_base64
from gradium_testing.messages import (
    END_OF_STREAM,
    LOG,
    LOW_CREDITS,
    STT_READY,
    TTS_READY,
)

STEP = {
    "type": "step",
    "step_idx": 0,
    "step_duration_s": 0.08,
    "total_duration_s": 0.08,
}


def _play(*messages: dict, close_code: int = 1000):
    """A server that sends `messages` once it has the setup, then closes."""

    async def script(socket: FakeSocket) -> None:
        await socket.receive()
        await socket.send(*messages)
        await socket.close(code=close_code)

    return script


def _connections(client: GradiumClient):
    """The realtime connection of each endpoint, with the route it uses and
    a `ready` message of that endpoint."""
    return [
        ("speech/tts", client.tts_realtime, TTS_READY),
        ("speech/asr", client.stt_realtime, STT_READY),
        ("speech/s2s", client.s2s_realtime, TTS_READY),
    ]


async def test_duplex_text_to_speech(api: FakeApi, client: GradiumClient):
    # The point of a realtime connection: text is sent while audio is
    # received, and audio arrives decoded.
    async def synthesize(socket: FakeSocket) -> None:
        await socket.receive_until("setup")
        await socket.send(TTS_READY)
        while (message := await socket.receive()) is not None:
            if message["type"] == "text":
                await socket.send(
                    {
                        "type": "audio",
                        "audio": pcm_base64([len(message["text"])]),
                        "start_s": 0.0,
                        "stop_s": 0.08,
                    }
                )
            elif message["type"] == "end_of_stream":
                await socket.send(END_OF_STREAM)
                await socket.close()
                return

    api.websocket("speech/tts", synthesize)
    setup = TTSSetup(voice_id=VoiceId("v1"), json_config={"temp": 0.3})

    async with client.tts_realtime(setup) as connection:

        async def send() -> None:
            for word in ["Hello", "world!"]:
                await connection.send_text(word)
            await connection.send_eos()

        async def receive() -> list:
            return [event async for event in connection]

        _, events = await asyncio.gather(send(), receive())

    assert api.messages[0] == {
        "type": "setup",
        "voice_id": "v1",
        "json_config": '{"temp": 0.3}',
    }
    ready, first, second, end = events
    assert isinstance(ready, tts.ReadyResponse)
    assert connection.ready == ready
    assert (first, second) == (
        AudioChunk(
            audio=b"\x05\x00", start_s=Seconds(0.0), stop_s=Seconds(0.08)
        ),
        AudioChunk(
            audio=b"\x06\x00", start_s=Seconds(0.0), stop_s=Seconds(0.08)
        ),
    )
    assert isinstance(end, tts.EndOfStreamResponse)


async def test_each_log_message_is_delivered_once(
    api: FakeApi, client: GradiumClient, caplog: pytest.LogCaptureFixture
):
    # A server log line must reach the application exactly once, on every
    # endpoint: `recv` returns it without logging it, and `wait_for_ready`,
    # which has no way to return it, logs the one it skips.
    caplog.set_level(logging.DEBUG, logger="gradium")

    for route, connect, ready in _connections(client):
        caplog.clear()
        api.websocket(route, _play(LOG, ready, LOG, END_OF_STREAM))

        async with connect() as connection:
            assert (await connection.wait_for_ready()).request_id
            assert len(caplog.records) == 1
            returned = await connection.recv()
            assert isinstance(returned, tts.LogResponse)
            assert returned.message == LOG["message"]
            assert isinstance(await connection.recv(), tts.EndOfStreamResponse)
            assert await connection.recv() is None

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.WARNING, f"server: {LOG['message']}")
        ], route


async def test_notices_are_logged_once_per_ready_message(
    api: FakeApi, client: GradiumClient, caplog: pytest.LogCaptureFixture
):
    # A notice must reach the application once per request, whether it waits
    # for `ready` or reads it with `recv`, and on a multiplexed connection,
    # where each request has its own `ready`.
    caplog.set_level(logging.DEBUG, logger="gradium")
    logged = (
        logging.INFO,
        f"server notice (low_credits): {LOW_CREDITS['message']}",
    )

    for route, connect, ready in _connections(client):
        caplog.clear()
        with_notice = {**ready, "notices": [LOW_CREDITS]}
        api.websocket(route, _play(with_notice, END_OF_STREAM))

        async with connect() as connection:
            assert (await connection.wait_for_ready()).notices
            assert isinstance(await connection.recv(), tts.EndOfStreamResponse)

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            logged
        ], route

    caplog.clear()

    async def answer_each_setup(socket: FakeSocket) -> None:
        while (message := await socket.receive()) is not None:
            if message["type"] == "setup":
                await socket.send(
                    {
                        **TTS_READY,
                        "client_req_id": message["client_req_id"],
                        "notices": [LOW_CREDITS],
                    }
                )

    api.websocket("speech/tts", answer_each_setup)
    async with client.tts_realtime(send_setup_on_start=False) as connection:
        for name in ["a", "b"]:
            await connection.send_setup(
                TTSSetup(
                    voice_id=VoiceId("v1"),
                    close_ws_on_eos=False,
                    client_req_id=ClientReqId(name),
                )
            )
            ready = await connection.recv()
            assert isinstance(ready, tts.ReadyResponse)
            assert ready.client_req_id == name

    assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
        logged,
        logged,
    ]


async def test_server_error_is_raised(api: FakeApi, client: GradiumClient):
    # An `error` message ends the request: it must interrupt the receive
    # loop, on every endpoint, with the reason and the code.
    for route, connect, _ in _connections(client):
        api.websocket(
            route,
            _play(
                {"type": "error", "message": "Invalid API key", "code": 1008},
                close_code=1008,
            ),
        )

        async with connect() as connection:
            with pytest.raises(ServerError, match="Invalid API key") as error:
                await connection.recv()

        assert error.value.code == 1008, route


async def test_closed_connection_ends_the_iteration(
    api: FakeApi, client: GradiumClient
):
    # Once the server has closed, `recv` says so every time it is asked.
    # A loop that kept waiting, or kept spinning, would never end.
    api.websocket("speech/tts", _play(TTS_READY))

    async with client.tts_realtime() as connection:
        events = [event async for event in connection]
        assert await asyncio.wait_for(connection.recv(), timeout=5) is None
        assert await asyncio.wait_for(connection.recv(), timeout=5) is None

    assert [type(event) for event in events] == [tts.ReadyResponse]


async def test_wait_for_ready_on_start(api: FakeApi, client: GradiumClient):
    # With `wait_for_ready_on_start` the block is entered knowing the
    # server took the setup, and what it answered.
    api.websocket("speech/asr", _play(STT_READY, STEP))

    async with client.stt_realtime(wait_for_ready_on_start=True) as connection:
        ready = connection.ready
        step = await connection.recv()

    assert isinstance(ready, stt.ReadyResponse) and ready.delay_in_frames == 10
    assert isinstance(step, stt.StepResponse)


async def test_waiting_for_a_ready_that_never_comes_fails(
    api: FakeApi, client: GradiumClient
):
    # A server that closes instead of answering must not leave the caller
    # waiting: entering the block fails.
    api.websocket("speech/tts", _play(close_code=1011))

    with pytest.raises(ConnectionClosedError) as error:
        async with client.tts_realtime(wait_for_ready_on_start=True):
            pytest.fail("the block was entered")

    assert error.value.code == 1011


async def test_multiplexed_requests_on_one_connection(
    api: FakeApi, client: GradiumClient
):
    # One socket serves several requests when each message says which one
    # it belongs to: no setup on entry, then one tagged setup per request.
    async def echo(socket: FakeSocket) -> None:
        while (message := await socket.receive()) is not None:
            if message["type"] == "end_of_stream":
                await socket.send(message)

    api.websocket("speech/tts", echo)
    setup = TTSSetup(voice_id=VoiceId("v1"), close_ws_on_eos=False)

    async with client.tts_realtime(send_setup_on_start=False) as connection:
        for name in ["a", "b"]:
            req = ClientReqId(name)
            await connection.send_setup(
                TTSSetup(
                    voice_id=setup.voice_id,
                    close_ws_on_eos=False,
                    client_req_id=req,
                )
            )
            await connection.send_text(f"request {name}", req)
            await connection.send_eos(req)
        ends = [await connection.recv(), await connection.recv()]

    assert [m.get("client_req_id") for m in api.messages] == ["a"] * 3 + [
        "b"
    ] * 3
    assert [end.client_req_id for end in ends] == ["a", "b"]


async def test_speech_to_text_audio_and_flush(
    api: FakeApi, client: GradiumClient
):
    # Audio captured as numpy arrays or as bytes is sent as is, and a flush
    # carries the id that its acknowledgement will echo.
    async def acknowledge(socket: FakeSocket) -> None:
        while (message := await socket.receive()) is not None:
            if message["type"] == "flush":
                await socket.send(
                    {"type": "flushed", "flush_id": message["flush_id"]}
                )

    api.websocket("speech/asr", acknowledge)
    setup = STTSetup(input_format=AudioFormat("pcm"))

    async with client.stt_realtime(setup) as connection:
        await connection.send_audio(np.array([1, 2], dtype=np.int16))
        await connection.send_audio(b"\x03\x00")
        await connection.send_flush(FlushId(42))
        flushed = await connection.recv()

    assert [m["audio"] for m in api.messages_of_type("audio")] == [
        pcm_base64([1, 2]),
        pcm_base64([3]),
    ]
    assert isinstance(flushed, stt.FlushedResponse) and flushed.flush_id == 42


async def test_using_a_connection_outside_its_block_is_an_error(
    client: GradiumClient,
):
    # Sending on a connection that is not open is a programming error. It
    # must say so, not fail on a None deep in the transport.
    connection = client.tts_realtime()

    with pytest.raises(GradiumError, match="async with"):
        await connection.send_text("Hello")
