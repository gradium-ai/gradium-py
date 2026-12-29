"""The API client: one method per endpoint of the Gradium API.

Each method is named after its operation in the API reference, takes the
request dataclass of the endpoint and returns its response dataclass. Nothing
is checked before it is sent and nothing is retried: the server is the judge
of a request, and its refusal comes back as an `ApiError`.
"""

import asyncio
import contextlib
import dataclasses
import urllib.parse
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import AbstractAsyncContextManager
from typing import Any, TypeVar

import aiohttp
import multidict

from ..version import __version__
from . import s2s, schemas, stt, tts
from ._model import UNSET, Request, decode, encode
from .auth import CREDENTIAL_HEADERS, Auth
from .errors import ApiError
from .streams import HttpStream, WebSocketStream
from .types import (
    ApiSource,
    BaseUrl,
    ContentType,
    EmbeddingId,
    HeaderName,
    HeaderValue,
    PronunciationId,
    TempToken,
    UrlPath,
    VoiceId,
)

DEFAULT_BASE_URL = BaseUrl("https://api.gradium.ai/api/")
API_SOURCE = ApiSource(f"python-api-client/{__version__}")
_USER_AGENT = HeaderValue(f"gradium-py/{__version__}")
"""Value of the `User-Agent` header of every request."""

SPEECH_TTS_PATH = UrlPath("speech/tts")
SPEECH_ASR_PATH = UrlPath("speech/asr")
SPEECH_S2S_PATH = UrlPath("speech/s2s")

T = TypeVar("T")
RequestT = TypeVar("RequestT", bound=Request)
ResponseT = TypeVar("ResponseT")


