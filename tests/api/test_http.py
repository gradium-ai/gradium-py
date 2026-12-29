"""The HTTP endpoints: what goes on the wire, and what comes back."""

import dataclasses
from collections.abc import Awaitable, Callable
from typing import Any

import aiohttp
import pytest

from gradium.api import (
    AccessTokenAuth,
    ApiError,
    ApiKeyAuth,
    Auth,
    GradiumApiClient,
    HeaderAuth,
    schemas,
    stt,
    tts,
)
from gradium.api.types import (
    Accent,
    AccessToken,
    ApiKey,
    AudioFormat,
    BaseUrl,
    ContentType,
    Count,
    EmbeddingId,
    Filename,
    HeaderName,
    HeaderValue,
    IdentityToken,
    JsonEncoded,
    LanguageCode,
    Offset,
    PronunciationId,
    ProviderId,
    Seconds,
    StreamId,
    VoiceId,
)
from gradium.version import __version__
from gradium_testing.fake_api import FakeApi, Upload

VOICE = {
    "uid": "v1",
    "name": "Emma",
    "is_catalog": False,
    "is_pro_clone": False,
}
DICTIONARY = {
    "uid": "p1",
    "name": "brands",
    "language": "en",
    "org_uid": "o1",
    "created_at": "2026-01-01T00:00:00Z",
}
CANDIDATES = {
    "embeddings": [
        {
            "embedding_id": "vox_emb_1",
            "ready": False,
            "expires_at": "2026-02-01T00:00:00Z",
        }
    ]
}
EXCHANGE = schemas.TokenExchangeBody(
    provider_uid=ProviderId("6f1c2a52-0d2e-4c8e-9a43-3b0d1f6b7e21"),
    subject_token=IdentityToken("identity.jwt"),
)
EXCHANGED = {
    "access_token": "access.jwt",
    "issued_token_type": "urn:ietf:params:oauth:token-type:access_token",
    "token_type": "Bearer",
    "expires_in": 3599,
}
MATCHES = {"matches": [{"voice": VOICE, "similarity": 0.8}]}
WAV = schemas.AudioFile(
    content=b"RIFF....",
    filename=Filename("sample.wav"),
    content_type=ContentType("audio/wav"),
)
WAV_UPLOAD = Upload(
    filename="sample.wav", content_type="audio/wav", content=b"RIFF...."
)


@dataclasses.dataclass
class Endpoint:
    """One operation of the API reference, and the call that performs it."""

    call: Callable[[GradiumApiClient], Awaitable[Any]]
    method: str
    path: str
    reply: Any = None
    status: int = 200
    query: dict[str, str] = dataclasses.field(default_factory=dict)
    json: Any = None
    form: dict[str, Any] = dataclasses.field(default_factory=dict)
    returns: type | None = None


