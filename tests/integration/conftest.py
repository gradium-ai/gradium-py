"""Fixtures of the integration tests, which call the live Gradium API.

They are left out of a plain `pytest` run. Run them with:

    GRADIUM_ACCESS_TOKEN=... uv run pytest -m integration

CI gets its access token for its GitHub identity. `GRADIUM_BASE_URL` points
the tests at another deployment. They spend a few credits: they synthesize and
transcribe a couple of short sentences.
"""

import os
import pathlib

import pytest

from gradium.types import (
    BaseUrl,
    HeaderName,
    HeaderValue,
    LanguageCode,
    VoiceId,
)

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
def credentials_env() -> dict[str, str]:
    """The variable the `gradium` command authenticates with."""
    token = os.environ.get("GRADIUM_ACCESS_TOKEN")
    if not token:
        # Skipping would let a misconfigured CI job pass without testing
        # anything.
        pytest.fail("the integration tests need GRADIUM_ACCESS_TOKEN")
    return {"GRADIUM_ACCESS_TOKEN": token}


@pytest.fixture(scope="session")
def credentials(
    credentials_env: dict[str, str],
) -> dict[HeaderName, HeaderValue]:
    """The same as a header, for the clients."""
    token = credentials_env["GRADIUM_ACCESS_TOKEN"]
    return {HeaderName("Authorization"): HeaderValue(f"Bearer {token}")}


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
