"""Fixtures shared by the unit tests."""

from collections.abc import AsyncIterator

import pytest

from gradium_testing import fake_api


@pytest.fixture
async def api() -> AsyncIterator[fake_api.FakeApi]:
    """A scripted stand-in for the Gradium API, on a local port."""
    async with fake_api.running() as server:
        yield server
