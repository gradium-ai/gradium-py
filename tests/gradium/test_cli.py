"""The `gradium` command, run as a user runs it: in its own process."""

import asyncio
import base64
import pathlib
import sys

import pytest

from gradium_testing.fake_api import FakeApi, FakeSocket, speech_script
from gradium_testing.messages import STT_READY, TTS_READY

AUDIO = {
    "type": "audio",
    "audio": base64.b64encode(b"RIFFaudio").decode(),
    "start_s": 0.0,
    "stop_s": 0.08,
}


async def _run(
    api: FakeApi,
    *args: str,
    command: tuple[str, ...] = (sys.executable, "-m", "gradium"),
) -> tuple[int, bytes, str]:
    """Run the CLI against the fake API. Gives its status, stdout and stderr."""
    process = await asyncio.create_subprocess_exec(
        *command,
        *args,
        "--gradium-base-url",
        api.base_url,
        "--api-key",
        "gd_test_key",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=60)
    assert process.returncode is not None
    return process.returncode, stdout, stderr.decode()


async def test_tts_writes_the_audio_to_a_file(
    api: FakeApi, tmp_path: pathlib.Path
):
    # `gradium tts "..." -o out.ogg`: the audio lands in the file, in the
    # format its extension stands for, spoken by the requested voice.
    api.websocket("speech/tts", speech_script(AUDIO, ready=TTS_READY))
    output = tmp_path / "out.ogg"

    status, _, stderr = await _run(
        api, "tts", "Hello world", "--voice-id", "v1", "-o", str(output)
    )

    assert (status, stderr) == (0, "")
    assert output.read_bytes() == b"RIFFaudio"
    assert api.messages[:2] == [
        {"type": "setup", "voice_id": "v1", "output_format": "opus"},
        {"type": "text", "text": "Hello world"},
    ]
    assert api.handshakes[0].headers["x-api-key"] == "gd_test_key"


async def test_tts_writes_the_audio_to_stdout(api: FakeApi):
    # Without `-o` the audio goes to the standard output, to pipe into a
    # player or a file. Nothing else may be written there.
    api.websocket("speech/tts", speech_script(AUDIO, ready=TTS_READY))

    status, stdout, _ = await _run(api, "tts", "Hello")

    assert (status, stdout) == (0, b"RIFFaudio")
    assert api.messages[0] == {"type": "setup", "output_format": "wav"}


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        ([], "Hello world \n"),
        (
            ["--json"],
            '{"text": "Hello", "start_s": 0.5}\n'
            '{"text": "world", "start_s": 1.0}\n'
            '{"request_id": "req-stt"}\n',
        ),
    ],
)
async def test_stt_prints_the_transcript(
    api: FakeApi, tmp_path: pathlib.Path, flags: list[str], expected: str
):
    # `gradium stt file.wav` prints the transcript, as text or as one JSON
    # document per line for scripts, and sends the file with its language.
    api.websocket(
        "speech/asr",
        speech_script(
            {"type": "text", "text": "Hello", "start_s": 0.5},
            {"type": "text", "text": "world", "start_s": 1.0},
            ready=STT_READY,
        ),
    )
    recording = tmp_path / "speech.wav"
    recording.write_bytes(b"RIFF" + bytes(6000))

    status, stdout, stderr = await _run(
        api, "stt", str(recording), "--language", "en", *flags
    )

    assert (status, stderr) == (0, "")
    assert stdout.decode() == expected
    assert api.messages[0] == {
        "type": "setup",
        "input_format": "wav",
        "json_config": '{"language": "en"}',
    }
    sent = b"".join(
        base64.b64decode(m["audio"]) for m in api.messages_of_type("audio")
    )
    assert sent == recording.read_bytes()


async def test_failure_is_reported_on_stderr_with_a_status(api: FakeApi):
    # A refused request must end the command with a non-zero status and the
    # server's reason, so that scripts can react and people can read it.
    async def refuse(socket: FakeSocket) -> None:
        await socket.receive()
        await socket.send(
            {"type": "error", "message": "Invalid voice", "code": 1008}
        )
        await socket.close(code=1008)

    api.websocket("speech/tts", refuse)

    status, stdout, stderr = await _run(
        api, "tts", "Hello", "--voice-id", "nope"
    )

    assert (status, stdout) == (1, b"")
    assert stderr == "gradium: error: Invalid voice (1008)\n"


async def test_malformed_server_message_is_reported_without_a_traceback(
    api: FakeApi,
):
    # A server that breaks the protocol is a failure like any other for
    # someone at a terminal: one line on stderr and a status, no traceback.
    async def no_request_id(socket: FakeSocket) -> None:
        await socket.receive()
        await socket.send({"type": "ready"})
        await socket.receive()

    api.websocket("speech/tts", no_request_id)

    status, stdout, stderr = await _run(api, "tts", "Hello")

    assert (status, stdout) == (1, b"")
    assert stderr.startswith("gradium: error: ReadyResponse is missing")
    assert "Traceback" not in stderr


async def test_installed_command(api: FakeApi):
    # Installing the package must put a `gradium` command on the path:
    # this is what `uvx gradium` and `pip install gradium` users run.
    command = pathlib.Path(sys.executable).parent / "gradium"
    api.websocket("speech/tts", speech_script(AUDIO, ready=TTS_READY))

    status, stdout, _ = await _run(api, "tts", "Hello", command=(str(command),))

    assert (status, stdout) == (0, b"RIFFaudio")
