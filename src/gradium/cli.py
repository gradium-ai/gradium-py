"""Command line interface of the Gradium API.

Usage:
    gradium tts "Hello world" -o output.wav
    gradium tts "Hello world" > output.wav
    gradium stt audio.wav
    gradium stt audio.wav --json
"""

import argparse
import asyncio
import json
import sys
from collections.abc import AsyncIterator, Sequence

import aiohttp

from . import audio as audio_lib
from .api import UNSET, GradiumApiError
from .auth import ACCESS_TOKEN_ENV, API_KEY_ENV, PROVIDER_UID_ENV, ApiKeyAuth
from .client import DEFAULT_BASE_URL, GradiumClient
from .errors import GradiumError
from .speech import STTSetup, TTSSetup
from .types import ApiKey, AudioFormat, BaseUrl, JsonEncoded, VoiceId

FORMAT_BY_EXTENSION = {
    ".wav": AudioFormat("wav"),
    ".pcm": AudioFormat("pcm"),
    ".ogg": AudioFormat("opus"),
    ".opus": AudioFormat("opus"),
}

PCM_SAMPLE_RATE = 24000
"""Sample rate the speech-to-text endpoint reads `pcm` input at."""


def infer_format_from_filename(filename: str) -> AudioFormat | None:
    """The audio format a file name stands for, None when it says nothing."""
    for extension, audio_format in FORMAT_BY_EXTENSION.items():
        if filename.endswith(extension):
            return audio_format
    return None


def _client(args: argparse.Namespace) -> GradiumClient:
    return GradiumClient(
        base_url=BaseUrl(args.gradium_base_url),
        auth=None if args.api_key is None else ApiKeyAuth(ApiKey(args.api_key)),
    )


async def run_tts(args: argparse.Namespace) -> int:
    """Synthesize a text to a file, or to the standard output."""
    output_format = args.format
    if output_format is None and args.output is not None:
        output_format = infer_format_from_filename(args.output)

    setup = TTSSetup(
        output_format=AudioFormat(output_format or "wav"),
        voice_id=UNSET if args.voice_id is None else VoiceId(args.voice_id),
    )
    result = await _client(args).tts(setup, args.text)

    if args.output is None:
        sys.stdout.buffer.write(result.raw_data)
        sys.stdout.buffer.flush()
    else:
        with open(args.output, "wb") as f:
            f.write(result.raw_data)
    return 0


def _read_as_pcm(path: str) -> AsyncIterator[bytes] | None:
    """Decode an audio file to the PCM the API takes, with `sphn`.

    Returns None, after telling why, when `sphn` is not installed.
    """
    try:
        import sphn  # ty: ignore[import-not-found]
    except ImportError:
        print(  # noqa: T201
            "sphn is required for non-.wav files. "
            "Install with: pip install 'gradium[cli]'",
            file=sys.stderr,
        )
        return None
    samples, _ = sphn.read(path, sample_rate=PCM_SAMPLE_RATE)
    return audio_lib.chunks(samples[0])


async def run_stt(args: argparse.Namespace) -> int:
    """Transcribe an audio file to the standard output."""
    config = {"language": args.language}
    if args.audio_file.endswith(".wav"):
        with open(args.audio_file, "rb") as f:
            audio: AsyncIterator[bytes] | None = audio_lib.chunks(f.read())
        input_format = AudioFormat("wav")
    else:
        audio = _read_as_pcm(args.audio_file)
        input_format = AudioFormat("pcm")
    if audio is None:
        return 1

    setup = STTSetup(
        input_format=input_format,
        json_config=JsonEncoded(json.dumps(config)),
    )
    stream = await _client(args).stt_stream(setup, audio)
    async with stream:
        if args.json:
            async for piece in stream.iter_text():
                print(
                    json.dumps({"text": piece.text, "start_s": piece.start_s}),
                    flush=True,
                )
            print(json.dumps({"request_id": stream.request_id}), flush=True)
        else:
            async for piece in stream.iter_text():
                print(piece.text, end=" ", flush=True)
            print()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gradium", description="Gradium Voice AI CLI"
    )
    connection = argparse.ArgumentParser(add_help=False)
    connection.add_argument(
        "--gradium-base-url",
        default=DEFAULT_BASE_URL,
        help="Gradium API base URL",
    )
    connection.add_argument(
        "--api-key",
        help=f"API key (default: {API_KEY_ENV} env var, else the access token "
        f"in {ACCESS_TOKEN_ENV}, else the workload identity of "
        f"{PROVIDER_UID_ENV})",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    tts_parser = subparsers.add_parser(
        "tts",
        parents=[connection],
        help="Convert text to speech",
        description="Convert text to speech audio",
    )
    tts_parser.add_argument("text", help="Text to convert to speech")
    tts_parser.add_argument("--voice-id", help="Voice ID to use for synthesis")
    tts_parser.add_argument(
        "-o", "--output", help="Output file path (default: stdout)"
    )
    tts_parser.add_argument(
        "-f",
        "--format",
        help="Output audio format (inferred from filename if not specified)",
    )
    tts_parser.set_defaults(run=run_tts)

    stt_parser = subparsers.add_parser(
        "stt",
        parents=[connection],
        help="Transcribe speech to text",
        description="Transcribe audio file to text",
    )
    stt_parser.add_argument("audio_file", help="Audio file to transcribe")
    stt_parser.add_argument(
        "--language",
        default="any",
        help="Language of the audio, e.g. en (default: any, to detect it)",
    )
    stt_parser.add_argument(
        "--json", action="store_true", help="Output JSON with timestamps"
    )
    stt_parser.set_defaults(run=run_stt)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of the `gradium` command.

    Returns:
        The exit status: 0 on success, 1 when the request failed.
    """
    args = build_parser().parse_args(argv)
    try:
        return asyncio.run(args.run(args))
    except (
        GradiumError,
        GradiumApiError,
        aiohttp.ClientError,
        OSError,
        ValueError,
    ) as error:
        print(f"gradium: error: {error}", file=sys.stderr)  # noqa: T201
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