ENDPOINTS = {
    "create_voice": Endpoint(
        lambda c: c.create_voice(
            schemas.CreateVoiceBody(
                audio_file=WAV,
                name="Mine",
                language=LanguageCode("en"),
                start_s=Seconds(0.5),
                enhance=False,
            )
        ),
        "POST",
        "voices/",
        status=201,
        reply={"uid": "v1"},
        form={
            "audio_file": WAV_UPLOAD,
            "name": "Mine",
            "language": "en",
            "start_s": "0.5",
            "enhance": "false",
        },
        returns=schemas.VoiceCreateResponse,
    ),
    "get_voices": Endpoint(
        lambda c: c.get_voices(
            schemas.GetVoicesQuery(limit=Count(0), include_catalog=True)
        ),
        "GET",
        "voices/",
        reply=[VOICE],
        query={"limit": "0", "include_catalog": "true"},
        returns=list,
    ),
    "get_voice": Endpoint(
        lambda c: c.get_voice(VoiceId("v1")),
        "GET",
        "voices/v1",
        reply=VOICE,
        returns=schemas.APIVoiceResponse,
    ),
    "update_voice": Endpoint(
        lambda c: c.update_voice(
            VoiceId("v1"), schemas.VoiceUpdate(name="New", description=None)
        ),
        "PUT",
        "voices/v1",
        reply=VOICE,
        json={"name": "New", "description": None},
        returns=schemas.APIVoiceResponse,
    ),
    "delete_voice": Endpoint(
        lambda c: c.delete_voice(VoiceId("v1")),
        "DELETE",
        "voices/v1",
        status=204,
    ),
    "match_voices": Endpoint(
        lambda c: c.match_voices(
            schemas.MatchVoicesBody(
                audio_file=WAV, language=LanguageCode("fr"), top_k=Count(3)
            )
        ),
        "POST",
        "voices/match",
        reply=MATCHES,
        form={"audio_file": WAV_UPLOAD, "language": "fr", "top_k": "3"},
        returns=schemas.MatchResponse,
    ),
    "similar_voices": Endpoint(
        lambda c: c.similar_voices(
            VoiceId("v1"),
            schemas.SimilarVoicesQuery(language=LanguageCode("en")),
        ),
        "GET",
        "voices/v1/similar",
        reply=MATCHES,
        query={"language": "en"},
        returns=schemas.MatchResponse,
    ),
    "create_pronunciation_dictionary": Endpoint(
        lambda c: c.create_pronunciation_dictionary(
            schemas.PronunciationDictionaryCreate(
                name="brands", language=LanguageCode("en")
            )
        ),
        "POST",
        "pronunciations/",
        status=201,
        reply=DICTIONARY,
        json={"name": "brands", "language": "en"},
        returns=schemas.PronunciationDictionaryResponse,
    ),
    "list_pronunciation_dictionaries": Endpoint(
        lambda c: c.list_pronunciation_dictionaries(
            schemas.ListPronunciationDictionariesQuery(offset=Offset(10))
        ),
        "GET",
        "pronunciations/",
        reply={"dictionaries": [DICTIONARY], "total": 1},
        query={"offset": "10"},
        returns=schemas.PronunciationDictionaryListResponse,
    ),
    "get_pronunciation_dictionary": Endpoint(
        lambda c: c.get_pronunciation_dictionary(PronunciationId("p1")),
        "GET",
        "pronunciations/p1",
        reply=DICTIONARY,
        returns=schemas.PronunciationDictionaryResponse,
    ),
    "update_pronunciation_dictionary": Endpoint(
        lambda c: c.update_pronunciation_dictionary(
            PronunciationId("p1"),
            schemas.PronunciationDictionaryUpdate(rules=[]),
        ),
        "PUT",
        "pronunciations/p1",
        reply=DICTIONARY,
        json={"rules": []},
        returns=schemas.PronunciationDictionaryResponse,
    ),
    "delete_pronunciation_dictionary": Endpoint(
        lambda c: c.delete_pronunciation_dictionary(PronunciationId("p1")),
        "DELETE",
        "pronunciations/p1",
        status=204,
    ),
    "get_credits": Endpoint(
        lambda c: c.get_credits(),
        "GET",
        "usages/credits",
        reply={
            "remaining_credits": 1,
            "allocated_credits": 2,
            "billing_period": "monthly",
        },
        returns=schemas.CreditsSummary,
    ),
    "get_usage_summary": Endpoint(
        lambda c: c.get_usage_summary(
            schemas.GetUsageSummaryQuery(current_month=True)
        ),
        "GET",
        "usages/summary",
        reply={
            "sessions": 1,
            "egress_audio_duration": 1.5,
            "egress_text_size": 0,
            "egress_messages": 3,
            "ingress_audio_duration": 0.0,
            "ingress_text_size": 12,
            "ingress_messages": 2,
            "consumed_credits": 12,
        },
        query={"current_month": "true"},
        returns=schemas.UsageSummary,
    ),
    "generate_temp_token": Endpoint(
        lambda c: c.generate_temp_token(),
        "GET",
        "api-keys/token",
        reply={"token": "tmp", "expires_at": "2026-01-01T00:00:00Z"},
        returns=schemas.TempTokenResponse,
    ),
    "generate_voice": Endpoint(
        lambda c: c.generate_voice(
            schemas.VoiceGenerationRequest(
                prompt="A warm voice",
                language=LanguageCode("en"),
                n_samples=Count(2),
            )
        ),
        "POST",
        "voice-generator/generate",
        status=201,
        reply=CANDIDATES,
        json={"prompt": "A warm voice", "language": "en", "n_samples": 2},
        returns=schemas.VoiceGenerationResponse,
    ),
    "list_voice_embeddings": Endpoint(
        lambda c: c.list_voice_embeddings(
            schemas.ListVoiceEmbeddingsQuery(
                embedding_id=EmbeddingId("vox_emb_1")
            )
        ),
        "GET",
        "voice-generator/embeddings",
        reply={"embeddings": [{"embedding_id": "vox_emb_1", "ready": True}]},
        query={"embedding_id": "vox_emb_1"},
        returns=schemas.VoiceEmbeddingListResponse,
    ),
    "delete_voice_embedding": Endpoint(
        lambda c: c.delete_voice_embedding(EmbeddingId("vox_emb_1")),
        "DELETE",
        "voice-generator/embeddings/vox_emb_1",
        status=204,
    ),
    "create_voice_from_embedding": Endpoint(
        lambda c: c.create_voice_from_embedding(
            schemas.VoiceFromEmbeddingCreate(
                voxium_embedding_id=EmbeddingId("vox_emb_1"), name="Kept"
            )
        ),
        "POST",
        "voices/from-embedding",
        status=201,
        reply={"uid": "v2", "name": "Kept"},
        json={"voxium_embedding_id": "vox_emb_1", "name": "Kept"},
        returns=schemas.VoiceFromEmbeddingResponse,
    ),
    "enhance_voice": Endpoint(
        lambda c: c.enhance_voice(
            schemas.EnhanceRequest(src_voice=VoiceId("v1"))
        ),
        "POST",
        "voice-generator/enhance",
        status=201,
        reply=CANDIDATES,
        json={"src_voice": "v1"},
        returns=schemas.VoiceGenerationResponse,
    ),
    "list_available_accents": Endpoint(
        lambda c: c.list_available_accents(),
        "GET",
        "voice-generator/available-accents",
        reply={"languages": {"en": ["american", "british"]}},
        returns=schemas.AvailableAccentsResponse,
    ),
    "localize_voice": Endpoint(
        lambda c: c.localize_voice(
            schemas.LocalizeRequest(
                src_voice=VoiceId("v1"),
                target_language=LanguageCode("fr"),
                accent=Accent("parisian"),
            )
        ),
        "POST",
        "voice-generator/localize",
        status=201,
        reply=CANDIDATES,
        json={"src_voice": "v1", "target_language": "fr", "accent": "parisian"},
        returns=schemas.VoiceGenerationResponse,
    ),
    "verify_watermark": Endpoint(
        lambda c: c.verify_watermark(
            schemas.VerifyWatermarkBody(audio_file=WAV)
        ),
        "POST",
        "watermark",
        reply={
            "generated_by_gradium": True,
            "confidence": 0.9,
            "duration_s": 3.0,
            "segments": [{"start_s": 0.0, "end_s": 3.0}],
        },
        form={"audio_file": WAV_UPLOAD},
        returns=schemas.VerifyResponse,
    ),
    "exchange_token": Endpoint(
        lambda c: c.exchange_token(EXCHANGE),
        "POST",
        "oauth/token",
        reply=EXCHANGED,
        form={
            "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
            "subject_token_type": "urn:ietf:params:oauth:token-type:jwt",
            "provider_uid": "6f1c2a52-0d2e-4c8e-9a43-3b0d1f6b7e21",
            "subject_token": "identity.jwt",
        },
        returns=schemas.TokenExchangeResponse,
    ),
}


