from collections.abc import AsyncIterator

import pytest

from gradium import ApiKeyAuth, GradiumClient
from gradium.types import ApiKey, BaseUrl
from gradium_testing.fake_api import FakeApi

CREDENTIAL_ENV = (
    "GRADIUM_API_KEY",
    "GRADIUM_ACCESS_TOKEN",
    "GRADIUM_PROVIDER_UID",
    "GRADIUM_IDENTITY_TOKEN_FILE",
    "ACTIONS_ID_TOKEN_REQUEST_URL",
    "ACTIONS_ID_TOKEN_REQUEST_TOKEN",
)


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """No credentials in the environment, whatever the machine running the
    tests has."""
    for name in CREDENTIAL_ENV:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.fixture
async def client(api: FakeApi) -> AsyncIterator[GradiumClient]:
    async with GradiumClient(
        auth=ApiKeyAuth(ApiKey("gd_test_key")), base_url=BaseUrl(api.base_url)
    ) as gradium_client:
        yield gradium_client
