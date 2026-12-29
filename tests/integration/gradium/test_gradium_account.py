"""Voices, pronunciations and usage against the live API, and the CLI."""

import asyncio
import pathlib
import sys
import uuid

import pytest
from integration.conftest import (
    EXPECTED_WORDS,
    LANGUAGE,
    SENTENCE,
    SIMILARITY_VOICE_ID,
    VOICE_ID,
    words,
)

from gradium import ApiError, GradiumClient, STTSetup, TTSSetup
from gradium.schemas import PronunciationRuleCreate
from gradium.types import AudioFormat, BaseUrl, Count, VoiceId


async def test_credits_and_usage(client: GradiumClient):
    # What a dashboard shows: the balance and the consumption so far.
    summary = await client.credits()
    usage = await client.usage_summary()

    assert summary.allocated_credits >= 0 and summary.billing_period
    assert usage.consumed_credits >= 0


async def test_voices(client: GradiumClient):
    # The catalog is listed on request only, and a voice can be fetched by
    # the id used to speak with it.
    catalog = await client.voice_list(include_catalog=True, limit=Count(20))
    emma = await client.voice_get(VOICE_ID)

    assert catalog and any(voice.is_catalog for voice in catalog)
    assert (emma.uid, emma.is_catalog) == (VOICE_ID, True)


async def test_similar_voices(client: GradiumClient):
    # Finding voices close to one that is liked: closest first, and not
    # more than asked.
    matches = await client.voice_similar(
        SIMILARITY_VOICE_ID, language=LANGUAGE, top_k=Count(3)
    )

    assert 0 < len(matches) <= 3
    similarities = [match.similarity for match in matches]
    assert similarities == sorted(similarities, reverse=True)


async def test_refused_request_raises_the_api_error(client: GradiumClient):
    # The server's refusal reaches the caller with its status.
    with pytest.raises(ApiError) as error:
        await client.voice_get(VoiceId("this-voice-does-not-exist"))

    assert error.value.status in (404, 422)


async def test_pronunciation_dictionary_applies_to_speech(
    client: GradiumClient,
):
    # The reason dictionaries exist: a rule changes what is spoken. The
    # words the server reports as spoken show the rewrite.
    created = await client.pronunciation_create(
        name=f"sdk-integration-{uuid.uuid4().hex[:8]}",
        language=LANGUAGE,
        rules=[PronunciationRuleCreate(original="Zorglub", rewrite="banana")],
    )
    try:
        assert created.uid in [d.uid for d in await client.pronunciation_list()]
        renamed = await client.pronunciation_update(
            created.uid, description="used by the SDK integration tests"
        )
        assert renamed.description == "used by the SDK integration tests"
        assert (await client.pronunciation_get(created.uid)).rules

        result = await client.tts(
            TTSSetup(
                voice_id=VOICE_ID,
                output_format=AudioFormat("wav"),
                pronunciation_id=created.uid,
            ),
            "I would like a Zorglub please.",
        )
        transcript = await client.stt(
            STTSetup(
                input_format=AudioFormat("wav"), json_config={"language": "en"}
            ),
            result.raw_data,
        )
    finally:
        await client.pronunciation_delete(created.uid)

    assert "banana" in words(transcript.text), transcript.text


async def test_one_shot_tts(client: GradiumClient):
    # The HTTP request used to audition a voice returns a playable file.
    preview = await client.voice_tts(VOICE_ID, "Hello.")

    assert preview.raw_data[:4] == b"RIFF"
    assert preview.output_format == "wav"


async def test_watermark_check_reads_the_recording(
    client: GradiumClient, spoken_wav: bytes, tmp_path: pathlib.Path
):
    # The recording must reach the detector whole: the duration it reports
    # is the one of the file. The verdict itself is the detector's business,
    # and it is not reliable on a clip of a few seconds.
    recording = tmp_path / "generated.wav"
    recording.write_bytes(spoken_wav)
    sent_s = len(spoken_wav) / (48000 * 2)

    verdict = await client.watermark_verify(recording)

    assert abs(verdict.duration_s - sent_s) < 0.5
    assert 0 <= verdict.confidence <= 1
    assert isinstance(verdict.generated_by_gradium, bool)


async def _gradium(
    *args: str, credentials_env: dict[str, str], base_url: BaseUrl
) -> bytes:
    """Run the installed `gradium` command and give its standard output."""
    process = await asyncio.create_subprocess_exec(
        str(pathlib.Path(sys.executable).parent / "gradium"),
        *args,
        "--gradium-base-url",
        base_url,
        env={**credentials_env, "PATH": ""},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=120)
    assert process.returncode == 0, stderr.decode()
    return stdout


async def test_command_line_round_trip(
    credentials_env: dict[str, str], base_url: BaseUrl, tmp_path: pathlib.Path
):
    # The CLI as a user runs it: `gradium tts` writes a file that
    # `gradium stt` transcribes back, with the credentials taken
    # from the environment.
    recording = tmp_path / "sentence.wav"

    await _gradium(
        "tts",
        SENTENCE,
        "--voice-id",
        VOICE_ID,
        "-o",
        str(recording),
        credentials_env=credentials_env,
        base_url=base_url,
    )
    transcript = await _gradium(
        "stt",
        str(recording),
        "--language",
        "en",
        credentials_env=credentials_env,
        base_url=base_url,
    )

    assert recording.read_bytes()[:4] == b"RIFF"
    assert EXPECTED_WORDS <= words(transcript.decode()), transcript
