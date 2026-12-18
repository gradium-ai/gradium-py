"""Fixtures of the integration tests, which call the live Gradium API.

They are left out of a plain `pytest` run. Run them with:

    GRADIUM_API_KEY=gd_... uv run pytest -m integration

`GRADIUM_BASE_URL` points them at another deployment. The tests spend a few
credits: they synthesize and transcribe a couple of short sentences.
"""

import os
import pathlib

import pytest

from gradium.types import ApiKey, BaseUrl, LanguageCode, VoiceId

INTEGRATION_DIR = pathlib.Path(__file__).parent

VOICE_ID = VoiceId("YTpq7expH9539ERJ")
"""Emma, a voice of the public catalog."""

SIMILARITY_VOICE_ID = VoiceId("Bla6SbVMczYnOhfK")
"""Marlowe. Voice similarity only covers the current catalog, not Emma."""

LANGUAGE = LanguageCode("en")
SENTENCE = "The quick brown fox jumps over the lazy dog."
EXPECTED_WORDS = {"quick", "brown", "fox", "lazy", "dog"}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if INTEGRATION_DIR in pathlib.Path(item.path).parents:
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def api_key() -> ApiKey:
    key = os.environ.get("GRADIUM_API_KEY")
    if not key:
        # Skipping would let a misconfigured CI job pass without testing
        # anything.
        pytest.fail("the integration tests need GRADIUM_API_KEY")
    return ApiKey(key)


@pytest.fixture(scope="session")
def base_url() -> BaseUrl:
    return BaseUrl(
        os.environ.get("GRADIUM_BASE_URL", "https://api.gradium.ai/api/")
    )


def words(text: str) -> set[str]:
    """The words of a transcript, lowercased and without punctuation."""
    return {
        "".join(c for c in word if c.isalnum()).lower() for word in text.split()
    } - {""}
