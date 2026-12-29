"""The high level client of the Gradium API."""

import asyncio
import os
import pathlib
import time
from collections.abc import Mapping, Sequence

import aiohttp

from . import speech
from ._exchange import Exchange
from .api import (
    UNSET,
    GradiumApiClient,
    Unset,
    s2s,
    schemas,
    stt,
    tts,
)
from .api.client import (
    DEFAULT_BASE_URL,
    SPEECH_ASR_PATH,
    SPEECH_S2S_PATH,
    SPEECH_TTS_PATH,
)
from .api.types import (
    Accent,
    ApiKey,
    ApiSource,
    AudioFormat,
    BaseUrl,
    ContentType,
    Count,
    EmbeddingId,
    Filename,
    Gender,
    HeaderName,
    HeaderValue,
    JsonConfig,
    LanguageCode,
    ModelName,
    Offset,
    PronunciationId,
    Seconds,
    UrlPath,
    VoiceId,
)
from .realtime import S2SRealtime, STTRealtime, TTSRealtime
from .speech import (
    AudioStreamInput,
    S2SResult,
    S2SSetup,
    S2SStream,
    STTResult,
    STTSetup,
    STTStream,
    TextInput,
    TTSResult,
    TTSSetup,
    TTSStream,
)
from .version import __version__

API_KEY_ENV = "GRADIUM_API_KEY"
ACCESS_TOKEN_ENV = "GRADIUM_ACCESS_TOKEN"
SOURCE = ApiSource(f"python-client/{__version__}")

CREDENTIAL_HEADERS = ("authorization", "x-api-key")
"""Headers that authenticate a request, in lower case."""


def normalize_base_url(base_url: BaseUrl) -> BaseUrl:
    """Complete a base URL given without a scheme or a trailing slash.

    A bare host gets `https://`, or `http://` when it is `localhost` or a
    loopback address.
    """
    url = base_url if base_url.endswith("/") else f"{base_url}/"
    if "://" not in url:
        url = f"{'http' if _is_local(url) else 'https'}://{url}"
    return BaseUrl(url)


def _is_local(url: str) -> bool:
    """Whether a URL without a scheme names this machine.

    The host is compared whole: `localize.example.com` is not local, and
    must not have its API key sent in clear.
    """
    authority = url.split("/", 1)[0]
    if authority.startswith("["):
        host = authority[1:].split("]", 1)[0]
    else:
        host = authority.split(":", 1)[0]
    return (
        host in ("localhost", "::1")
        or host.endswith(".localhost")
        or host.startswith("127.")
    )


async def _audio_file(
    path: "str | os.PathLike[str]", input_format: AudioFormat | None = None
) -> schemas.AudioFile:
    """Read an audio file for upload, typed after its extension."""
    path = pathlib.Path(path)
    content = await asyncio.to_thread(path.read_bytes)
    extension = input_format or path.suffix.lstrip(".")
    return schemas.AudioFile(
        content=content,
        filename=Filename(path.name),
        content_type=ContentType(f"audio/{extension}") if extension else UNSET,
    )


