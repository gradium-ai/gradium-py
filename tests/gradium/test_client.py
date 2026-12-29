"""Construction of the high level client and its HTTP helpers."""

import asyncio
import pathlib

import pytest

from gradium import ApiError, GradiumClient
from gradium.client import normalize_base_url
from gradium.schemas import GeneratedEmbedding
from gradium.types import (
    ApiKey,
    AudioFormat,
    BaseUrl,
    Count,
    EmbeddingId,
    HeaderName,
    HeaderValue,
    LanguageCode,
    Seconds,
    UrlPath,
    VoiceId,
)
from gradium_testing.fake_api import FakeApi, Upload, speech_script
from gradium_testing.messages import TTS_READY

VOICE = {
    "uid": "v1",
    "name": "Emma",
    "is_catalog": False,
    "is_pro_clone": False,
}


def _candidate(ready: bool) -> dict:
    return {"embeddings": [{"embedding_id": "vox_emb_1", "ready": ready}]}


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("https://api.gradium.ai/api", "https://api.gradium.ai/api/"),
        ("https://api.gradium.ai/api/", "https://api.gradium.ai/api/"),
        ("eu.api.gradium.ai/api", "https://eu.api.gradium.ai/api/"),
        ("localhost:8000/api", "http://localhost:8000/api/"),
        ("127.0.0.1:8000/api", "http://127.0.0.1:8000/api/"),
        ("[::1]:8000/api", "http://[::1]:8000/api/"),
        # Only this machine is spoken to in clear, not a host that merely
        # starts like its name.
        ("localize.example.com/api", "https://localize.example.com/api/"),
        ("ws://host/websocket", "ws://host/websocket/"),
    ],
)
def test_base_url_is_completed(given: str, expected: str):
    # People paste a host from the docs or a local address: the client
    # completes it rather than failing on a missing scheme, and never
    # downgrades a remote host to plain HTTP.
    assert normalize_base_url(BaseUrl(given)) == expected


def test_api_key_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch):
    # The documented way to configure the key, shared with the CLI.
    monkeypatch.setenv("GRADIUM_API_KEY", "gd_from_env")

    client = GradiumClient()

    assert client.api._headers["x-api-key"] == "gd_from_env"


def test_access_token_comes_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
):
    # A workload that holds no key, such as a CI job, gets a short-lived
    # access token and leaves it where the client and the CLI find it.
    monkeypatch.delenv("GRADIUM_API_KEY", raising=False)
    monkeypatch.setenv("GRADIUM_ACCESS_TOKEN", "token_from_env")

    client = GradiumClient()

    assert client.api._headers["authorization"] == "Bearer token_from_env"
    assert "x-api-key" not in client.api._headers


@pytest.mark.parametrize("given", [None, ApiKey("gd_given")])
def test_api_key_wins_over_the_access_token(
    monkeypatch: pytest.MonkeyPatch, given: ApiKey | None
):
    # One credential is sent, never two: the server would pick the key too.
    monkeypatch.setenv("GRADIUM_API_KEY", "gd_from_env")
    monkeypatch.setenv("GRADIUM_ACCESS_TOKEN", "token_from_env")

    client = GradiumClient(api_key=given)

    assert client.api._headers["x-api-key"] == (given or "gd_from_env")
    assert "authorization" not in client.api._headers


def test_missing_api_key_is_reported_at_construction(
    monkeypatch: pytest.MonkeyPatch,
):
    # Without a key every request would fail with a 401: the mistake is
    # named where it is made.
    monkeypatch.delenv("GRADIUM_API_KEY", raising=False)
    monkeypatch.delenv("GRADIUM_ACCESS_TOKEN", raising=False)

    with pytest.raises(ValueError, match="GRADIUM_API_KEY"):
        GradiumClient()


async def test_self_hosted_deployment(
    api: FakeApi, monkeypatch: pytest.MonkeyPatch
):
    # A self-hosted model serves the socket at its own path and
    # authenticates with its own header. The Gradium credentials that sit in
    # the environment must not be sent to it: it is another party's server.
    monkeypatch.setenv("GRADIUM_API_KEY", "gd_from_env")
    monkeypatch.setenv("GRADIUM_ACCESS_TOKEN", "token_from_env")
    api.websocket("model", speech_script(ready=TTS_READY))
    client = GradiumClient(
        base_url=BaseUrl(api.base_url),
        headers={HeaderName("Authorization"): HeaderValue("Api-Key secret")},
        tts_route=UrlPath("model"),
    )

    from gradium import TTSSetup

    await client.tts(TTSSetup(), "Hello")

    (handshake,) = api.handshakes
    assert handshake.headers["authorization"] == "Api-Key secret"
    assert "x-api-key" not in handshake.headers
    assert handshake.headers["x-api-source"].startswith("python-client/")


async def test_voice_create_uploads_the_file(
    api: FakeApi, client: GradiumClient, tmp_path: pathlib.Path
):
    # Cloning a voice starts from a file on disk: its bytes, its name and
    # its type are what the server needs, and the voice is named after the
    # file unless the caller says otherwise.
    sample = tmp_path / "speaker.mp3"
    sample.write_bytes(b"ID3audio")
    api.reply("POST", "voices/", status=201, json={"uid": "v1"})

    created = await client.voice_create(
        sample, language=LanguageCode("fr"), start_s=Seconds(1.5)
    )

    assert created.uid == VoiceId("v1")
    assert api.requests[0].form == {
        "audio_file": Upload(
            filename="speaker.mp3",
            content_type="audio/mp3",
            content=b"ID3audio",
        ),
        "name": "speaker.mp3",
        "language": "fr",
        "start_s": "1.5",
    }