@pytest.mark.parametrize("name", ENDPOINTS)
async def test_endpoint_matches_the_api_reference(
    api: FakeApi, client: GradiumApiClient, name: str
):
    # The API client is a transcription of the API reference: each operation
    # must hit its documented method and path with the documented payload,
    # carry only what the caller set, and decode the documented response.
    endpoint = ENDPOINTS[name]
    api.reply(
        endpoint.method,
        endpoint.path,
        status=endpoint.status,
        json=endpoint.reply,
    )

    result = await endpoint.call(client)

    (request,) = api.requests
    assert (request.method, request.path) == (endpoint.method, endpoint.path)
    assert request.query == endpoint.query
    assert request.json == endpoint.json
    assert request.form == endpoint.form
    if endpoint.returns is None:
        assert result is None
    else:
        assert isinstance(result, endpoint.returns)


async def test_every_request_is_authenticated_and_names_its_source(
    api: FakeApi, client: GradiumApiClient
):
    # The server authenticates on `x-api-key`. `x-api-source` is how Gradium
    # tells its clients apart, and `User-Agent` names the package and its
    # version, so that traffic can be traced back to a release.
    api.reply("GET", "usages/credits", json=ENDPOINTS["get_credits"].reply)

    await client.get_credits()

    headers = api.requests[0].headers
    assert headers["x-api-key"] == "gd_test_key"
    assert headers["x-api-source"].startswith("python-api-client/")
    assert headers.getall("User-Agent") == [f"gradium-py/{__version__}"]


