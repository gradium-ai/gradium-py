"""Workload identity federation: access tokens got and renewed for the
caller."""

import asyncio
import logging
import pathlib

import pytest

from gradium import (
    ApiError,
    CredentialsError,
    GitHubActionsIdentityToken,
    GradiumClient,
    TTSSetup,
    WorkloadIdentity,
    auth,
)
from gradium.types import BaseUrl, IdentityToken, ProviderId
from gradium_testing.fake_api import FakeApi, Recorded, speech_script
from gradium_testing.messages import TTS_READY

PROVIDER = ProviderId("6f1c2a52-0d2e-4c8e-9a43-3b0d1f6b7e21")
VOICE = {
    "uid": "v1",
    "name": "Emma",
    "is_catalog": False,
    "is_pro_clone": False,
}


class Clock:
    """The clock access token lifetimes are counted on, moved by hand."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class IdentityTokens:
    """A platform that issues a new identity token at every call."""

    def __init__(self) -> None:
        self.issued = 0

    async def __call__(self) -> IdentityToken:
        self.issued += 1
        return IdentityToken(f"identity-{self.issued}")


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(auth, "_now", clock)
    return clock


def access_token(token: str, expires_in: int = 3600) -> dict:
    """The answer of `POST /oauth/token`."""
    return {
        "access_token": token,
        "issued_token_type": "urn:ietf:params:oauth:token-type:access_token",
        "token_type": "Bearer",
        "expires_in": expires_in,
    }


def refusal(status: int, error: str) -> dict:
    return {"status": status, "json": {"error": error}}


def exchanges(api: FakeApi) -> list[Recorded]:
    return [r for r in api.requests if r.path == "oauth/token"]


def bearers(api: FakeApi) -> list[str | None]:
    """The `Authorization` header of every request but the exchanges."""
    return [
        r.headers.get("authorization")
        for r in api.requests
        if r.path != "oauth/token"
    ]


def workload_client(api: FakeApi, identity: WorkloadIdentity) -> GradiumClient:
    api.reply("GET", "voices/", json=[VOICE])
    return GradiumClient(base_url=BaseUrl(api.base_url), auth=identity)


async def test_requests_carry_the_exchanged_access_token(
    api: FakeApi, clock: Clock
):
    # The whole point: a workload with no API key exchanges its platform's
    # identity token, then authenticates as the service account.
    api.reply("POST", "oauth/token", json=access_token("access-1"))
    async with workload_client(
        api, WorkloadIdentity(PROVIDER, IdentityTokens())
    ) as client:
        await client.voice_list()

    (exchange,) = exchanges(api)
    assert exchange.form["provider_uid"] == PROVIDER
    assert exchange.form["subject_token"] == "identity-1"
    assert bearers(api) == ["Bearer access-1"]


@pytest.mark.parametrize(
    ("expires_in", "renewed_after"),
    [
        # Five minutes ahead, room for a slow exchange.
        (3600, 3300),
        # Halfway through a token too short for that margin.
        (60, 30),
    ],
)
async def test_access_token_is_reused_until_it_nears_its_expiry(
    api: FakeApi, clock: Clock, expires_in: int, renewed_after: int
):
    # An exchange per request would double the latency and hit the
    # exchange's rate limit; a token kept to its last second would be
    # refused on arrival.
    api.reply("POST", "oauth/token", json=access_token("access-1", expires_in))
    api.reply("POST", "oauth/token", json=access_token("access-2", expires_in))
    identity_tokens = IdentityTokens()
    client = workload_client(api, WorkloadIdentity(PROVIDER, identity_tokens))

    await client.voice_list()
    clock.advance(renewed_after - 1)
    await client.voice_list()
    clock.advance(2)
    await client.voice_list()

    assert bearers(api) == [
        "Bearer access-1",
        "Bearer access-1",
        "Bearer access-2",
    ]
    # Platforms rotate their tokens: each exchange asks for a fresh one.
    assert identity_tokens.issued == 2


async def test_concurrent_requests_share_one_exchange(
    api: FakeApi, clock: Clock
):
    # A service that starts with a burst of requests must not send a burst
    # of exchanges.
    api.reply("POST", "oauth/token", json=access_token("access-1"))
    async with workload_client(
        api, WorkloadIdentity(PROVIDER, IdentityTokens())
    ) as client:
        await asyncio.gather(*(client.voice_list() for _ in range(5)))

    assert len(exchanges(api)) == 1
    assert bearers(api) == ["Bearer access-1"] * 5


async def test_failed_renewal_keeps_the_token_until_it_expires(
    api: FakeApi, clock: Clock, caplog: pytest.LogCaptureFixture
):
    # Renewal starts early so that a hiccup of the exchange or of the
    # platform does not fail requests that a valid token can still serve.
    # Only once the token has expired does the failure reach the caller.
    api.reply("POST", "oauth/token", json=access_token("access-1"))
    api.reply("POST", "oauth/token", **refusal(503, "temporarily_unavailable"))
    client = workload_client(api, WorkloadIdentity(PROVIDER, IdentityTokens()))
    await client.voice_list()

    clock.advance(3301)
    with caplog.at_level(logging.WARNING, logger="gradium"):
        await client.voice_list()
    assert "Renewing the access token failed" in caplog.text
    # Not retried on every request in the meantime.
    await client.voice_list()
    assert len(exchanges(api)) == 2

    clock.advance(300)
    with pytest.raises(ApiError) as error:
        await client.voice_list()

    assert error.value.status == 503
    assert len(exchanges(api)) == 3
    assert bearers(api) == ["Bearer access-1"] * 3


async def test_failed_renewal_raises_if_token_expires_during_exchange(
    api: FakeApi, clock: Clock
):
    # If the cached token expires while a slow renewal is in flight and fails,
    # the expired token must not be returned.
    api.reply("POST", "oauth/token", json=access_token("access-1", 60))
    calls = 0

    async def slow_then_failing_source() -> IdentityToken:
        nonlocal calls
        calls += 1
        if calls == 1:
            return IdentityToken("identity-1")
        clock.advance(40)
        raise CredentialsError("timed out")

    client = workload_client(
        api, WorkloadIdentity(PROVIDER, slow_then_failing_source)
    )
    await client.voice_list()

    # 30s left: renewal starts, takes 40s, and fails after expiry.
    clock.advance(30)
    with pytest.raises(CredentialsError, match="timed out"):
        await client.voice_list()

    assert bearers(api) == ["Bearer access-1"]


async def test_refused_identity_token_raises_the_api_error(
    api: FakeApi, clock: Clock
):
    # A workload that no rule lets in learns it from the server's refusal,
    # and the identity token does not end up in the error, which is logged.
    api.reply("POST", "oauth/token", **refusal(400, "invalid_grant"))
    client = workload_client(api, WorkloadIdentity(PROVIDER, IdentityTokens()))

    with pytest.raises(ApiError, match="invalid_grant") as error:
        await client.voice_list()

    assert error.value.status == 400
    assert "identity-1" not in f"{error.value!r} {error.value.request_info}"
    assert bearers(api) == []


async def test_websocket_handshake_carries_the_access_token(
    api: FakeApi, clock: Clock
):
    # Speech goes over WebSockets, which authenticate at the handshake.
    api.reply("POST", "oauth/token", json=access_token("access-1"))
    api.websocket("speech/tts", speech_script(ready=TTS_READY))
    client = workload_client(api, WorkloadIdentity(PROVIDER, IdentityTokens()))

    await client.tts(TTSSetup(), "Hello")

    (handshake,) = api.handshakes
    assert handshake.headers["authorization"] == "Bearer access-1"


async def test_workload_identity_from_the_environment(
    api: FakeApi,
    clock: Clock,
    clean_env: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
):
    # A Kubernetes pod is configured without code: the provider in one
    # variable, the projected token in a file the kubelet keeps rotating.
    token_file = tmp_path / "token"
    token_file.write_text("identity-1\n")
    clean_env.setenv("GRADIUM_PROVIDER_UID", PROVIDER)
    clean_env.setenv("GRADIUM_IDENTITY_TOKEN_FILE", str(token_file))
    api.reply("POST", "oauth/token", json=access_token("access-1"))
    api.reply("GET", "voices/", json=[VOICE])
    client = GradiumClient(base_url=BaseUrl(api.base_url))

    await client.voice_list()
    token_file.write_text("identity-2\n")
    clock.advance(3600)
    await client.voice_list()

    assert [e.form["subject_token"] for e in exchanges(api)] == [
        "identity-1",
        "identity-2",
    ]


def test_provider_without_identity_token_is_reported_at_construction(
    clean_env: pytest.MonkeyPatch,
):
    # Without a token every request would fail: the missing half of the
    # configuration is named where it is made.
    clean_env.setenv("GRADIUM_PROVIDER_UID", PROVIDER)

    with pytest.raises(ValueError, match="GRADIUM_IDENTITY_TOKEN_FILE"):
        GradiumClient()

    # Having only the GitHub request URL without its token is also incomplete.
    clean_env.setenv("ACTIONS_ID_TOKEN_REQUEST_URL", "https://example.invalid")
    with pytest.raises(ValueError, match="id-token: write"):
        GradiumClient()


async def test_github_actions_identity_token(
    api: FakeApi, clean_env: pytest.MonkeyPatch
):
    # A GitHub job asks GitHub for a token meant for Gradium: the audience
    # goes along with the query GitHub put in the URL, not instead of it.
    api.reply("GET", "github/token", json={"value": "github.jwt"})
    clean_env.setenv(
        "ACTIONS_ID_TOKEN_REQUEST_URL", f"{api.base_url}github/token?v=2.0"
    )
    clean_env.setenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "request-token")

    token = await GitHubActionsIdentityToken()()

    assert token == "github.jwt"
    (request,) = api.requests
    assert request.query == {"v": "2.0", "audience": "https://api.gradium.ai"}
    assert request.headers["authorization"] == "Bearer request-token"


async def test_github_refusal_does_not_print_the_request_token(
    api: FakeApi, clean_env: pytest.MonkeyPatch
):
    # The request token lets anyone get identity tokens for the job while it
    # runs, and errors end up in the job's public log.
    api.reply("GET", "github/token", status=403, json={"message": "no"})
    clean_env.setenv(
        "ACTIONS_ID_TOKEN_REQUEST_URL", f"{api.base_url}github/token"
    )
    clean_env.setenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "request-token")

    with pytest.raises(CredentialsError, match="HTTP 403") as error:
        await GitHubActionsIdentityToken()()

    assert "request-token" not in repr(error.value)


async def test_github_non_json_error_reports_the_http_status(
    api: FakeApi, clean_env: pytest.MonkeyPatch
):
    api.reply(
        "GET",
        "github/token",
        status=502,
        body=b"<html>Bad Gateway</html>",
        content_type="text/html",
    )
    clean_env.setenv(
        "ACTIONS_ID_TOKEN_REQUEST_URL", f"{api.base_url}github/token"
    )
    clean_env.setenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "request-token")

    with pytest.raises(CredentialsError, match="HTTP 502"):
        await GitHubActionsIdentityToken()()


async def test_github_actions_identity_token_outside_of_a_job(
    clean_env: pytest.MonkeyPatch,
):
    # The usual mistake, a job without `id-token: write`, is named.
    with pytest.raises(CredentialsError, match="id-token: write"):
        await GitHubActionsIdentityToken()()
