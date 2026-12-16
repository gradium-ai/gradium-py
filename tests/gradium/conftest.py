from collections.abc import AsyncIterator

import pytest

from gradium import GradiumClient
from gradium.types import ApiKey, BaseUrl
from gradium_testing.fake_api import FakeApi


@pytest.fixture
async def client(api: FakeApi) -> AsyncIterator[GradiumClient]:
    async with GradiumClient(
        api_key=ApiKey("gd_test_key"), base_url=BaseUrl(api.base_url)
    ) as gradium_client:
        yield gradium_client