async def test_voice_list_asks_for_every_voice(
    api: FakeApi, client: GradiumClient
):
    # The server pages its listing by default. Listing voices means all of
    # them unless the caller asks for a page.
    api.reply("GET", "voices/", json=[VOICE])

    voices = await client.voice_list(include_catalog=True)

    assert [voice.uid for voice in voices] == ["v1"]
    assert api.requests[0].query == {"limit": "0", "include_catalog": "true"}


async def test_voice_update_sends_only_what_changes(
    api: FakeApi, client: GradiumClient
):
    # Renaming a voice must not touch its other properties, and clearing a
    # description must be possible.
    api.reply("PUT", "voices/v1", json=VOICE)

    await client.voice_update(VoiceId("v1"), name="New name", description=None)

    assert api.requests[0].json == {"name": "New name", "description": None}


async def test_waiting_for_voice_candidates(
    api: FakeApi, client: GradiumClient
):
    # Candidates are generated in the background. Waiting polls each one
    # until the server reports it ready, and returns its final state.
    api.reply("GET", "voice-generator/embeddings", json=_candidate(False))
    api.reply("GET", "voice-generator/embeddings", json=_candidate(False))
    api.reply("GET", "voice-generator/embeddings", json=_candidate(True))

    (candidate,) = await client.voice_embedding_wait(
        [EmbeddingId("vox_emb_1")], poll_interval=Seconds(0.001)
    )

    assert candidate.ready
    assert len(api.requests) == 3
    assert api.requests[0].query == {"embedding_id": "vox_emb_1"}


async def test_waiting_for_voice_candidates_times_out(
    api: FakeApi, client: GradiumClient
):
    # A candidate that never becomes ready must not hold the caller longer
    # than the time it allowed.
    api.reply("GET", "voice-generator/embeddings", json=_candidate(False))

    with pytest.raises(TimeoutError, match="vox_emb_1"):
        await asyncio.wait_for(
            client.voice_embedding_wait(
                [EmbeddingId("vox_emb_1")],
                timeout=Seconds(0.05),
                poll_interval=Seconds(0.01),
            ),
            timeout=5,
        )


async def test_unknown_voice_candidate_is_a_lookup_error(
    api: FakeApi, client: GradiumClient
):
    # The server answers an unknown or expired candidate with an empty
    # list, not with a 404: the caller still has to be told it is gone.
    api.reply("GET", "voice-generator/embeddings", json={"embeddings": []})

    with pytest.raises(LookupError, match="vox_emb_gone"):
        await client.voice_embedding_get(EmbeddingId("vox_emb_gone"))


async def test_voice_designer_flow(api: FakeApi, client: GradiumClient):
    # The three steps of the voice designer: generate candidates, listen to
    # one, keep it as a voice.
    api.reply(
        "POST",
        "voice-generator/generate",
        status=201,
        json={
            "embeddings": [
                {
                    "embedding_id": "vox_emb_1",
                    "ready": False,
                    "expires_at": "2026-02-01T00:00:00Z",
                }
            ]
        },
    )
    api.reply(
        "POST", "speech/tts", body=b"RIFFpreview", content_type="audio/wav"
    )
    api.reply(
        "POST",
        "voices/from-embedding",
        status=201,
        json={"uid": "v9", "name": "Storyteller"},
    )

    (draft,) = await client.voice_generate(
        "A deep, warm voice", language=LanguageCode("en"), n_samples=Count(1)
    )
    preview = await client.voice_tts(
        draft.embedding_id, "Hello!", json_config={"temp": 0.3}
    )
    voice = await client.voice_from_embedding(
        draft.embedding_id, name="Storyteller"
    )

    assert isinstance(draft, GeneratedEmbedding)
    generate, tts_request, keep = api.requests
    assert generate.json == {
        "prompt": "A deep, warm voice",
        "language": "en",
        "n_samples": 1,
    }
    assert tts_request.json == {
        "text": "Hello!",
        "voice_id": "vox_emb_1",
        "output_format": "wav",
        "json_config": '{"temp": 0.3}',
        "only_audio": True,
    }
    assert (preview.raw_data, preview.output_format) == (
        b"RIFFpreview",
        AudioFormat("wav"),
    )
    assert keep.json == {
        "voxium_embedding_id": "vox_emb_1",
        "name": "Storyteller",
    }
    assert voice.uid == VoiceId("v9")


async def test_refused_request_raises_the_api_error(
    api: FakeApi, client: GradiumClient
):
    # The high level client lets the server's refusal through unchanged,
    # with its status and its reason.
    api.reply(
        "POST",
        "voice-generator/generate",
        status=402,
        json={"detail": "Not enough credits"},
    )

    with pytest.raises(ApiError, match="Not enough credits") as error:
        await client.voice_generate("A voice", language=LanguageCode("en"))

    assert error.value.status == 402


async def test_client_without_a_context_manager_leaves_nothing_open(
    api: FakeApi,
):
    # `client = GradiumClient(); await client.tts(...)` is how scripts and
    # notebooks use the client. It must work without leaking a connection:
    # the test suite fails on the warning of an unclosed session.
    api.websocket("speech/tts", speech_script(ready=TTS_READY))
    api.reply("GET", "voices/", json=[VOICE])
    client = GradiumClient(
        api_key=ApiKey("gd_test_key"), base_url=BaseUrl(api.base_url)
    )

    from gradium import TTSSetup

    await client.tts(TTSSetup(), "Hello")
    await client.voice_list()

    assert len(api.handshakes) == 1 and len(api.requests) == 1
