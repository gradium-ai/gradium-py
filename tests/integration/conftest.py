"""Fixtures of the integration tests, which call the live Gradium API.

They are left out of a plain `pytest` run. Run them with:

    GRADIUM_API_KEY=... uv run pytest -m integration

The clients and the CLI take their credentials from the environment, as an
application would: `GRADIUM_API_KEY`, `GRADIUM_ACCESS_TOKEN`, or a workload
identity. CI sets only `GRADIUM_PROVIDER_UID`, so that every test goes through
the exchange of its GitHub identity token. `GRADIUM_BASE_URL` points the tests
at another deployment. They spend a few credits: they synthesize and
transcribe a couple of short sentences.
"""

import os
import pathlib

import pytest

from gradium.types import BaseUrl, LanguageCode, VoiceId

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


CREDENTIALS = (
    "GRADIUM_API_KEY",
    "GRADIUM_ACCESS_TOKEN",
    "GRADIUM_PROVIDER_UID",
)
"""Variables that each give the client something to authenticate with."""

IDENTITY_TOKEN_ENV = (
    "GRADIUM_IDENTITY_TOKEN_FILE",
    "ACTIONS_ID_TOKEN_REQUEST_URL",
    "ACTIONS_ID_TOKEN_REQUEST_TOKEN",
)
"""Where a workload identity finds its identity token."""


@pytest.fixture(scope="session")
def credentials_env() -> dict[str, str]:
    """The variables the clients and the `gradium` command authenticate
    with, for a subprocess that gets nothing else."""
    if not any(os.environ.get(name) for name in CREDENTIALS):
        # Skipping would let a misconfigured CI job pass without testing
        # anything.
        pytest.fail(
            f"the integration tests need one of {', '.join(CREDENTIALS)}"
        )
    return {
        name: os.environ[name]
        for name in (*CREDENTIALS, *IDENTITY_TOKEN_ENV)
        if os.environ.get(name)
    }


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
