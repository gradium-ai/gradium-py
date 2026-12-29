"""Credentials: what `GradiumClient(auth=...)` takes.

- `ApiKeyAuth`: an API key.
- `AccessTokenAuth`: a short-lived access token got by other means.
- `HeaderAuth`: headers of your choosing, for a self-hosted deployment.
- `WorkloadIdentity`: access tokens got and renewed by workload identity
  federation.

Without `auth`, the client finds its credentials in the environment: see
`auth_from_env`.

Workload identity federation authenticates without an API key. A workload
that runs on a platform able to vouch for it (GitHub Actions,
Kubernetes, a cloud provider) gets an identity token from that platform and
exchanges it for a short-lived Gradium access token. The organization decides
which workloads get in, and as which service account, with the providers and
rules it sets up in the Gradium console. No secret is stored with the
workload.

    >>> identity = WorkloadIdentity(
    ...     ProviderId("2b7c..."),
    ...     IdentityTokenFile("/var/run/secrets/tokens/gradium"),
    ... )
    >>> client = GradiumClient(auth=identity)

`GradiumClient` sets this up by itself from the environment when
`GRADIUM_PROVIDER_UID` is set: see `workload_identity_from_env`.
"""

import asyncio
import inspect
import logging
import os
import pathlib
import time
from collections.abc import Awaitable, Callable, Mapping

import aiohttp

from .api import GradiumApiClient, schemas
from .api.auth import AccessTokenAuth, ApiKeyAuth, Auth, HeaderAuth
from .api.types import (
    AccessToken,
    ApiKey,
    HeaderName,
    HeaderValue,
    IdentityToken,
    ProviderId,
)
from .errors import CredentialsError

__all__ = [
    "DEFAULT_AUDIENCE",
    "AccessTokenAuth",
    "ApiKeyAuth",
    "Auth",
    "GitHubActionsIdentityToken",
    "HeaderAuth",
    "IdentityTokenFile",
    "IdentityTokenSource",
    "WorkloadIdentity",
    "auth_from_env",
    "workload_identity_from_env",
]

logger = logging.getLogger("gradium")

API_KEY_ENV = "GRADIUM_API_KEY"
ACCESS_TOKEN_ENV = "GRADIUM_ACCESS_TOKEN"
PROVIDER_UID_ENV = "GRADIUM_PROVIDER_UID"
IDENTITY_TOKEN_FILE_ENV = "GRADIUM_IDENTITY_TOKEN_FILE"

DEFAULT_AUDIENCE = "https://api.gradium.ai"
"""The `aud` claim a provider expects unless it was set up with another."""

IdentityTokenSource = Callable[[], Awaitable[IdentityToken] | IdentityToken]
"""Gets a fresh identity token from the platform, each time it is called."""

_REFRESH_MARGIN_S = 300.0
"""How long before its expiry an access token is renewed, at most. A token
renewed this early survives a slow exchange and a skewed clock."""

_now = time.monotonic
"""The clock token lifetimes are counted on. A clock of its own, so that
tests can move it without moving the event loop's."""

_RETRY_DELAY_S = 30.0
"""How long to keep using a token after a failed renewal before trying again,
at most."""


class WorkloadIdentity:
    """Credentials of a workload, as access tokens renewed before they
    expire.

    The first request exchanges an identity token for an access token, and
    the requests after it reuse that one until it nears its expiry.
    Concurrent requests wait for a single exchange. If a renewal fails while
    the current token is still valid, the token is kept and the renewal tried
    again a little later; once it has expired, the failure is raised.

    One instance can be shared by several clients, of the same deployment.
    """

    def __init__(
        self, provider_uid: ProviderId, identity_token: IdentityTokenSource
    ) -> None:
        """
        Args:
            provider_uid: The provider set up for the platform the workload
                runs on.
            identity_token: Gets an identity token from that platform, e.g.
                `IdentityTokenFile` or `GitHubActionsIdentityToken`. Called
                for every exchange: platforms rotate their tokens.
        """
        self.provider_uid = provider_uid
        self._identity_token = identity_token
        self._lock = asyncio.Lock()
        self._token: AccessToken | None = None
        self._refresh_at = 0.0
        self._expires_at = 0.0

    def __repr__(self) -> str:
        return (
            f"WorkloadIdentity({self.provider_uid!r}, {self._identity_token!r})"
        )

    async def headers(
        self, client: GradiumApiClient
    ) -> Mapping[HeaderName, HeaderValue]:
        token = await self.access_token(client)
        return {HeaderName("Authorization"): HeaderValue(f"Bearer {token}")}

    async def access_token(self, client: GradiumApiClient) -> AccessToken:
        """A valid access token, exchanged through `client` if needed.

        Raises:
            ApiError: If the server refuses the identity token.
            CredentialsError: If the platform gives no identity token.
            aiohttp.ClientError: If the exchange cannot be sent.
        """
        if self._token is not None and _now() < self._refresh_at:
            return self._token
        async with self._lock:
            # Another request may have renewed it while this one waited.
            now = _now()
            if self._token is not None and now < self._refresh_at:
                return self._token
            try:
                return await self._exchange(client)
            except Exception as error:
                now = _now()
                remaining = self._expires_at - now
                if self._token is None or remaining <= 0:
                    raise
                self._refresh_at = now + min(_RETRY_DELAY_S, remaining / 2)
                logger.warning(
                    "Renewing the access token failed, the current one is "
                    "valid for %.0f s more: %r",
                    remaining,
                    error,
                )
                return self._token

    async def _exchange(self, client: GradiumApiClient) -> AccessToken:
        identity_token = self._identity_token()
        if inspect.isawaitable(identity_token):
            identity_token = await identity_token
        # Counted from before the request: the token may be older than the
        # answer says by the time it arrives.
        started = _now()
        answer = await client.exchange_token(
            schemas.TokenExchangeBody(
                provider_uid=self.provider_uid, subject_token=identity_token
            )
        )
        lifetime = float(answer.expires_in)
        self._token = answer.access_token
        self._expires_at = started + lifetime
        self._refresh_at = self._expires_at - min(
            _REFRESH_MARGIN_S, lifetime / 2
        )
        return answer.access_token


