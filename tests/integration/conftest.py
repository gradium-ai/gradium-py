"""Fixtures of the integration tests, which call the live Gradium API.

They are left out of a plain `pytest` run. Run them with:

    GRADIUM_API_KEY=gd_... uv run pytest -m integration

An access token in `GRADIUM_ACCESS_TOKEN` works too: CI has no key, and gets
one for its GitHub identity. `GRADIUM_BASE_URL` points them at another deployment. The tests spend a few
credits: they synthesize and transcribe a couple of short sentences.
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
    """The variable to authenticate with, for `GradiumClient` and the CLI."""
    for name in ("GRADIUM_API_KEY", "GRADIUM_ACCESS_TOKEN"):
        if value := os.environ.get(name):
            return {name: value}
    # Skipping would let a misconfigured CI job pass without testing anything.
    pytest.fail(
        "the integration tests need GRADIUM_API_KEY or GRADIUM_ACCESS_TOKEN"
    )


@pytest.fixture(scope="session")
def credentials(
    credentials_env: dict[str, str],
) -> dict[HeaderName, HeaderValue]:
    """The same as a header, for `GradiumApiClient`, which reads no variable."""
    if key := credentials_env.get("GRADIUM_API_KEY"):
        return {HeaderName("x-api-key"): HeaderValue(key)}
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