class GradiumClient:
    """Client of the Gradium API: speech, voices and usage.

    The client can be used as is, in which case every call opens its own
    connection, or as an async context manager to share one HTTP session
    between calls:

        >>> client = GradiumClient(api_key=ApiKey("gd_..."))
        >>> result = await client.tts(
        ...     TTSSetup(voice_id=VoiceId("YTpq7expH9539ERJ")), "Hello!"
        ... )
        >>> async with GradiumClient() as client:
        ...     voices = await client.voice_list()

    Every endpoint of the API, including the ones this class does not wrap,
    is available through `api`.

    Attributes:
        api: The `GradiumApiClient` the client is built on.
    """

    def __init__(
        self,
        *,
        base_url: BaseUrl = DEFAULT_BASE_URL,
        api_key: ApiKey | None = None,
        tts_route: UrlPath = SPEECH_TTS_PATH,
        stt_route: UrlPath = SPEECH_ASR_PATH,
        s2s_route: UrlPath = SPEECH_S2S_PATH,
        headers: Mapping[HeaderName, HeaderValue] | None = None,
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        """
        Args:
            base_url: Base URL of the API. The scheme may be left out.
            api_key: API key. Read from the `GRADIUM_API_KEY` environment
                variable when not given, unless `headers` already carries
                credentials. Without a key there either, the short-lived
                access token in `GRADIUM_ACCESS_TOKEN` is used. It is read
                once: create a new client when it expires.
            tts_route: Path of the text-to-speech WebSocket.
            stt_route: Path of the speech-to-text WebSocket.
            s2s_route: Path of the speech-to-speech WebSocket.
            headers: Additional headers for every request, e.g. the
                `Authorization` header of a self-hosted deployment. With an
                `Authorization` or `x-api-key` header the environment is not
                searched for credentials: a deployment that authenticates its
                own way must not be sent the Gradium ones.
            session: HTTP session to use. The client never closes it.

        Raises:
            ValueError: If there is no API key, no access token and no
                `headers` to authenticate with instead.
        """
        own_credentials = any(
            name.lower() in CREDENTIAL_HEADERS for name in headers or {}
        )
        if api_key is None and not own_credentials:
            if API_KEY_ENV in os.environ:
                api_key = ApiKey(os.environ[API_KEY_ENV])
            elif ACCESS_TOKEN_ENV in os.environ:
                token = os.environ[ACCESS_TOKEN_ENV]
                headers = {
                    **(headers or {}),
                    HeaderName("Authorization"): HeaderValue(f"Bearer {token}"),
                }
            else:
                raise ValueError(
                    f"missing API key: pass `api_key` or set {API_KEY_ENV} "
                    f"(or {ACCESS_TOKEN_ENV})"
                )
        self.api = GradiumApiClient(
            api_key=api_key,
            base_url=normalize_base_url(base_url),
            headers=headers,
            session=session,
            source=SOURCE,
        )
        self._tts_route = tts_route
        self._stt_route = stt_route
        self._s2s_route = s2s_route

    async def __aenter__(self) -> "GradiumClient":
        await self.api.__aenter__()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.close()

    async def close(self) -> None:
        """Close the HTTP session the client opened, if any."""
        await self.api.close()

    # -- Text-to-speech ------------------------------------------------------

    async def tts_stream(self, setup: TTSSetup, text: TextInput) -> TTSStream:
        """Start a text-to-speech request and stream its audio.

        Returns once the server has accepted the setup. The text is sent in
        the background while the audio is read.

        Args:
            setup: Voice, model and output format.
            text: The text to synthesize: a string, or an iterable (possibly
                async) of pieces, e.g. the output of a language model. Cut
                pieces on whitespace, the server joins them with a space.

        Example:
            >>> setup = TTSSetup(
            ...     voice_id=VoiceId("YTpq7expH9539ERJ"),
            ...     output_format=AudioFormat("pcm"),
            ... )
            >>> stream = await client.tts_stream(setup, "Hello world")
            >>> async for chunk in stream.iter_bytes():
            ...     play(chunk)

        Raises:
            ServerError: If the server refuses the setup.
            aiohttp.ClientError: If the connection fails.
        """
        exchange = await Exchange.start(
            self.api.stream_text_to_speech(path=self._tts_route),
            speech.tts_requests(setup, text),
        )
        ready = await exchange.ready(tts.ReadyResponse)
        return TTSStream(exchange, ready, setup)

    async def tts(self, setup: TTSSetup, text: TextInput) -> TTSResult:
        """Synthesize a text and return the whole audio.

        Args:
            setup: Voice, model and output format.
            text: The text to synthesize, as for `tts_stream`.

        Example:
            >>> result = await client.tts(
            ...     TTSSetup(voice_id=VoiceId("YTpq7expH9539ERJ")),
            ...     "Hello world",
            ... )
            >>> pathlib.Path("hello.wav").write_bytes(result.raw_data)

        Raises:
            ServerError: If the server refuses or fails the request.
            aiohttp.ClientError: If the connection fails.
        """
        async with await self.tts_stream(setup, text) as stream:
            return await speech.collect_tts(stream)

    def tts_realtime(
        self,
        setup: TTSSetup | None = None,
        *,
        send_setup_on_start: bool = True,
        wait_for_ready_on_start: bool = False,
    ) -> TTSRealtime:
        """Open a text-to-speech connection driven message by message.

        Args:
            setup: The setup sent on entry. Defaults to an empty setup.
            send_setup_on_start: Whether to send the setup on entry. Turn it
                off to send one setup per request on a multiplexed
                connection.
            wait_for_ready_on_start: Whether to wait for the server to accept
                the setup before entering the block.
        """
        return TTSRealtime(
            lambda: self.api.stream_text_to_speech(path=self._tts_route),
            setup or TTSSetup(),
            send_setup_on_start=send_setup_on_start,
            wait_for_ready_on_start=wait_for_ready_on_start,
        )

    # -- Speech-to-text ------------------------------------------------------

    async def stt_stream(
        self, setup: STTSetup, audio: AudioStreamInput
    ) -> STTStream:
        """Start a speech-to-text request and stream its transcript.

        Returns once the server has accepted the setup. The audio is sent in
        the background while the transcript is read.

        Args:
            setup: Model, input format and settings such as the language.
            audio: The audio to transcribe: a whole recording (bytes in the
                input format, or an array of PCM samples), or an iterable
                (possibly async) of chunks, e.g. from a microphone.

        Example:
            >>> setup = STTSetup(
            ...     input_format=AudioFormat("pcm"),
            ...     json_config={"language": "en"},
            ... )
            >>> stream = await client.stt_stream(setup, microphone())
            >>> async for piece in stream.iter_text():
            ...     print(piece.text)

        Raises:
            ServerError: If the server refuses the setup.
            aiohttp.ClientError: If the connection fails.
        """
        exchange = await Exchange.start(
            self.api.stream_speech_to_text(path=self._stt_route),
            speech.audio_requests(setup, audio),
        )
        ready = await exchange.ready(stt.ReadyResponse)
        return STTStream(exchange, ready, setup)

    async def stt(self, setup: STTSetup, audio: AudioStreamInput) -> STTResult:
        """Transcribe audio and return the whole transcript.

        Args:
            setup: Model, input format and settings such as the language.
            audio: The audio to transcribe, as for `stt_stream`.

        Example:
            >>> setup = STTSetup(
            ...     input_format=AudioFormat("wav"),
            ...     json_config={"language": "en"},
            ... )
            >>> result = await client.stt(
            ...     setup, pathlib.Path("speech.wav").read_bytes()
            ... )
            >>> print(result.text)

        Raises:
            ServerError: If the server refuses or fails the request.
            aiohttp.ClientError: If the connection fails.
        """
        async with await self.stt_stream(setup, audio) as stream:
            return await speech.collect_stt(stream)

    def stt_realtime(
        self,
        setup: STTSetup | None = None,
        *,
        send_setup_on_start: bool = True,
        wait_for_ready_on_start: bool = False,
    ) -> STTRealtime:
        """Open a speech-to-text connection driven message by message.

        Args:
            setup: The setup sent on entry. Defaults to an empty setup.
            send_setup_on_start: Whether to send the setup on entry.
            wait_for_ready_on_start: Whether to wait for the server to accept
                the setup before entering the block.
        """
        return STTRealtime(
            lambda: self.api.stream_speech_to_text(path=self._stt_route),
            setup or STTSetup(),
            send_setup_on_start=send_setup_on_start,
            wait_for_ready_on_start=wait_for_ready_on_start,
        )

    # -- Speech-to-speech ----------------------------------------------------

    async def s2s_stream(
        self, setup: S2SSetup, audio: AudioStreamInput
    ) -> S2SStream:
        """Start a speech-to-speech request and stream its output.

        Returns once the server has accepted the setup. The audio is sent in
        the background while the output audio and its text are read.

        Args:
            setup: Models, formats, voice and settings such as the target
                language.
            audio: The input audio, as for `stt_stream`.

        Raises:
            ServerError: If the server refuses the setup.
            aiohttp.ClientError: If the connection fails.
        """
        exchange = await Exchange.start(
            self.api.stream_speech_to_speech(path=self._s2s_route),
            speech.audio_requests(setup, audio),
        )
        ready = await exchange.ready(s2s.ReadyResponse)
        return S2SStream(exchange, ready, setup)

    async def s2s(self, setup: S2SSetup, audio: AudioStreamInput) -> S2SResult:
        """Convert speech to speech and return the whole output.

        Args:
            setup: Models, formats, voice and settings such as the target
                language.
            audio: The input audio, as for `stt_stream`.

        Raises:
            ServerError: If the server refuses or fails the request.
            aiohttp.ClientError: If the connection fails.
        """
        async with await self.s2s_stream(setup, audio) as stream:
            return await speech.collect_s2s(stream)

    def s2s_realtime(
        self,
        setup: S2SSetup | None = None,
        *,
        send_setup_on_start: bool = True,
        wait_for_ready_on_start: bool = False,
    ) -> S2SRealtime:
        """Open a speech-to-speech connection driven message by message.

        Args:
            setup: The setup sent on entry. Defaults to an empty setup.
            send_setup_on_start: Whether to send the setup on entry.
            wait_for_ready_on_start: Whether to wait for the server to accept
                the setup before entering the block.
        """
        return S2SRealtime(
            lambda: self.api.stream_speech_to_speech(path=self._s2s_route),
            setup or S2SSetup(),
            send_setup_on_start=send_setup_on_start,
            wait_for_ready_on_start=wait_for_ready_on_start,
        )

    # -- Usage ---------------------------------------------------------------

    async def credits(self) -> schemas.CreditsSummary:
        """The credit balance of the organization.

        Raises:
            ApiError: If the server refuses the request.
        """
        return await self.api.get_credits()

    async def usage_summary(self) -> schemas.UsageSummary:
        """The usage of the API key: sessions, audio, text and credits.

        Raises:
            ApiError: If the server refuses the request.
        """
        return await self.api.get_usage_summary()

    # -- Voices --------------------------------------------------------------

    async def voice_create(
        self,
        audio_file: "str | os.PathLike[str]",
        *,
        language: LanguageCode,
        name: str | None = None,
        description: "str | Unset" = UNSET,
        start_s: "Seconds | Unset" = UNSET,
        input_format: AudioFormat | None = None,
        enhance: "bool | Unset" = UNSET,
    ) -> schemas.VoiceCreateResponse:
        """Clone a voice from an audio file.

        Args:
            audio_file: Path of the audio sample.
            language: Language spoken in the sample.
            name: Name of the voice. Defaults to the name of the file.
            description: Description of the voice.
            start_s: Where the sample starts in the file, to skip a silence.
            input_format: Audio format. The server infers it from the file
                extension when not given.
            enhance: Whether the server enhances the clone.

        Returns:
            The id of the new voice, in `uid`.

        Raises:
            OSError: If the file cannot be read.
            ApiError: If the server refuses the request.
        """
        path = pathlib.Path(audio_file)
        return await self.api.create_voice(
            schemas.CreateVoiceBody(
                audio_file=await _audio_file(path, input_format),
                name=path.name if name is None else name,
                language=language,
                input_format=UNSET if input_format is None else input_format,
                description=description,
                start_s=start_s,
                enhance=enhance,
            )
        )

    async def voice_get(self, voice_uid: VoiceId) -> schemas.APIVoiceResponse:
        """A voice, by id.

        Raises:
            ApiError: If the server refuses the request, e.g. a 404 for an
                unknown voice.
        """
        return await self.api.get_voice(voice_uid)

    async def voice_list(
        self,
        *,
        include_catalog: bool = False,
        skip: "Offset | Unset" = UNSET,
        limit: "Count | Unset" = Count(0),  # noqa: B008
    ) -> list[schemas.APIVoiceResponse]:
        """The voices of the organization.

        Args:
            include_catalog: Whether to list the voices of the Gradium
                catalog as well as the custom ones.
            skip: Number of voices to skip.
            limit: Maximum number of voices to return. 0, the default, asks
                for all of them.

        Raises:
            ApiError: If the server refuses the request.
        """
        return await self.api.get_voices(
            schemas.GetVoicesQuery(
                skip=skip, limit=limit, include_catalog=include_catalog
            )
        )

    async def voice_update(
        self,
        voice_uid: VoiceId,
        *,
        name: "str | None | Unset" = UNSET,
        description: "str | None | Unset" = UNSET,
        start_s: "Seconds | None | Unset" = UNSET,
        language: "LanguageCode | None | Unset" = UNSET,
    ) -> schemas.APIVoiceResponse:
        """Change the properties of a custom voice.

        Only the properties that are passed are sent.

        Raises:
            ApiError: If the server refuses the request.
        """
        return await self.api.update_voice(
            voice_uid,
            schemas.VoiceUpdate(
                name=name,
                description=description,
                start_s=start_s,
                language=language,
            ),
        )

    async def voice_delete(self, voice_uid: VoiceId) -> None:
        """Delete a custom voice. This cannot be undone.

        Raises:
            ApiError: If the server refuses the request.
        """
        await self.api.delete_voice(voice_uid)

    async def voice_match(
        self,
        audio_file: "str | os.PathLike[str]",
        *,
        language: LanguageCode,
        top_k: "Count | Unset" = UNSET,
    ) -> list[schemas.VoiceMatch]:
        """The voices that sound closest to a recording, closest first.

        Args:
            audio_file: Path of a recording of one person speaking.
            language: Only voices of this language are returned.
            top_k: How many voices to return, at most.

        Raises:
            OSError: If the file cannot be read.
            ApiError: If the server refuses the request.
        """
        response = await self.api.match_voices(
            schemas.MatchVoicesBody(
                audio_file=await _audio_file(audio_file),
                language=language,
                top_k=top_k,
            )
        )
        return response.matches

    async def voice_similar(
        self,
        voice_uid: VoiceId,
        *,
        language: LanguageCode,
        top_k: "Count | Unset" = UNSET,
    ) -> list[schemas.VoiceMatch]:
        """The voices that sound closest to a voice, closest first.

        Raises:
            ApiError: If the server refuses the request.
        """
        response = await self.api.similar_voices(
            voice_uid,
            schemas.SimilarVoicesQuery(language=language, top_k=top_k),
        )
        return response.matches

    # -- Voice design, enhancement and localization --------------------------

    async def voice_generate(
        self,
        prompt: str,
        *,
        language: LanguageCode,
        n_samples: "Count | Unset" = UNSET,
    ) -> list[schemas.GeneratedEmbedding]:
        """Design voice candidates from a text description.

        This is the first step of the voice designer. Each candidate is
        computed in the background: wait for it with `voice_embedding_wait`,
        listen to it with `voice_tts`, and keep it with
        `voice_from_embedding`. Candidates expire unless kept. Generation is
        billed per candidate.

        Example:
            >>> drafts = await client.voice_generate(
            ...     "A deep, warm male voice with a slight British accent",
            ...     language=LanguageCode("en"),
            ...     n_samples=Count(3),
            ... )
            >>> ids = [draft.embedding_id for draft in drafts]
            >>> await client.voice_embedding_wait(ids)
            >>> preview = await client.voice_tts(ids[0], "Hello!")
            >>> voice = await client.voice_from_embedding(
            ...     ids[0], name="Storyteller"
            ... )

        Raises:
            ApiError: If the server refuses the request, e.g. a 402 when the
                credits run short.
        """
        response = await self.api.generate_voice(
            schemas.VoiceGenerationRequest(
                prompt=prompt, language=language, n_samples=n_samples
            )
        )
        return response.embeddings

    async def voice_enhance(
        self,
        src_voice: VoiceId | EmbeddingId,
        *,
        n_samples: "Count | Unset" = UNSET,
    ) -> list[schemas.GeneratedEmbedding]:
        """Make enhanced candidates of a voice.

        The candidates are handled like the ones of `voice_generate`.

        Raises:
            ApiError: If the server refuses the request.
        """
        response = await self.api.enhance_voice(
            schemas.EnhanceRequest(src_voice=src_voice, n_samples=n_samples)
        )
        return response.embeddings

    async def voice_localize(
        self,
        src_voice: VoiceId | EmbeddingId,
        *,
        target_language: LanguageCode,
        accent: "Accent | None | Unset" = UNSET,
        gender: "Gender | None | Unset" = UNSET,
        n_samples: "Count | Unset" = UNSET,
    ) -> list[schemas.GeneratedEmbedding]:
        """Make candidates of a voice in another language or accent.

        The candidates are handled like the ones of `voice_generate`.

        Args:
            src_voice: The voice or candidate to localize.
            target_language: Language the candidates will speak.
            accent: One of the accents `voice_accents` lists for the
                language.
            gender: Gender to state in the localization.
            n_samples: Number of candidates to make.

        Raises:
            ApiError: If the server refuses the request.
        """
        response = await self.api.localize_voice(
            schemas.LocalizeRequest(
                src_voice=src_voice,
                target_language=target_language,
                accent=accent,
                gender=gender,
                n_samples=n_samples,
            )
        )
        return response.embeddings

    async def voice_accents(self) -> dict[LanguageCode, list[Accent]]:
        """The accents a voice can be localized to, by language.

        Raises:
            ApiError: If the server refuses the request.
        """
        return (await self.api.list_available_accents()).languages

    async def voice_embedding_list(
        self,
        *,
        skip: "Offset | Unset" = UNSET,
        limit: "Count | Unset" = UNSET,
    ) -> list[schemas.VoiceEmbeddingResponse]:
        """The voice candidates of the organization, newest first.

        Raises:
            ApiError: If the server refuses the request.
        """
        response = await self.api.list_voice_embeddings(
            schemas.ListVoiceEmbeddingsQuery(skip=skip, limit=limit)
        )
        return response.embeddings

    async def voice_embedding_get(
        self, embedding_id: EmbeddingId
    ) -> schemas.VoiceEmbeddingResponse:
        """A voice candidate, by id.

        Raises:
            LookupError: If the organization has no such candidate, e.g.
                because it expired.
            ApiError: If the server refuses the request.
        """
        response = await self.api.list_voice_embeddings(
            schemas.ListVoiceEmbeddingsQuery(embedding_id=embedding_id)
        )
        if not response.embeddings:
            raise LookupError(f"no voice candidate with id {embedding_id}")
        return response.embeddings[0]

    async def voice_embedding_wait(
        self,
        embedding_ids: Sequence[EmbeddingId],
        *,
        timeout: Seconds = Seconds(120.0),  # noqa: B008
        poll_interval: Seconds = Seconds(1.0),  # noqa: B008
    ) -> list[schemas.VoiceEmbeddingResponse]:
        """Wait until voice candidates have finished generating.

        Args:
            embedding_ids: The candidates to wait for.
            timeout: How long to wait for all of them.
            poll_interval: Delay between two checks of a candidate.

        Returns:
            The candidates, all ready, in the order of `embedding_ids`.

        Raises:
            TimeoutError: If a candidate is not ready in time.
            LookupError: If a candidate does not exist.
            ApiError: If the server refuses a request.
        """
        deadline = time.monotonic() + timeout
        ready = []
        for embedding_id in embedding_ids:
            while True:
                embedding = await self.voice_embedding_get(embedding_id)
                if embedding.ready:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(
                        f"voice candidate {embedding_id} not ready after"
                        f" {timeout} seconds"
                    )
                await asyncio.sleep(min(poll_interval, remaining))
            ready.append(embedding)
        return ready

    async def voice_embedding_delete(self, embedding_id: EmbeddingId) -> None:
        """Delete a voice candidate.

        Raises:
            ApiError: If the server refuses the request.
        """
        await self.api.delete_voice_embedding(embedding_id)

    async def voice_tts(
        self,
        embedding_id: VoiceId | EmbeddingId,
        text: str,
        *,
        output_format: AudioFormat = AudioFormat("wav"),  # noqa: B008
        model_name: "ModelName | Unset" = UNSET,
        json_config: "JsonConfig | Unset" = UNSET,
    ) -> TTSResult:
        """Listen to a voice candidate, with a one-shot request.

        Meant for a short text, to judge a candidate before keeping it.
        Billed as regular text-to-speech.

        Args:
            embedding_id: The candidate, which must be ready. A voice id
                works too.
            text: The text to synthesize.
            output_format: Encoding of the audio.
            model_name: Text-to-speech model.
            json_config: Advanced model settings.

        Returns:
            The audio, in `raw_data`. This endpoint reports neither a sample
            rate nor a request id nor timestamps.

        Raises:
            ApiError: If the server refuses the request, e.g. a 404 when the
                candidate is missing, expired or not ready.
        """
        request = speech.wire_setup(
            tts.PostRequest(
                text=text,
                voice_id=embedding_id,
                output_format=output_format,
                model_name=model_name,
                json_config=json_config,
                only_audio=True,
            )
        )
        async with self.api.post_text_to_speech(
            request, path=self._tts_route
        ) as stream:
            raw_data = await stream.read()
        return TTSResult(
            raw_data=raw_data,
            sample_rate=None,
            output_format=output_format,
            request_id=None,
            text_with_timestamps=[],
        )

    async def voice_from_embedding(
        self,
        embedding_id: EmbeddingId,
        *,
        name: str,
        description: "str | None | Unset" = UNSET,
    ) -> schemas.VoiceFromEmbeddingResponse:
        """Keep a voice candidate as a permanent voice.

        The new voice never expires and is used like any other, with the id
        in `uid`. Keeping a candidate is free.

        Raises:
            ApiError: If the server refuses the request, e.g. a 409 when a
                voice was already made from the candidate.
        """
        return await self.api.create_voice_from_embedding(
            schemas.VoiceFromEmbeddingCreate(
                voxium_embedding_id=embedding_id,
                name=name,
                description=description,
            )
        )

    # -- Pronunciations ------------------------------------------------------

    async def pronunciation_create(
        self,
        *,
        name: str,
        language: LanguageCode,
        rules: Sequence[schemas.PronunciationRuleCreate] = (),
        description: "str | None | Unset" = UNSET,
    ) -> schemas.PronunciationDictionaryResponse:
        """Create a pronunciation dictionary.

        Pass its `uid` as the `pronunciation_id` of a `TTSSetup` to apply it.

        Raises:
            ApiError: If the server refuses the request.
        """
        return await self.api.create_pronunciation_dictionary(
            schemas.PronunciationDictionaryCreate(
                name=name,
                language=language,
                description=description,
                rules=rules,
            )
        )

    async def pronunciation_list(
        self,
        *,
        language: "LanguageCode | Unset" = UNSET,
        offset: "Offset | Unset" = UNSET,
        limit: "Count | Unset" = UNSET,
    ) -> list[schemas.PronunciationDictionaryResponse]:
        """The pronunciation dictionaries of the organization.

        Raises:
            ApiError: If the server refuses the request.
        """
        response = await self.api.list_pronunciation_dictionaries(
            schemas.ListPronunciationDictionariesQuery(
                limit=limit, offset=offset, language=language
            )
        )
        return response.dictionaries

    async def pronunciation_get(
        self, uid: PronunciationId
    ) -> schemas.PronunciationDictionaryResponse:
        """A pronunciation dictionary, by id.

        Raises:
            ApiError: If the server refuses the request.
        """
        return await self.api.get_pronunciation_dictionary(uid)

    async def pronunciation_update(
        self,
        uid: PronunciationId,
        *,
        name: "str | None | Unset" = UNSET,
        description: "str | None | Unset" = UNSET,
        language: "LanguageCode | None | Unset" = UNSET,
        rules: "Sequence[schemas.PronunciationRuleCreate] | None | Unset" = UNSET,
    ) -> schemas.PronunciationDictionaryResponse:
        """Change a pronunciation dictionary.

        Only the properties that are passed are sent. `rules` replaces the
        whole list.

        Raises:
            ApiError: If the server refuses the request.
        """
        return await self.api.update_pronunciation_dictionary(
            uid,
            schemas.PronunciationDictionaryUpdate(
                name=name,
                description=description,
                language=language,
                rules=rules,
            ),
        )

    async def pronunciation_delete(self, uid: PronunciationId) -> None:
        """Delete a pronunciation dictionary.

        Raises:
            ApiError: If the server refuses the request.
        """
        await self.api.delete_pronunciation_dictionary(uid)

    # -- Watermark -----------------------------------------------------------

    async def watermark_verify(
        self, audio_file: "str | os.PathLike[str]"
    ) -> schemas.VerifyResponse:
        """Check whether a recording was generated by Gradium.

        Args:
            audio_file: Path of the recording.

        Raises:
            OSError: If the file cannot be read.
            ApiError: If the server refuses the request.
        """
        return await self.api.verify_watermark(
            schemas.VerifyWatermarkBody(
                audio_file=await _audio_file(audio_file)
            )
        )
