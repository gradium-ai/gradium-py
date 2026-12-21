from collections.abc import AsyncIterator

import pytest
from integration.conftest import SENTENCE, VOICE_ID

from gradium_api import GradiumApiClient, decode_audio, tts
from gradium_api.types import ApiKey, AudioFormat, BaseUrl

_spoken: dict[str, bytes] = {}


@pytest.fixture
async def client(
    api_key: ApiKey, base_url: BaseUrl
) -> AsyncIterator[GradiumApiClient]:
    async with GradiumApiClient(
        api_key=api_key, base_url=base_url
    ) as api_client:
        yield api_client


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