async def test_custom_authentication(api: FakeApi):
    # A self-hosted deployment authenticates with another header: the caller
    # must be able to send it, and to send no `x-api-key` at all.
    api.reply("GET", "usages/credits", json=ENDPOINTS["get_credits"].reply)
    client = GradiumApiClient(
        base_url=BaseUrl(api.base_url),
        auth=HeaderAuth(
            {HeaderName("Authorization"): HeaderValue("Api-Key secret")}
        ),
    )

    await client.get_credits()

    headers = api.requests[0].headers
    assert headers["authorization"] == "Api-Key secret"
    assert "x-api-key" not in headers


async def test_custom_headers_replace_the_defaults_whatever_their_case(
    api: FakeApi,
):
    # HTTP header names are case-insensitive: a caller's `user-agent`
    # replaces the client's own instead of going out next to it, where the
    # server would pick one of the two.
    api.reply("GET", "usages/credits", json=ENDPOINTS["get_credits"].reply)
    client = GradiumApiClient(
        base_url=BaseUrl(api.base_url),
        headers={HeaderName("user-agent"): HeaderValue("my-app/1.0")},
    )

    await client.get_credits()

    headers = api.requests[0].headers
    assert headers.getall("User-Agent") == ["my-app/1.0"]


@pytest.mark.parametrize("name", ["Authorization", "X-Api-Key"])
def test_credentials_are_refused_in_headers(name: str):
    # Credentials have one way in, `auth`: a key passed as a plain header
    # next to it would leave the server to pick one of two.
    with pytest.raises(ValueError, match="auth"):
        GradiumApiClient(headers={HeaderName(name): HeaderValue("secret")})


@pytest.mark.parametrize(
    "auth",
    [
        ApiKeyAuth(ApiKey("gd_secret")),
        AccessTokenAuth(AccessToken("gd_secret")),
        HeaderAuth({HeaderName("Authorization"): HeaderValue("gd_secret")}),
    ],
)
def test_credentials_stay_out_of_repr(auth: Auth):
    # A client's configuration gets logged; the secret in it must not.
    assert "gd_secret" not in repr(auth)


async def test_an_id_cannot_change_the_route(
    api: FakeApi, client: GradiumApiClient
):
    # An id comes from user data. One that holds a `/` or a `?` must still
    # address a voice, not another endpoint or a query parameter.
    api.reply("DELETE", "voices/../usages/credits?x=1", status=204)

    await client.delete_voice(VoiceId("../usages/credits?x=1"))

    assert api.requests[0].path == "voices/../usages/credits?x=1"
    assert api.requests[0].query == {}


@pytest.mark.parametrize("voice_id", ["", ".", ".."])
async def test_an_id_that_a_url_cannot_carry_is_refused(
    api: FakeApi, client: GradiumApiClient, voice_id: str
):
    # URLs give `.` and `..` a meaning, and an empty segment addresses the
    # collection: such an id would turn `delete_voice` into a request on
    # another endpoint. Nothing must be sent.
    with pytest.raises(ValueError, match="cannot be used as an id"):
        await client.delete_voice(VoiceId(voice_id))

    assert api.requests == []


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        (
            {"detail": "API key is revoked or expired"},
            "API key is revoked or expired",
        ),
        ({"error": "legacy shape"}, "legacy shape"),
    ],
)
async def test_refusal_carries_the_status_and_the_reason(
    api: FakeApi, client: GradiumApiClient, body: Any, detail: str
):
    # A caller needs the status to decide what to do and the server's reason
    # to tell the user why. Code written against aiohttp keeps working.
    api.reply("GET", "usages/credits", status=401, json=body)

    with pytest.raises(ApiError) as error:
        await client.get_credits()

    assert error.value.status == 401
    assert error.value.detail == detail
    assert detail in str(error.value)
    assert isinstance(error.value, aiohttp.ClientResponseError)


async def test_error_does_not_print_the_credentials(
    api: FakeApi, client: GradiumApiClient
):
    # Errors are logged and sent to error trackers, often with `repr`. The
    # API key travels in the request headers and must not follow.
    api.reply("GET", "usages/credits", status=500, json={"detail": "boom"})

    with pytest.raises(ApiError) as error:
        await client.get_credits()

    printed = f"{error.value!r} {error.value} {error.value.request_info}"
    assert "gd_test_key" not in printed
    assert error.value.request_info.headers["x-api-key"] == "<redacted>"
    assert error.value.request_info.url.path == "/api/usages/credits"


