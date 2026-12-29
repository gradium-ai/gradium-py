"""Credentials: how a client authenticates its requests.

A client takes its credentials as one `Auth`, asked for headers before every
HTTP request and WebSocket handshake. The static ones are here;
`gradium.WorkloadIdentity` renews short-lived tokens, and any object with the
same `headers` method can stand for another scheme.
"""

from collections.abc import Mapping
from typing import TYPE_CHECKING, Protocol

from .types import AccessToken, ApiKey, HeaderName, HeaderValue

if TYPE_CHECKING:
    from .client import GradiumApiClient

__all__ = [
    "CREDENTIAL_HEADERS",
    "AccessTokenAuth",
    "ApiKeyAuth",
    "Auth",
    "HeaderAuth",
]

CREDENTIAL_HEADERS = frozenset({"authorization", "x-api-key"})
"""Headers that authenticate a request, in lower case: only an `Auth` sets
them."""


class Auth(Protocol):
    """The credentials of a client."""

    async def headers(
        self, client: "GradiumApiClient"
    ) -> Mapping[HeaderName, HeaderValue]:
        """The headers that authenticate the next request of `client`.

        Called before every HTTP request and WebSocket handshake but the
        token exchange, which `client` sends without credentials: it may be
        used here to get them.
        """
        ...


class ApiKeyAuth:
    """An API key, sent in the `x-api-key` header."""

    def __init__(self, key: ApiKey) -> None:
        self._headers = {HeaderName("x-api-key"): HeaderValue(key)}

    def __repr__(self) -> str:
        return "ApiKeyAuth(<redacted>)"

    async def headers(
        self, client: "GradiumApiClient"
    ) -> Mapping[HeaderName, HeaderValue]:
        return self._headers


class AccessTokenAuth:
    """An access token, sent as `Authorization: Bearer`.

    It is not renewed: once it expires, requests are refused. A workload
    that gets its tokens by workload identity federation uses
    `gradium.WorkloadIdentity` instead, which renews them.
    """

    def __init__(self, token: AccessToken) -> None:
        self._headers = {
            HeaderName("Authorization"): HeaderValue(f"Bearer {token}")
        }

    def __repr__(self) -> str:
        return "AccessTokenAuth(<redacted>)"

    async def headers(
        self, client: "GradiumApiClient"
    ) -> Mapping[HeaderName, HeaderValue]:
        return self._headers


class HeaderAuth:
    """Headers of your choosing, e.g. the `Authorization` scheme of a
    self-hosted deployment."""

    def __init__(self, headers: Mapping[HeaderName, HeaderValue]) -> None:
        self._headers = dict(headers)

    def __repr__(self) -> str:
        return f"HeaderAuth({sorted(self._headers)!r})"

    async def headers(
        self, client: "GradiumApiClient"
    ) -> Mapping[HeaderName, HeaderValue]:
        return self._headers
