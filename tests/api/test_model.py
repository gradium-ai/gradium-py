"""Conversion between the dataclasses and the JSON of the API."""

import pytest

from gradium.api import DecodeError, decode, encode, s2s, schemas, stt, tts
from gradium.api.types import (
    Credits,
    JsonEncoded,
    LanguageCode,
    NoticeCode,
    TagCategory,
    TagValue,
    VoiceId,
    VoiceName,
)


def test_request_sends_what_is_set_and_nothing_else():
    # A request must be able to say three different things about a field:
    # nothing (the server default applies), `null`, or a value. `voice` is
    # the case that matters: its server default is "default", so speaking
    # with an embedding takes an explicit `null`.
    setup = tts.SetupRequest(
        voice_id=VoiceId("abc"), voice=None, json_config={"temp": 0.3}
    )

    assert encode(setup) == {
        "type": "setup",
        "voice_id": "abc",
        "voice": None,
        "json_config": {"temp": 0.3},
    }


def test_request_extra_reaches_the_wire_and_wins():
    # `extra` is how a caller uses a server option this package does not
    # name yet, or overrides a field it does name.
    setup = tts.SetupRequest(
        voice=VoiceName("named"),
        extra={"rewriter_model_name": "r1", "voice": "from-extra"},
    )

    assert encode(setup) == {
        "type": "setup",
        "voice": "from-extra",
        "rewriter_model_name": "r1",
    }


def test_nested_requests_are_encoded_with_the_same_rules():
    # Rules of a dictionary are requests themselves: their unset fields must
    # be left out too.
    body = schemas.PronunciationDictionaryCreate(
        name="brands",
        language=LanguageCode("en"),
        rules=[
            schemas.PronunciationRuleCreate(original="SQL", rewrite="sequel")
        ],
    )

    assert encode(body) == {
        "name": "brands",
        "language": "en",
        "rules": [{"original": "SQL", "rewrite": "sequel"}],
    }


def test_response_keeps_the_fields_it_does_not_know():
    # A server that adds a field must not break the client, and the field
    # must stay reachable.
    summary = decode(
        schemas.CreditsSummary,
        {
            "remaining_credits": 10,
            "allocated_credits": 100,
            "billing_period": "monthly",
            "overage": True,
        },
    )

    assert summary.remaining_credits == Credits(10)
    assert summary.plan_name == ""
    assert summary.extra == {"overage": True}


def test_response_decodes_nested_structures():
    # Typed access has to work all the way down, e.g. `match.voice.uid`.
    response = decode(
        schemas.MatchResponse,
        {
            "matches": [
                {
                    "similarity": 0.9,
                    "voice": {
                        "uid": "v1",
                        "name": "Emma",
                        "is_catalog": True,
                        "is_pro_clone": False,
                        "tags": [{"category": "gender", "value": "feminine"}],
                    },
                }
            ]
        },
    )

    voice = response.matches[0].voice
    assert isinstance(voice, schemas.APIVoiceResponse)
    assert voice.uid == VoiceId("v1")
    assert voice.tags == [
        schemas.ExportedTag(
            category=TagCategory("gender"), value=TagValue("feminine")
        )
    ]


def test_response_missing_a_documented_field_is_reported():
    # A payload that breaks the contract fails with the name of the field
    # and the payload, not with an AttributeError far from the cause.
    payload = {"remaining_credits": 10}

    with pytest.raises(DecodeError, match="allocated_credits") as error:
        decode(schemas.CreditsSummary, payload)

    assert error.value.payload == payload


def test_values_are_not_validated():
    # The server is the only judge of a value: the client must neither
    # refuse nor rewrite what it does not understand, in either direction.
    setup = stt.SetupRequest(json_config=JsonEncoded("not json"))
    assert encode(setup)["json_config"] == "not json"

    step = stt.decode_response(
        {
            "type": "step",
            "step_idx": "seven",
            "step_duration_s": None,
            "total_duration_s": 1,
            "vad": "soon",
        }
    )
    assert isinstance(step, stt.StepResponse)
    assert (step.step_idx, step.vad) == ("seven", "soon")


@pytest.mark.parametrize(
    "payload",
    [
        {"type": "stats", "json_stats": "{}"},
        {"no": "type"},
        ["not", "an", "object"],
    ],
)
def test_message_of_an_unknown_type_is_handed_over_as_is(payload):
    # New server messages must flow through an old client untouched.
    message = tts.decode_response(payload)

    assert isinstance(message, tts.UnknownResponse)
    assert message.payload == payload


def test_legacy_vad_message_is_a_step():
    # Older servers name the voice activity message `vad`.
    message = stt.decode_response(
        {
            "type": "vad",
            "vad": [{"horizon_s": 2.0, "inactivity_prob": 0.7}],
            "step_idx": 3,
            "step_duration_s": 0.08,
            "total_duration_s": 0.24,
        }
    )

    assert isinstance(message, stt.StepResponse)
    assert message.type == "vad"
    assert message.vad[0].inactivity_prob == 0.7


@pytest.mark.parametrize(
    ("notices", "codes"),
    [
        ({}, []),
        ({"notices": None}, []),
        ({"notices": []}, []),
        (
            {"notices": [{"code": "low_credits", "message": "Top up."}]},
            ["low_credits"],
        ),
        (
            {"notices": [{"code": "new", "message": "Hi.", "url": "u"}]},
            ["new"],
        ),
    ],
)
def test_every_ready_message_carries_its_notices(notices, codes):
    # The server warns about the account, e.g. low credits, in the `ready`
    # message of every speech endpoint. It leaves `notices` out when there
    # is nothing to report, and adds codes over time: an old client must
    # keep a code it does not know rather than fail the session.
    payload = {
        "type": "ready",
        "request_id": "r",
        "model_name": "default",
        "sample_rate": 24000,
        "frame_size": 1920,
        **notices,
    }

    for module in (tts, stt, s2s):
        ready = module.decode_response(payload)
        assert isinstance(ready, module.ReadyResponse)
        assert [notice.code for notice in ready.notices] == [
            NoticeCode(code) for code in codes
        ]


def test_null_in_a_field_that_cannot_hold_none_takes_its_default():
    # `null` and a missing key mean the same to the server: a list must
    # stay a list, so that a client can iterate over it unchecked.
    ready = tts.decode_response(
        {
            "type": "ready",
            "request_id": "r",
            "model_name": "default",
            "sample_rate": 48000,
            "frame_size": 3840,
            "audio_stream_names": None,
            "model_ext": None,
        }
    )

    assert isinstance(ready, tts.ReadyResponse)
    assert ready.audio_stream_names == []
    assert ready.model_ext is None
    assert ready.extra == {}