class IdentityTokenFile:
    """An identity token the platform writes to a file and keeps fresh, such
    as a Kubernetes projected service account token.

    The file is read again for every exchange.
    """

    def __init__(self, path: "str | os.PathLike[str]") -> None:
        self.path = pathlib.Path(path)

    def __repr__(self) -> str:
        return f"IdentityTokenFile({str(self.path)!r})"

    async def __call__(self) -> IdentityToken:
        """
        Raises:
            CredentialsError: If the file cannot be read or is empty.
        """
        try:
            text = await asyncio.to_thread(self.path.read_text, "ascii")
        except (OSError, UnicodeDecodeError) as error:
            raise CredentialsError(
                f"cannot read the identity token in {self.path}: {error}"
            ) from error
        token = text.strip()
        if not token:
            raise CredentialsError(
                f"the identity token file {self.path} is empty"
            )
        return IdentityToken(token)


class GitHubActionsIdentityToken:
    """The identity token of a GitHub Actions job.

    The job needs the `id-token: write` permission, which makes GitHub set
    `ACTIONS_ID_TOKEN_REQUEST_URL` and `ACTIONS_ID_TOKEN_REQUEST_TOKEN`.
    """

    _TIMEOUT = aiohttp.ClientTimeout(total=30)

    def __init__(self, audience: str = DEFAULT_AUDIENCE) -> None:
        """
        Args:
            audience: The `aud` claim to ask for: the audience of the
                provider.
        """
        self.audience = audience

    def __repr__(self) -> str:
        return f"GitHubActionsIdentityToken({self.audience!r})"

    async def __call__(self) -> IdentityToken:
        """
        Raises:
            CredentialsError: Outside of a job with `id-token: write`, or if
                GitHub gives no token.
        """
        url = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL")
        request_token = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
        if not url or not request_token:
            raise CredentialsError(
                "no GitHub Actions identity token: the job needs the "
                "`id-token: write` permission"
            )
        # The errors of aiohttp would carry the request, and its token.
        try:
            async with (
                aiohttp.ClientSession(timeout=self._TIMEOUT) as session,
                session.get(
                    url,
                    params={"audience": self.audience},
                    headers={"Authorization": f"Bearer {request_token}"},
                ) as response,
            ):
                status = response.status
                payload = (
                    await response.json(content_type=None)
                    if status == 200
                    else None
                )
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
            raise CredentialsError(
                "cannot get the GitHub Actions identity token: "
                f"{type(error).__name__}"
            ) from None
        value = payload.get("value") if isinstance(payload, dict) else None
        if status != 200 or not isinstance(value, str) or not value:
            raise CredentialsError(
                f"GitHub gave no identity token (HTTP {status})"
            )
        return IdentityToken(value)


def workload_identity_from_env() -> WorkloadIdentity | None:
    """The workload identity the environment describes, if any.

    `GRADIUM_PROVIDER_UID` names the provider. The identity token is read
    from the file `GRADIUM_IDENTITY_TOKEN_FILE` names, or, without one, asked
    of GitHub when running in a GitHub Actions job that may get one.

    Returns:
        None if `GRADIUM_PROVIDER_UID` is not set.

    Raises:
        ValueError: If it is set but there is no identity token to use.
    """
    provider_uid = os.environ.get(PROVIDER_UID_ENV)
    if not provider_uid:
        return None
    source: IdentityTokenSource
    if token_file := os.environ.get(IDENTITY_TOKEN_FILE_ENV):
        source = IdentityTokenFile(token_file)
    elif os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL") and os.environ.get(
        "ACTIONS_ID_TOKEN_REQUEST_TOKEN"
    ):
        source = GitHubActionsIdentityToken()
    else:
        raise ValueError(
            f"{PROVIDER_UID_ENV} is set but there is no identity token: set "
            f"{IDENTITY_TOKEN_FILE_ENV}, or give a GitHub Actions job the "
            "`id-token: write` permission"
        )
    return WorkloadIdentity(ProviderId(provider_uid), source)


def auth_from_env() -> Auth:
    """The credentials the environment holds, the first found of:

    1. an API key in `GRADIUM_API_KEY`;
    2. an access token in `GRADIUM_ACCESS_TOKEN`, read once: it is not
       renewed;
    3. a workload identity, when `GRADIUM_PROVIDER_UID` is set (see
       `workload_identity_from_env`).

    Raises:
        ValueError: If there are none, or the workload identity has no
            identity token.
    """
    if api_key := os.environ.get(API_KEY_ENV):
        return ApiKeyAuth(ApiKey(api_key))
    if access_token := os.environ.get(ACCESS_TOKEN_ENV):
        return AccessTokenAuth(AccessToken(access_token))
    if (identity := workload_identity_from_env()) is not None:
        return identity
    raise ValueError(
        f"no credentials: pass `auth`, or set {API_KEY_ENV} (or "
        f"{ACCESS_TOKEN_ENV}, or {PROVIDER_UID_ENV} for a workload identity)"
    )