async def test_token_exchange_carries_no_credentials(
    api: FakeApi, client: GradiumApiClient
):
    # The identity token is the only proof the exchange asks for. A client
    # that holds other credentials keeps them to itself, and the tokens stay
    # out of `repr`, which ends up in logs.
    api.reply("POST", "oauth/token", json=EXCHANGED)

    answer = await client.exchange_token(EXCHANGE)

    (request,) = api.requests
    assert request.headers["content-type"] == (
        "application/x-www-form-urlencoded"
    )
    assert "x-api-key" not in request.headers
    assert "authorization" not in request.headers
    assert answer.access_token == "access.jwt"
    assert "identity.jwt" not in repr(EXCHANGE)
    assert "access.jwt" not in repr(answer)


async def test_validation_errors_are_kept_whole(
    api: FakeApi, client: GradiumApiClient
):
    # A 422 lists every invalid field: none of it may be lost.
    errors = [{"loc": ["body", "language"], "msg": "bad", "type": "enum"}]
    api.reply(
        "POST", "voice-generator/generate", status=422, json={"detail": errors}
    )

    with pytest.raises(ApiError) as error:
        await client.generate_voice(
            schemas.VoiceGenerationRequest(
                prompt="x", language=LanguageCode("xx")
            )
        )

    assert error.value.detail == errors


async def test_post_text_to_speech_streams_the_raw_audio(
    api: FakeApi, client: GradiumApiClient
):
    # With `only_audio` the body is the audio itself, to write to a file.
    api.reply(
        "POST",
        "speech/tts",
        body=b"RIFFaudio",
        content_type="audio/wav",
        headers={"x-gradium-residency": "none"},
    )
    request = tts.PostRequest(
        text="Hello",
        voice_id=VoiceId("v1"),
        output_format=AudioFormat("wav"),
        only_audio=True,
    )

    async with client.post_text_to_speech(request) as stream:
        audio = b"".join([chunk async for chunk in stream.iter_bytes()])
        content_type = stream.content_type
        residency = stream.headers.get("x-gradium-residency")

    assert api.requests[0].json == {
        "text": "Hello",
        "voice_id": "v1",
        "output_format": "wav",
        "only_audio": True,
    }
    assert (audio, content_type, residency) == (
        b"RIFFaudio",
        "audio/wav",
        "none",
    )


async def test_post_speech_to_text_streams_the_messages(
    api: FakeApi, client: GradiumApiClient
):
    # The transcript comes as one JSON message per line, whatever the way
    # the lines are cut into network chunks or terminated.
    api.reply(
        "POST",
        "speech/asr",
        body=(
            b'{"type":"text","text":"Hello","start_s":0.5,"stream_id":0}\n'
            b"\n"
            b'{"type":"end_text","stop_s":0.9,"stream_id":0}\r\n'
            b'{"type":"end_of_stream"}'
        ),
        content_type="application/x-ndjson",
    )
    query = schemas.PostSpeechToTextQuery(
        json_config=JsonEncoded('{"language": "en"}')
    )

    async with client.post_speech_to_text(
        b"RIFF....", query, content_type=ContentType("audio/wav")
    ) as stream:
        messages = [message async for message in stream.iter_messages()]

    (request,) = api.requests
    assert request.query == {"json_config": '{"language": "en"}'}
    assert request.headers["content-type"] == "audio/wav"
    assert request.body == b"RIFF...."
    assert [type(m) for m in messages] == [
        stt.TextResponse,
        stt.EndTextResponse,
        stt.EndOfStreamResponse,
    ]
    assert messages[0] == stt.TextResponse(
        text="Hello", start_s=Seconds(0.5), stream_id=StreamId(0)
    )


async def test_refused_stream_raises_before_any_data(
    api: FakeApi, client: GradiumApiClient
):
    # A streamed request that the server refuses must fail on entry, not
    # hand over an error body as if it were audio.
    api.reply(
        "POST", "speech/tts", status=400, json={"detail": "unknown voice"}
    )

    with pytest.raises(ApiError, match="unknown voice"):
        async with client.post_text_to_speech(tts.PostRequest(text="Hello")):
            pytest.fail("the stream was handed over")


async def test_client_works_without_a_context_manager(api: FakeApi):
    # `client = GradiumApiClient(...)` followed by calls is legitimate use:
    # it must work and leave no connection behind. The test suite turns the
    # warning of an unclosed session into a failure.
    api.reply("GET", "usages/credits", json=ENDPOINTS["get_credits"].reply)
    client = GradiumApiClient(
        auth=ApiKeyAuth(ApiKey("gd_test_key")), base_url=BaseUrl(api.base_url)
    )

    await client.get_credits()
    await client.get_credits()

    assert len(api.requests) == 2
