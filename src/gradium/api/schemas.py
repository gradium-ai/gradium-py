"""Data structures of the HTTP endpoints.

One dataclass per schema of the OpenAPI specification, with the same name and
the same fields. The request bodies that FastAPI names `Body_...` are called
`...Body`, and the query parameters of an endpoint are grouped in a `...Query`.

Request fields default to `UNSET` when the API does not require them, and an
unset field is not sent: the server applies its own default.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from ._model import UNSET, Request, Response, Unset
from .types import (
    Accent,
    AccessToken,
    AudioFormat,
    BillingPeriod,
    CfgScale,
    Channel,
    Characters,
    Confidence,
    ContentType,
    Count,
    Credits,
    Days,
    EmbeddingId,
    EmbeddingKind,
    Filename,
    Gender,
    IdentityToken,
    IsoDate,
    IsoDateTime,
    JsonEncoded,
    LanguageCode,
    Locale,
    ModelName,
    Offset,
    OrgId,
    PlanName,
    PronunciationId,
    PronunciationRuleId,
    ProviderId,
    Rank,
    Seconds,
    Similarity,
    TagCategory,
    TagValue,
    TempToken,
    UseCase,
    VoiceId,
)


@dataclass(frozen=True, kw_only=True)
class AudioFile:
    """A file part of a multipart request.

    Attributes:
        content: The bytes of the file.
        filename: File name declared in the part.
        content_type: MIME type declared in the part.
    """

    content: bytes
    filename: Filename | Unset = UNSET
    content_type: ContentType | Unset = UNSET


# -- Voices ------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class ExportedTag(Response):
    value: TagValue
    category: TagCategory | None = None


@dataclass(frozen=True, kw_only=True)
class APIVoiceResponse(Response):
    """A catalog or custom voice.

    Attributes:
        rank: Catalog display order, lowest first. None for custom voices.
    """

    uid: VoiceId
    name: str
    is_catalog: bool
    is_pro_clone: bool
    description: str | None = None
    filename: Filename | None = None
    start_s: Seconds | None = None
    language: LanguageCode | None = None
    rank: Rank | None = None
    tags: list[ExportedTag] = field(default_factory=list)


@dataclass(frozen=True, kw_only=True)
class CreateVoiceBody(Request):
    """Multipart body of `POST /voices/` (`Body_create_voice_voices__post`).

    Attributes:
        audio_file: The audio sample to clone.
        language: Language spoken in the audio sample.
        input_format: Audio format. The server infers it from the file name
            when omitted.
        enhance: Whether the server enhances the new clone.
    """

    audio_file: AudioFile
    name: str
    language: LanguageCode
    input_format: AudioFormat | Unset = UNSET
    description: str | Unset = UNSET
    start_s: Seconds | Unset = UNSET
    enhance: bool | Unset = UNSET
    timeout_s: Seconds | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class VoiceCreateResponse(Response):
    uid: VoiceId | None = None
    error: str | None = None
    was_updated: bool = False


@dataclass(frozen=True, kw_only=True)
class GetVoicesQuery(Request):
    """Query parameters of `GET /voices/`."""

    skip: Offset | Unset = UNSET
    limit: Count | Unset = UNSET
    include_catalog: bool | Unset = UNSET
    locale: Locale | Unset = UNSET
    gender: Gender | Unset = UNSET
    use_case: UseCase | Unset = UNSET
    channel: Channel | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class VoiceUpdate(Request):
    name: str | None | Unset = UNSET
    description: str | None | Unset = UNSET
    language: LanguageCode | None | Unset = UNSET
    start_s: Seconds | None | Unset = UNSET
    tags: Sequence[Mapping[str, str | bool | None]] | None | Unset = UNSET
    rank: Rank | None | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class MatchVoicesBody(Request):
    """Multipart body of `POST /voices/match`.

    Attributes:
        audio_file: A recording of one person speaking.
        language: Only voices of this language are returned.
        top_k: How many voices to return, at most.
    """

    audio_file: AudioFile
    language: LanguageCode
    top_k: Count | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class SimilarVoicesQuery(Request):
    """Query parameters of `GET /voices/{voice_uid}/similar`."""

    language: LanguageCode
    top_k: Count | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class VoiceMatch(Response):
    """A voice and its cosine similarity to the recording or voice."""

    voice: APIVoiceResponse
    similarity: Similarity


@dataclass(frozen=True, kw_only=True)
class MatchResponse(Response):
    """The voices closest to a recording or to another voice.

    Attributes:
        matches: Closest first.
    """

    matches: list[VoiceMatch]


# -- Pronunciations ----------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class PronunciationRuleCreate(Request):
    original: str
    rewrite: str
    case_sensitive: bool | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class PronunciationRuleResponse(Response):
    original: str
    rewrite: str
    id: PronunciationRuleId
    case_sensitive: bool = False


@dataclass(frozen=True, kw_only=True)
class PronunciationDictionaryCreate(Request):
    name: str
    language: LanguageCode
    description: str | None | Unset = UNSET
    rules: Sequence[PronunciationRuleCreate] | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class PronunciationDictionaryUpdate(Request):
    name: str | None | Unset = UNSET
    description: str | None | Unset = UNSET
    language: LanguageCode | None | Unset = UNSET
    rules: Sequence[PronunciationRuleCreate] | None | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class PronunciationDictionaryResponse(Response):
    name: str
    language: LanguageCode
    uid: PronunciationId
    org_uid: OrgId
    created_at: IsoDateTime
    description: str | None = None
    rules: list[PronunciationRuleResponse] = field(default_factory=list)


@dataclass(frozen=True, kw_only=True)
class ListPronunciationDictionariesQuery(Request):
    """Query parameters of `GET /pronunciations/`."""

    limit: Count | Unset = UNSET
    offset: Offset | Unset = UNSET
    language: LanguageCode | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class PronunciationDictionaryListResponse(Response):
    dictionaries: list[PronunciationDictionaryResponse]
    total: Count


# -- Usage -------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class CreditsSummary(Response):
    remaining_credits: Credits
    allocated_credits: Credits
    billing_period: BillingPeriod
    next_rollover_date: IsoDate | None = None
    plan_name: PlanName = PlanName("")


@dataclass(frozen=True, kw_only=True)
class GetUsageSummaryQuery(Request):
    """Query parameters of `GET /usages/summary`.

    Attributes:
        days: Number of days to look back. Overrides `current_month`.
        current_month: Restrict the summary to the current month.
    """

    days: Days | Unset = UNSET
    current_month: bool | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class UsageSummary(Response):
    """Sum of the usage metrics of the calling API key."""

    sessions: Count
    egress_audio_duration: Seconds
    egress_text_size: Characters
    egress_messages: Count
    ingress_audio_duration: Seconds
    ingress_text_size: Characters
    ingress_messages: Count
    consumed_credits: Credits


# -- API keys ----------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class TempTokenResponse(Response):
    """A short-lived token standing for the API key that asked for it.

    Attributes:
        token: Single-use token for the `?token=` parameter of a WebSocket
            URL.
    """

    token: TempToken
    expires_at: IsoDateTime


# -- Workload identity federation --------------------------------------------

TOKEN_EXCHANGE_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:token-exchange"
JWT_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:jwt"


@dataclass(frozen=True, kw_only=True)
class TokenExchangeBody(Request):
    """Form body of `POST /oauth/token`, the token exchange of RFC 8693.

    Attributes:
        provider_uid: The workload identity provider that trusts the issuer
            of `subject_token`.
        subject_token: The identity token the platform gave the workload.
        grant_type: Always the token exchange grant.
        subject_token_type: Always a JWT.
    """

    provider_uid: ProviderId
    subject_token: IdentityToken = field(repr=False)
    grant_type: str = TOKEN_EXCHANGE_GRANT_TYPE
    subject_token_type: str = JWT_TOKEN_TYPE


@dataclass(frozen=True, kw_only=True)
class TokenExchangeResponse(Response):
    """An access token of the service account a provider's rule names.

    Attributes:
        access_token: Sent as `Authorization: Bearer` on HTTP requests and
            WebSocket handshakes.
        token_type: `Bearer`.
        expires_in: Seconds the token stays valid. At most an hour, and never
            past the expiry of the identity token it was exchanged for.
    """

    access_token: AccessToken = field(repr=False)
    token_type: str
    expires_in: Seconds
    issued_token_type: str | Unset = UNSET


# -- Voice design, enhancement and localization ------------------------------


@dataclass(frozen=True, kw_only=True)
class VoiceGeneratorConfig(Request):
    """Advanced sampling options of a voice generation.

    Attributes:
        cfg_scale: How closely the sampled voice follows the description.
    """

    cfg_scale: CfgScale | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class VoiceGenerationRequest(Request):
    """Body of `POST /voice-generator/generate`.

    Attributes:
        prompt: The voice description.
        language: Language the voice will speak.
        n_samples: Number of candidate voices to sample from the description.
        json_config: Advanced sampling options.
    """

    prompt: str
    language: LanguageCode
    n_samples: Count | Unset = UNSET
    json_config: VoiceGeneratorConfig | None | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class GeneratedEmbedding(Response):
    """A voice candidate.

    Attributes:
        embedding_id: Candidate id. Pass it as `voice_id` to audition the
            candidate.
        ready: Whether the candidate has finished generating.
        expires_at: Time the candidate is removed unless it is kept.
    """

    embedding_id: EmbeddingId
    ready: bool
    expires_at: IsoDateTime


@dataclass(frozen=True, kw_only=True)
class VoiceGenerationResponse(Response):
    embeddings: list[GeneratedEmbedding]


@dataclass(frozen=True, kw_only=True)
class GenerateConfig(Response):
    prompt: str
    language: LanguageCode


@dataclass(frozen=True, kw_only=True)
class LocalizeConfig(Response):
    src_voice: VoiceId | EmbeddingId
    src_language: LanguageCode
    target_language: LanguageCode
    accent: Accent
    gender: Gender | None = None


@dataclass(frozen=True, kw_only=True)
class EnhanceConfig(Response):
    src_voice: VoiceId | EmbeddingId
    src_language: LanguageCode


@dataclass(frozen=True, kw_only=True)
class VoiceEmbeddingResponse(Response):
    """A voice candidate and how it was made.

    Attributes:
        kind: `generate` for Voice Design, `edit_language` for Voice
            Localization, `enhance` for Voice Enhance.
    """

    embedding_id: EmbeddingId
    ready: bool
    prompt: str | None = None
    language: LanguageCode | None = None
    created_at: IsoDateTime | None = None
    expires_at: IsoDateTime | None = None
    kind: EmbeddingKind | None = None
    generate_config: GenerateConfig | None = None
    edit_language_config: LocalizeConfig | None = None
    enhance_config: EnhanceConfig | None = None


@dataclass(frozen=True, kw_only=True)
class ListVoiceEmbeddingsQuery(Request):
    """Query parameters of `GET /voice-generator/embeddings`."""

    embedding_id: EmbeddingId | Unset = UNSET
    skip: Offset | Unset = UNSET
    limit: Count | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class VoiceEmbeddingListResponse(Response):
    """The voice candidates of the organization.

    Attributes:
        embeddings: Matching candidates, newest first. An id the organization
            does not hold gives an empty list.
    """

    embeddings: list[VoiceEmbeddingResponse]


@dataclass(frozen=True, kw_only=True)
class VoiceFromEmbeddingCreate(Request):
    """Body of `POST /voices/from-embedding`.

    Attributes:
        voxium_embedding_id: Id of the candidate to keep.
    """

    voxium_embedding_id: EmbeddingId
    name: str
    description: str | None | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class VoiceFromEmbeddingResponse(Response):
    uid: VoiceId
    name: str
    description: str | None = None
    language: LanguageCode | None = None


@dataclass(frozen=True, kw_only=True)
class EnhanceRequest(Request):
    """Body of `POST /voice-generator/enhance`.

    Attributes:
        src_voice: The voice or candidate to enhance.
        n_samples: Number of candidates to produce.
    """

    src_voice: VoiceId | EmbeddingId
    n_samples: Count | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class AvailableAccentsResponse(Response):
    """The accents a voice can be localized to.

    Attributes:
        languages: Language code to the accents a localization may target. The
            first accent is the default.
    """

    languages: dict[LanguageCode, list[Accent]]


@dataclass(frozen=True, kw_only=True)
class LocalizeRequest(Request):
    """Body of `POST /voice-generator/localize`.

    Attributes:
        src_voice: The voice or candidate to localize.
        target_language: Language the candidates will speak.
        accent: One of the accents listed for `target_language`.
        n_samples: Number of candidates to produce.
    """

    src_voice: VoiceId | EmbeddingId
    target_language: LanguageCode
    accent: Accent | None | Unset = UNSET
    gender: Gender | None | Unset = UNSET
    n_samples: Count | Unset = UNSET


# -- Watermark ---------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class VerifyWatermarkBody(Request):
    """Multipart body of `POST /watermark`."""

    audio_file: AudioFile


@dataclass(frozen=True, kw_only=True)
class Segment(Response):
    start_s: Seconds
    end_s: Seconds


@dataclass(frozen=True, kw_only=True)
class VerifyResponse(Response):
    """Verdict of the watermark detector on a recording.

    Attributes:
        generated_by_gradium: Whether the fingerprint of Gradium's audio codec
            was found in the recording.
        segments: The spans where the fingerprint was found.
    """

    generated_by_gradium: bool
    confidence: Confidence
    duration_s: Seconds
    segments: list[Segment]


# -- One-shot speech-to-text -------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class PostSpeechToTextQuery(Request):
    """Query parameters of `POST /speech/asr`.

    Attributes:
        model: Speech-to-text model name.
        input_format: Overrides the audio format detected from the content
            type.
        json_config: JSON-encoded model settings, e.g. `{"language": "en"}`.
    """

    model: ModelName | Unset = UNSET
    input_format: AudioFormat | Unset = UNSET
    json_config: JsonEncoded | Unset = UNSET
