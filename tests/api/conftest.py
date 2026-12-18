from collections.abc import AsyncIterator

import pytest

from gradium_api import GradiumApiClient
from gradium_api.types import ApiKey, BaseUrl
from gradium_testing.fake_api import FakeApi

API_KEY = ApiKey("gd_test_key")


@pytest.fixture
async def client(api: FakeApi) -> AsyncIterator[GradiumApiClient]:
    async with GradiumApiClient(
        api_key=API_KEY, base_url=BaseUrl(api.base_url)
    ) as api_client:
        yield api_client
