from collections.abc import AsyncIterator

import pytest
from integration.conftest import SENTENCE, VOICE_ID

from gradium import GradiumClient
from gradium.api import GradiumApiClient, decode_audio, tts
from gradium.api.types import AudioFormat, BaseUrl

_spoken: dict[str, bytes] = {}


@pytest.fixture
async def client(
    credentials_env: dict[str, str], base_url: BaseUrl
) -> AsyncIterator[GradiumApiClient]:
    """The API client under a `GradiumClient`, which resolves the
    credentials of the environment the way applications get them."""
    async with GradiumClient(base_url=base_url) as gradium:
        yield gradium.api


@pytest.fixture
async def spoken_wav(client: GradiumApiClient) -> bytes:
    """A WAV recording of `SENTENCE`, synthesized once for the whole run."""
    if "wav" not in _spoken:
        audio = b""
        async with client.stream_text_to_speech() as stream:
            await stream.send(
                tts.SetupRequest(
                    voice_id=VOICE_ID, output_format=AudioFormat("wav")
                )
            )
            await stream.send(tts.TextRequest(text=SENTENCE))
            await stream.send(tts.EndOfStreamRequest())
            async for message in stream:
                assert not isinstance(message, tts.ErrorResponse), message
                if isinstance(message, tts.AudioResponse):
                    audio += decode_audio(message.audio)
                elif isinstance(message, tts.EndOfStreamResponse):
                    break
        _spoken["wav"] = audio
    return _spoken["wav"]
