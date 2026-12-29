from collections.abc import AsyncIterator

import pytest
from integration.conftest import SENTENCE, VOICE_ID

from gradium import GradiumClient, TTSSetup
from gradium.types import AudioFormat, BaseUrl

_spoken: dict[str, bytes] = {}


@pytest.fixture
async def client(
    credentials_env: dict[str, str], base_url: BaseUrl
) -> AsyncIterator[GradiumClient]:
    # `credentials_env` checks that the environment has what the client reads.
    async with GradiumClient(base_url=base_url) as gradium:
        yield gradium


@pytest.fixture
async def spoken_wav(client: GradiumClient) -> bytes:
    """A WAV recording of `SENTENCE`, synthesized once for the whole run."""
    if "wav" not in _spoken:
        result = await client.tts(
            TTSSetup(voice_id=VOICE_ID, output_format=AudioFormat("wav")),
            SENTENCE,
        )
        _spoken["wav"] = result.raw_data
    return _spoken["wav"]
