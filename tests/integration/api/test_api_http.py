"""The HTTP endpoints of the live API, through `gradium.api`.

Every test here also checks the contract the dataclasses encode: a response
that lacks a documented field fails to decode.
"""

import uuid

import pytest
from integration.conftest import (
    EXPECTED_WORDS,
    LANGUAGE,
    SENTENCE,
    VOICE_ID,
    words,
)

from gradium.api import (
    ApiError,
    ApiKeyAuth,
    GradiumApiClient,
    schemas,
    stt,
    tts,
)
from gradium.api.types import (
    ApiKey,
    AudioFormat,
    BaseUrl,
    ContentType,
    Count,
    JsonEncoded,
    LanguageCode,
    PronunciationId,
    VoiceId,
)


async def test_credits(client: GradiumApiClient):
    # The balance is what an application checks before a costly request.
    summary = await client.get_credits()

    assert summary.allocated_credits >= 0
    assert isinstance(summary.remaining_credits, int)
    assert summary.billing_period


async def test_usage_summary(client: GradiumApiClient):
    # Not in the published reference: this is the check that the endpoint
    # and its fields still exist.
    summary = await client.get_usage_summary(
        schemas.GetUsageSummaryQuery(current_month=True)
    )

    assert summary.sessions >= 0
    assert summary.consumed_credits >= 0


async def test_catalog_voices_can_be_listed_and_fetched(
    client: GradiumApiClient,
):
    # Picking a voice starts from the catalog: the listing honours its
    # filters, and each entry can be fetched by the id it gives.
    voices = await client.get_voices(
        schemas.GetVoicesQuery(include_catalog=True, limit=Count(5))
    )

    assert 0 < len(voices) <= 5
    fetched = await client.get_voice(voices[0].uid)
    assert fetched.uid == voices[0].uid
    assert fetched.name == voices[0].name

    emma = await client.get_voice(VOICE_ID)
    assert emma.is_catalog and emma.language == LANGUAGE


async def test_unknown_voice_is_refused_with_a_status(client: GradiumApiClient):
    # The client sends an id it cannot judge. The refusal has to come back
    # as an error that carries the status and the server's reason.
    with pytest.raises(ApiError) as error:
        await client.get_voice(VoiceId("this-voice-does-not-exist"))

    assert error.value.status in (404, 422)
    assert error.value.detail


async def test_invalid_api_key_is_refused(base_url: BaseUrl):
    # A revoked or mistyped key is the first failure a user meets.
    client = GradiumApiClient(
        auth=ApiKeyAuth(ApiKey("gd_not_a_key")), base_url=base_url
    )

    with pytest.raises(ApiError) as error:
        await client.get_credits()

    assert error.value.status in (401, 403)


async def test_out_of_range_value_is_judged_by_the_server(
    client: GradiumApiClient,
):
    # The client validates nothing: a value the API documents as out of
    # range must reach the server and be refused there.
    with pytest.raises(ApiError) as error:
        await client.similar_voices(
            VOICE_ID,
            schemas.SimilarVoicesQuery(language=LANGUAGE, top_k=Count(10_000)),
        )

    assert error.value.status == 422


async def test_pronunciation_dictionary_lifecycle(client: GradiumApiClient):
    # A dictionary is created, read, changed, listed and deleted. Deleting
    # is checked too: a leftover would pile up in the organization.
    name = f"sdk-integration-{uuid.uuid4().hex[:8]}"
    created = await client.create_pronunciation_dictionary(
        schemas.PronunciationDictionaryCreate(
            name=name,
            language=LANGUAGE,
            rules=[
                schemas.PronunciationRuleCreate(
                    original="SQL", rewrite="sequel"
                )
            ],
        )
    )
    try:
        assert created.name == name
        assert [(r.original, r.rewrite) for r in created.rules] == [
            ("SQL", "sequel")
        ]

        fetched = await client.get_pronunciation_dictionary(created.uid)
        assert fetched.uid == created.uid

        updated = await client.update_pronunciation_dictionary(
            created.uid,
            schemas.PronunciationDictionaryUpdate(description="updated"),
        )
        assert updated.description == "updated"
        # A field left unset is left alone by the server.
        assert updated.name == name
        assert len(updated.rules) == 1

        listing = await client.list_pronunciation_dictionaries(
            schemas.ListPronunciationDictionariesQuery(limit=Count(1000))
        )
        assert created.uid in [d.uid for d in listing.dictionaries]
        assert listing.total >= 1
    finally:
        await client.delete_pronunciation_dictionary(created.uid)

    with pytest.raises(ApiError) as error:
        await client.get_pronunciation_dictionary(PronunciationId(created.uid))
    assert error.value.status == 404


async def test_voice_design_listings(client: GradiumApiClient):
    # The read-only side of voice design: the accents a voice can be
    # localized to, and the candidates the organization holds.
    accents = await client.list_available_accents()
    candidates = await client.list_voice_embeddings(
        schemas.ListVoiceEmbeddingsQuery(limit=Count(5))
    )

    assert LanguageCode("en") in accents.languages
    assert all(accents.languages[LanguageCode("en")])
    assert len(candidates.embeddings) <= 5


async def test_post_text_to_speech_gives_raw_audio(client: GradiumApiClient):
    # The one-request way to get an audio file.
    request = tts.PostRequest(
        text="Hello.",
        voice_id=VOICE_ID,
        output_format=AudioFormat("wav"),
        only_audio=True,
    )

    async with client.post_text_to_speech(request) as stream:
        audio = await stream.read()

    assert audio[:4] == b"RIFF" and len(audio) > 1000


async def test_post_text_to_speech_gives_messages(client: GradiumApiClient):
    # Without `only_audio` the body is the message stream of the WebSocket,
    # one JSON document per line, closed by `end_of_stream`.
    request = tts.PostRequest(
        text="Hello.", voice_id=VOICE_ID, output_format=AudioFormat("pcm")
    )

    async with client.post_text_to_speech(request) as stream:
        messages = [message async for message in stream.iter_messages()]

    kinds = [type(message) for message in messages]
    assert tts.AudioResponse in kinds
    assert kinds[-1] is tts.EndOfStreamResponse
    assert tts.ErrorResponse not in kinds


async def test_post_speech_to_text_transcribes_a_recording(
    client: GradiumApiClient, spoken_wav: bytes
):
    # A whole recording goes up in one request and its transcript comes
    # back as a stream of messages.
    query = schemas.PostSpeechToTextQuery(
        json_config=JsonEncoded('{"language": "en"}')
    )

    async with client.post_speech_to_text(
        spoken_wav, query, content_type=ContentType("audio/wav")
    ) as stream:
        messages = [message async for message in stream.iter_messages()]

    transcript = " ".join(
        m.text for m in messages if isinstance(m, stt.TextResponse)
    )
    assert EXPECTED_WORDS <= words(transcript), (SENTENCE, transcript)
    assert isinstance(messages[-1], stt.EndOfStreamResponse)


async def test_refused_post_fails_before_the_stream(client: GradiumApiClient):
    # A bad voice is reported by the HTTP status, not by a broken body.
    request = tts.PostRequest(
        text="Hello.", voice_id=VoiceId("this-voice-does-not-exist")
    )

    with pytest.raises(ApiError) as error:
        async with client.post_text_to_speech(request):
            pytest.fail("the stream was handed over")

    assert 400 <= error.value.status < 500