def _text(value: Any) -> str:
    """A scalar as it is written in a query string or a form field."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _fields(request: Request) -> dict[str, Any]:
    """The fields of a request that are set, without recursing into them."""
    fields = {
        field.name: getattr(request, field.name)
        for field in dataclasses.fields(request)
        if field.name != "extra"
    }
    fields.update(request.extra)
    return {name: value for name, value in fields.items() if value is not UNSET}


def _query(request: Request | None) -> dict[str, str]:
    if request is None:
        return {}
    return {name: _text(value) for name, value in _fields(request).items()}


def _form(request: Request) -> aiohttp.FormData:
    form = aiohttp.FormData()
    for name, value in _fields(request).items():
        if isinstance(value, schemas.AudioFile):
            form.add_field(
                name,
                value.content,
                filename=None if value.filename is UNSET else value.filename,
                content_type=(
                    None if value.content_type is UNSET else value.content_type
                ),
            )
        else:
            form.add_field(name, _text(value))
    return form


def _segment(value: str) -> str:
    """A value as one path segment, so that an id can never change the route.

    Raises:
        ValueError: If the value is empty, `.` or `..`. A URL cannot carry
            these as a segment: they would address another endpoint.
    """
    if value in ("", ".", ".."):
        raise ValueError(f"{value!r} cannot be used as an id in a URL")
    return urllib.parse.quote(value, safe="")


def _websocket_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    scheme = {"http": "ws", "https": "wss"}.get(parts.scheme, parts.scheme)
    return urllib.parse.urlunsplit(parts._replace(scheme=scheme))


def _transport(ws: "aiohttp.ClientWebSocketResponse[Any]") -> Any:
    """The transport under a WebSocket, None if aiohttp does not show it."""
    connection = getattr(getattr(ws, "_response", None), "connection", None)
    return getattr(connection, "transport", None)


async def _release(transport: Any) -> None:
    """Drop the connection of a WebSocket that has been closed.

    aiohttp closes it in the background. Over TLS that takes a round trip,
    and an event loop that stops first (the end of `asyncio.run`) leaves the
    socket open until it is garbage collected. The WebSocket closing
    handshake is done at this point, so there is nothing left to say on the
    connection: cut it, and give the loop one turn to let go of the socket.
    """
    if transport is not None:
        transport.abort()
        await asyncio.sleep(0)


class GradiumApiClient:
    """Client of the Gradium HTTP and WebSocket API.

    Used as an async context manager, the client keeps one HTTP session for
    all its requests and closes it on exit. Used without, every call opens a
    session of its own and closes it when done.

    Example:
        >>> auth = ApiKeyAuth(ApiKey("gd_..."))
        >>> async with GradiumApiClient(auth=auth) as client:
        ...     credits = await client.get_credits()
        ...     async with client.stream_text_to_speech() as stream:
        ...         await stream.send(tts.SetupRequest(voice_id=VoiceId("...")))
        ...         await stream.send(tts.TextRequest(text="Hello"))
        ...         await stream.send(tts.EndOfStreamRequest())
        ...         async for message in stream:
        ...             ...
    """

    def __init__(
        self,
        *,
        auth: Auth | None = None,
        base_url: BaseUrl = DEFAULT_BASE_URL,
        headers: Mapping[HeaderName, HeaderValue] | None = None,
        session: aiohttp.ClientSession | None = None,
        source: ApiSource = API_SOURCE,
    ) -> None:
        """
        Args:
            auth: The credentials, asked for headers before every request:
                `ApiKeyAuth`, `AccessTokenAuth`, `HeaderAuth` or
                `gradium.WorkloadIdentity`. None to send none, e.g. when
                connecting with a temporary token.
            base_url: URL the endpoint paths are resolved against.
            headers: Additional headers for every request, but credentials.
                They replace the ones the client sets, whatever the case of
                their name.
            session: HTTP session to use. The client never closes it.
            source: Value of the `x-api-source` header.

        Raises:
            ValueError: If `headers` holds `Authorization` or `x-api-key`:
                credentials go in `auth`.
        """
        credentials = sorted(
            name for name in headers or {} if name.lower() in CREDENTIAL_HEADERS
        )
        if credentials:
            raise ValueError(
                f"{', '.join(credentials)} in `headers`: pass credentials as "
                "`auth`, e.g. `HeaderAuth`"
            )
        self._base_url = base_url if base_url.endswith("/") else f"{base_url}/"
        self._headers: multidict.CIMultiDict[str] = multidict.CIMultiDict(
            {"User-Agent": _USER_AGENT, "x-api-source": source}
        )
        self._headers.update((headers or {}).items())
        self._session = session
        self._owns_session = False
        self._auth = auth

    # -- Lifecycle -----------------------------------------------------------

    async def __aenter__(self) -> "GradiumApiClient":
        if self._session is None:
            self._session = aiohttp.ClientSession()
            self._owns_session = True
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.close()

    async def close(self) -> None:
        """Close the session the client opened, if any."""
        if self._owns_session and self._session is not None:
            session, self._session = self._session, None
            self._owns_session = False
            await session.close()

    @property
    def base_url(self) -> BaseUrl:
        return BaseUrl(self._base_url)

    # -- Transport -----------------------------------------------------------

    def _url(self, path: UrlPath) -> str:
        return urllib.parse.urljoin(self._base_url, path)

    @contextlib.asynccontextmanager
    async def _use_session(self) -> AsyncGenerator[aiohttp.ClientSession, None]:
        if self._session is not None:
            yield self._session
        else:
            async with aiohttp.ClientSession() as session:
                yield session

    async def _request_headers(
        self, headers: Mapping[str, str] | None = None, *, authenticate: bool
    ) -> multidict.CIMultiDict[str]:
        merged = self._headers.copy()
        if authenticate and self._auth is not None:
            merged.update((await self._auth.headers(self)).items())
        merged.update((headers or {}).items())
        return merged

    @contextlib.asynccontextmanager
    async def _send(
        self,
        method: str,
        path: UrlPath,
        *,
        query: Request | None = None,
        json: Any = UNSET,
        data: Any = None,
        headers: Mapping[str, str] | None = None,
        authenticate: bool = True,
    ) -> AsyncGenerator[aiohttp.ClientResponse, None]:
        """Send a request and hand over its response once it is accepted.

        Args:
            authenticate: False to send none of the client's credentials.

        Raises:
            ApiError: If the status is 4xx or 5xx.
        """
        request_headers = await self._request_headers(
            headers, authenticate=authenticate
        )
        async with (
            self._use_session() as session,
            session.request(
                method,
                self._url(path),
                params=_query(query),
                json=None if json is UNSET else json,
                data=data,
                headers=request_headers,
            ) as response,
        ):
            if response.status >= 400:
                raise ApiError(response, await response.text(errors="replace"))
            yield response

    async def _call(
        self,
        response_type: type[T],
        method: str,
        path: UrlPath,
        *,
        query: Request | None = None,
        body: Request | None = None,
        form: Request | None = None,
        authenticate: bool = True,
    ) -> T:
        """Send a request and decode its JSON response."""
        async with self._send(
            method,
            path,
            query=query,
            json=UNSET if body is None else encode(body),
            data=None if form is None else _form(form),
            authenticate=authenticate,
        ) as response:
            return decode(response_type, await response.json(content_type=None))

    async def _call_no_content(self, method: str, path: UrlPath) -> None:
        async with self._send(method, path) as response:
            await response.read()

    @contextlib.asynccontextmanager
    async def _connect(
        self,
        path: UrlPath,
        decode_response: Callable[[Any], ResponseT],
        token: TempToken | None,
    ) -> AsyncGenerator[WebSocketStream[Any, ResponseT], None]:
        headers = await self._request_headers(authenticate=token is None)
        async with self._use_session() as session:
            ws = await session.ws_connect(
                _websocket_url(self._url(path)),
                params={} if token is None else {"token": token},
                headers=headers,
            )
            transport = _transport(ws)
            try:
                yield WebSocketStream(ws, decode_response)
            finally:
                await ws.close()
                await _release(transport)

    # -- Voices --------------------------------------------------------------

    async def create_voice(
        self, body: schemas.CreateVoiceBody
    ) -> schemas.VoiceCreateResponse:
        """`POST /voices/`: clone a voice from an audio sample."""
        return await self._call(
            schemas.VoiceCreateResponse, "POST", UrlPath("voices/"), form=body
        )

    async def get_voices(
        self, query: schemas.GetVoicesQuery | None = None
    ) -> list[schemas.APIVoiceResponse]:
        """`GET /voices/`: list the voices of the organization."""
        async with self._send(
            "GET", UrlPath("voices/"), query=query
        ) as response:
            payload = await response.json(content_type=None)
        return [decode(schemas.APIVoiceResponse, item) for item in payload]

    async def get_voice(self, voice_uid: VoiceId) -> schemas.APIVoiceResponse:
        """`GET /voices/{voice_uid}`."""
        return await self._call(
            schemas.APIVoiceResponse,
            "GET",
            UrlPath(f"voices/{_segment(voice_uid)}"),
        )

    async def update_voice(
        self, voice_uid: VoiceId, body: schemas.VoiceUpdate
    ) -> schemas.APIVoiceResponse:
        """`PUT /voices/{voice_uid}`."""
        return await self._call(
            schemas.APIVoiceResponse,
            "PUT",
            UrlPath(f"voices/{_segment(voice_uid)}"),
            body=body,
        )

    async def delete_voice(self, voice_uid: VoiceId) -> None:
        """`DELETE /voices/{voice_uid}`."""
        await self._call_no_content(
            "DELETE", UrlPath(f"voices/{_segment(voice_uid)}")
        )

    async def match_voices(
        self, body: schemas.MatchVoicesBody
    ) -> schemas.MatchResponse:
        """`POST /voices/match`: the voices closest to a recording."""
        return await self._call(
            schemas.MatchResponse, "POST", UrlPath("voices/match"), form=body
        )

    async def similar_voices(
        self, voice_uid: VoiceId, query: schemas.SimilarVoicesQuery
    ) -> schemas.MatchResponse:
        """`GET /voices/{voice_uid}/similar`: the voices closest to a voice."""
        return await self._call(
            schemas.MatchResponse,
            "GET",
            UrlPath(f"voices/{_segment(voice_uid)}/similar"),
            query=query,
        )

    # -- Pronunciations ------------------------------------------------------

    async def create_pronunciation_dictionary(
        self, body: schemas.PronunciationDictionaryCreate
    ) -> schemas.PronunciationDictionaryResponse:
        """`POST /pronunciations/`."""
        return await self._call(
            schemas.PronunciationDictionaryResponse,
            "POST",
            UrlPath("pronunciations/"),
            body=body,
        )

    async def list_pronunciation_dictionaries(
        self, query: schemas.ListPronunciationDictionariesQuery | None = None
    ) -> schemas.PronunciationDictionaryListResponse:
        """`GET /pronunciations/`."""
        return await self._call(
            schemas.PronunciationDictionaryListResponse,
            "GET",
            UrlPath("pronunciations/"),
            query=query,
        )

    async def get_pronunciation_dictionary(
        self, uid: PronunciationId
    ) -> schemas.PronunciationDictionaryResponse:
        """`GET /pronunciations/{uid}`."""
        return await self._call(
            schemas.PronunciationDictionaryResponse,
            "GET",
            UrlPath(f"pronunciations/{_segment(uid)}"),
        )

    async def update_pronunciation_dictionary(
        self, uid: PronunciationId, body: schemas.PronunciationDictionaryUpdate
    ) -> schemas.PronunciationDictionaryResponse:
        """`PUT /pronunciations/{uid}`."""
        return await self._call(
            schemas.PronunciationDictionaryResponse,
            "PUT",
            UrlPath(f"pronunciations/{_segment(uid)}"),
            body=body,
        )

    async def delete_pronunciation_dictionary(
        self, uid: PronunciationId
    ) -> None:
        """`DELETE /pronunciations/{uid}`."""
        await self._call_no_content(
            "DELETE", UrlPath(f"pronunciations/{_segment(uid)}")
        )

    # -- Usage and API keys --------------------------------------------------

    async def get_credits(self) -> schemas.CreditsSummary:
        """`GET /usages/credits`: the credit balance of the organization."""
        return await self._call(
            schemas.CreditsSummary, "GET", UrlPath("usages/credits")
        )

    async def get_usage_summary(
        self, query: schemas.GetUsageSummaryQuery | None = None
    ) -> schemas.UsageSummary:
        """`GET /usages/summary`: the usage of the calling API key.

        This endpoint is not part of the published API reference.
        """
        return await self._call(
            schemas.UsageSummary, "GET", UrlPath("usages/summary"), query=query
        )

    async def generate_temp_token(self) -> schemas.TempTokenResponse:
        """`GET /api-keys/token`: swap the API key for a short-lived token.

        The token authenticates one WebSocket connection, passed as the
        `token` argument of a `stream_...` method. It lets a browser or
        mobile client connect without ever holding the API key.
        """
        return await self._call(
            schemas.TempTokenResponse, "GET", UrlPath("api-keys/token")
        )

    async def exchange_token(
        self, body: schemas.TokenExchangeBody
    ) -> schemas.TokenExchangeResponse:
        """`POST /oauth/token`: swap a workload's identity token for an
        access token (workload identity federation).

        The request carries none of the client's credentials: the identity
        token is the only proof of who is asking. `gradium.WorkloadIdentity`
        calls this and renews the token before it expires.

        This endpoint is not part of the published API reference yet.

        Raises:
            ApiError: With status 400 and `detail` `invalid_grant` if the
                identity token is refused, 429 or 503 when the server asks
                to try again later (see the `Retry-After` header).
        """
        return await self._call(
            schemas.TokenExchangeResponse,
            "POST",
            UrlPath("oauth/token"),
            form=body,
            authenticate=False,
        )

    # -- Text-to-speech ------------------------------------------------------

    def stream_text_to_speech(
        self,
        *,
        token: TempToken | None = None,
        path: UrlPath = SPEECH_TTS_PATH,
    ) -> AbstractAsyncContextManager[
        WebSocketStream[tts.Request, tts.Response]
    ]:
        """`GET /speech/tts`: open the text-to-speech WebSocket.

        Args:
            token: Temporary token to authenticate the connection with.
            path: Path of the endpoint, for deployments that serve it
                elsewhere.
        """
        return self._connect(path, tts.decode_response, token)

    @contextlib.asynccontextmanager
    async def post_text_to_speech(
        self, body: tts.PostRequest, *, path: UrlPath = SPEECH_TTS_PATH
    ) -> AsyncGenerator[HttpStream[tts.Response], None]:
        """`POST /speech/tts`: synthesize a text in one request.

        The body of the response is the raw audio when `only_audio` is set
        (read it with `iter_bytes`), a stream of messages otherwise (read
        them with `iter_messages`).
        """
        async with self._send("POST", path, json=encode(body)) as response:
            yield HttpStream(response, tts.decode_response)

    # -- Speech-to-text ------------------------------------------------------

    def stream_speech_to_text(
        self,
        *,
        token: TempToken | None = None,
        path: UrlPath = SPEECH_ASR_PATH,
    ) -> AbstractAsyncContextManager[
        WebSocketStream[stt.Request, stt.Response]
    ]:
        """`GET /speech/asr`: open the speech-to-text WebSocket.

        Args:
            token: Temporary token to authenticate the connection with.
            path: Path of the endpoint, for deployments that serve it
                elsewhere.
        """
        return self._connect(path, stt.decode_response, token)

    @contextlib.asynccontextmanager
    async def post_speech_to_text(
        self,
        audio: bytes,
        query: schemas.PostSpeechToTextQuery | None = None,
        *,
        content_type: ContentType | None = None,
        path: UrlPath = SPEECH_ASR_PATH,
    ) -> AsyncGenerator[HttpStream[stt.Response], None]:
        """`POST /speech/asr`: transcribe a whole recording in one request.

        Args:
            audio: The recording.
            query: Model and settings.
            content_type: MIME type of `audio`, from which the server picks
                the input format unless the query sets one.
        """
        headers = {} if content_type is None else {"Content-Type": content_type}
        async with self._send(
            "POST", path, query=query, data=audio, headers=headers
        ) as response:
            yield HttpStream(response, stt.decode_response)

    # -- Speech-to-speech ----------------------------------------------------

    def stream_speech_to_speech(
        self,
        *,
        token: TempToken | None = None,
        path: UrlPath = SPEECH_S2S_PATH,
    ) -> AbstractAsyncContextManager[
        WebSocketStream[s2s.Request, s2s.Response]
    ]:
        """`GET /speech/s2s`: open the speech-to-speech WebSocket.

        Args:
            token: Temporary token to authenticate the connection with.
            path: Path of the endpoint, for deployments that serve it
                elsewhere.
        """
        return self._connect(path, s2s.decode_response, token)

    # -- Voice design, enhancement and localization --------------------------

    async def generate_voice(
        self, body: schemas.VoiceGenerationRequest
    ) -> schemas.VoiceGenerationResponse:
        """`POST /voice-generator/generate`: voice candidates from a prompt."""
        return await self._call(
            schemas.VoiceGenerationResponse,
            "POST",
            UrlPath("voice-generator/generate"),
            body=body,
        )

    async def list_voice_embeddings(
        self, query: schemas.ListVoiceEmbeddingsQuery | None = None
    ) -> schemas.VoiceEmbeddingListResponse:
        """`GET /voice-generator/embeddings`: the voice candidates."""
        return await self._call(
            schemas.VoiceEmbeddingListResponse,
            "GET",
            UrlPath("voice-generator/embeddings"),
            query=query,
        )

    async def delete_voice_embedding(self, embedding_id: EmbeddingId) -> None:
        """`DELETE /voice-generator/embeddings/{embedding_id}`."""
        await self._call_no_content(
            "DELETE",
            UrlPath(f"voice-generator/embeddings/{_segment(embedding_id)}"),
        )

    async def create_voice_from_embedding(
        self, body: schemas.VoiceFromEmbeddingCreate
    ) -> schemas.VoiceFromEmbeddingResponse:
        """`POST /voices/from-embedding`: keep a candidate as a voice."""
        return await self._call(
            schemas.VoiceFromEmbeddingResponse,
            "POST",
            UrlPath("voices/from-embedding"),
            body=body,
        )

    async def enhance_voice(
        self, body: schemas.EnhanceRequest
    ) -> schemas.VoiceGenerationResponse:
        """`POST /voice-generator/enhance`: enhanced candidates of a voice."""
        return await self._call(
            schemas.VoiceGenerationResponse,
            "POST",
            UrlPath("voice-generator/enhance"),
            body=body,
        )

    async def list_available_accents(self) -> schemas.AvailableAccentsResponse:
        """`GET /voice-generator/available-accents`."""
        return await self._call(
            schemas.AvailableAccentsResponse,
            "GET",
            UrlPath("voice-generator/available-accents"),
        )

    async def localize_voice(
        self, body: schemas.LocalizeRequest
    ) -> schemas.VoiceGenerationResponse:
        """`POST /voice-generator/localize`: candidates of a voice in
        another language or accent."""
        return await self._call(
            schemas.VoiceGenerationResponse,
            "POST",
            UrlPath("voice-generator/localize"),
            body=body,
        )

    # -- Watermark -----------------------------------------------------------

    async def verify_watermark(
        self, body: schemas.VerifyWatermarkBody
    ) -> schemas.VerifyResponse:
        """`POST /watermark`: whether a recording was generated by Gradium."""
        return await self._call(
            schemas.VerifyResponse, "POST", UrlPath("watermark"), form=body
        )
