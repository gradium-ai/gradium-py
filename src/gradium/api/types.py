"""Named scalar types of the Gradium API.

A bare `str` or `int` says nothing about what it holds, and a type checker
happily lets a voice id go where a model name is expected. Every scalar that
is an identifier, a coded value, an encoded payload or a quantity with a unit
has its own `NewType` here.

Free-form human text (names, descriptions, prompts, the text to synthesize,
error messages) stays `str`, and flags stay `bool`.

These types carry no validation: `AudioFormat("flac")` is accepted, sent as
is, and it is the server that refuses it.
"""

from collections.abc import Mapping
from typing import Any, NewType, TypeAlias

# -- Connection --------------------------------------------------------------

ApiKey = NewType("ApiKey", str)
"""Secret API key, sent in the `x-api-key` header."""

TempToken = NewType("TempToken", str)
"""Short-lived single-use token, sent as the `?token=` query parameter."""

AccessToken = NewType("AccessToken", str)
"""Short-lived token of a service account, sent as `Authorization: Bearer`."""

IdentityToken = NewType("IdentityToken", str)
"""JWT a platform (GitHub Actions, Kubernetes, a cloud) issues to a workload,
exchanged for an `AccessToken`."""

ProviderId = NewType("ProviderId", str)
"""UUID of a workload identity provider, i.e. a platform the organization
trusts to vouch for its workloads."""

BaseUrl = NewType("BaseUrl", str)
"""URL the endpoint paths are resolved against, e.g. `https://api.gradium.ai/api/`."""

UrlPath = NewType("UrlPath", str)
"""Endpoint path relative to the base URL, e.g. `speech/tts`."""

ApiSource = NewType("ApiSource", str)
"""Value of the `x-api-source` header, naming the calling client."""

HeaderName = NewType("HeaderName", str)
HeaderValue = NewType("HeaderValue", str)

ContentType = NewType("ContentType", str)
"""MIME type, e.g. `audio/wav`."""

Filename = NewType("Filename", str)

HttpStatus = NewType("HttpStatus", int)

CloseCode = NewType("CloseCode", int)
"""WebSocket close code, also carried by `error` messages."""

# -- Identifiers -------------------------------------------------------------

VoiceId = NewType("VoiceId", str)
"""Id of a catalog or custom voice (`voice_uid` in paths, `voice_id` in speech requests)."""

VoiceName = NewType("VoiceName", str)
"""Name of a predefined voice, for the `voice` selector."""

VoiceEmbedding = NewType("VoiceEmbedding", str)
"""Base64-encoded voice embedding, for the `voice_emb` selector."""

EmbeddingId = NewType("EmbeddingId", str)
"""Id of a voice candidate, prefixed `vox_emb_`."""

PronunciationId = NewType("PronunciationId", str)
"""Id of a pronunciation dictionary."""

PronunciationRuleId = NewType("PronunciationRuleId", int)

KeywordBoostId = NewType("KeywordBoostId", str)
"""Id of a stored keyword boost set."""

OrgId = NewType("OrgId", str)

RequestId = NewType("RequestId", str)
"""Server-side id of a speech request, for logs and support."""

ClientReqId = NewType("ClientReqId", str)
"""Client-chosen id that correlates the messages of one multiplexed request."""

StreamId = NewType("StreamId", int)
"""Index of an audio or text stream within a request."""

FlushId = NewType("FlushId", int)
"""Client-chosen id of a `flush`, echoed by the matching `flushed`."""

# -- Coded values ------------------------------------------------------------

ModelName = NewType("ModelName", str)
"""Model alias, e.g. `default`."""

ModelExt = NewType("ModelExt", str)
"""Resolved model identifier."""

StreamName = NewType("StreamName", str)

AudioFormat = NewType("AudioFormat", str)
"""Audio encoding, e.g. `wav`, `pcm`, `opus`, `pcm_16000`, `ulaw_8000`."""

LanguageCode = NewType("LanguageCode", str)
"""Language code, e.g. `en`."""

Locale = NewType("Locale", str)
Accent = NewType("Accent", str)
Gender = NewType("Gender", str)
UseCase = NewType("UseCase", str)
Channel = NewType("Channel", str)
TagCategory = NewType("TagCategory", str)
TagValue = NewType("TagValue", str)

LogLevel = NewType("LogLevel", str)
"""`debug`, `info`, `warning` or `error`."""

Residency = NewType("Residency", str)
"""Data residency a session got, e.g. `pinned; zone=eu`."""

NoticeCode = NewType("NoticeCode", str)
"""What a session notice is about, e.g. `low_credits`. New codes may come."""

EmbeddingKind = NewType("EmbeddingKind", str)
"""How a voice candidate was made: `generate`, `edit_language` or `enhance`."""

BillingPeriod = NewType("BillingPeriod", str)
PlanName = NewType("PlanName", str)

# -- Encoded payloads --------------------------------------------------------

Base64Audio = NewType("Base64Audio", str)
"""Base64-encoded audio chunk, as carried by `audio` messages."""

JsonEncoded = NewType("JsonEncoded", str)
"""A JSON document serialized to a string."""

JsonConfig: TypeAlias = Mapping[str, Any] | JsonEncoded
"""Model settings: the API takes either an object or its JSON encoding."""

IsoDateTime = NewType("IsoDateTime", str)
"""ISO 8601 date and time, as sent by the server."""

IsoDate = NewType("IsoDate", str)
"""ISO 8601 calendar date, as sent by the server."""

# -- Quantities --------------------------------------------------------------

Seconds = NewType("Seconds", float)
Hertz = NewType("Hertz", int)
Samples = NewType("Samples", int)
Frames = NewType("Frames", int)
"""A number of model frames (80 ms each)."""

Days = NewType("Days", int)
Credits = NewType("Credits", int)
Characters = NewType("Characters", int)
Count = NewType("Count", int)
Offset = NewType("Offset", int)
StepIndex = NewType("StepIndex", int)
SpeakerIndex = NewType("SpeakerIndex", int)

Probability = NewType("Probability", float)
Similarity = NewType("Similarity", float)
"""Cosine similarity, from -1 to 1."""

Confidence = NewType("Confidence", float)
Rank = NewType("Rank", float)
CfgScale = NewType("CfgScale", float)
