"""Text-to-speech with streamed input and output, to time the first audio.

The text is sent word by word, as a language model would produce it, and the
audio is written to `out-<run>.wav` as it arrives.

    uv run examples/tts_streaming.py --text "Hello world" --voice-id YTpq7expH9539ERJ

`--num-runs` and `--parallel` repeat the request to measure latency under load.
The API key is read from `GRADIUM_API_KEY` unless `--api-key` is given.
"""

import argparse
import asyncio
import time
from typing import Any

from gradium import ApiKeyAuth, AudioChunk, GradiumClient, TTSSetup
from gradium.types import (
    ApiKey,
    AudioFormat,
    BaseUrl,
    ModelName,
    Seconds,
    VoiceId,
    VoiceName,
)

DEFAULT_TEXT = (
    "This is a test of the text to speech streaming capabilities"
    " of the Gradium API."
)
DEFAULT_VOICE_ID = "m86j6D7UZpGzHsNu"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Stream a text-to-speech request"
    )
    parser.add_argument("--url", default="https://api.gradium.ai/api")
    parser.add_argument(
        "--api-key", help="API key (defaults to $GRADIUM_API_KEY)"
    )
    parser.add_argument(
        "--text", default=DEFAULT_TEXT, help="Text to synthesize"
    )
    voice = parser.add_mutually_exclusive_group()
    voice.add_argument("--voice", help="Name of a predefined voice")
    voice.add_argument("--voice-id", help="Id of the voice")
    parser.add_argument("--model", default="default", help="Model to use")
    parser.add_argument(
        "--num-runs", type=int, default=1, help="Requests to make"
    )
    parser.add_argument(
        "--parallel",
        type=int,
        default=1,
        help="Maximum number of requests in flight",
    )
    parser.add_argument("--max-padding", type=int)
    parser.add_argument("--padding-between", type=int)
    parser.add_argument("--max-padding-per-token", type=int)
    parser.add_argument("--padding-bonus", type=float)
    parser.add_argument("--rewrite-rules", type=str)
    parser.add_argument(
        "--no-stream",
        action="store_true",
        help="Send the text in one piece instead of word by word",
    )
    return parser.parse_args()


def make_setup(args: argparse.Namespace) -> TTSSetup:
    json_config: dict[str, Any] = {}
    for name in (
        "max_padding",
        "padding_between",
        "max_padding_per_token",
        "padding_bonus",
        "rewrite_rules",
    ):
        if (value := getattr(args, name)) is not None:
            json_config[name] = value
    voice: dict[str, Any] = (
        {"voice": VoiceName(args.voice)}
        if args.voice is not None
        else {"voice_id": VoiceId(args.voice_id or DEFAULT_VOICE_ID)}
    )
    return TTSSetup(
        model_name=ModelName(args.model),
        output_format=AudioFormat("wav"),
        retry_for_s=Seconds(30.0),
        json_config=json_config,
        **voice,
    )


async def run_one(
    client: GradiumClient, args: argparse.Namespace, run: int
) -> None:
    text = args.text if args.no_stream else args.text.split()
    start = time.monotonic()
    stream = await client.tts_stream(make_setup(args), text)
    audio = bytearray()
    first_audio = True
    async for event in stream.iter_events():
        if isinstance(event, AudioChunk):
            if first_audio and event.stop_s:
                first_audio = False
                latency = time.monotonic() - start
                print(f"Time to first audio: {1000 * latency:.2f}ms")
            audio += event.audio
    elapsed = time.monotonic() - start

    filename = f"out-{run}.wav"
    with open(filename, "wb") as f:
        f.write(audio)
    print(f"Wrote {len(audio)} bytes to {filename} in {elapsed:.2f}s")
    spoken = " ".join(piece.text for piece in stream.text_with_timestamps)
    print(f"Generated text: {spoken}")


async def main() -> None:
    args = parse_args()
    semaphore = asyncio.Semaphore(args.parallel)

    async def limited(client: GradiumClient, run: int) -> None:
        async with semaphore:
            await run_one(client, args, run)

    async with GradiumClient(
        base_url=BaseUrl(args.url),
        auth=ApiKeyAuth(ApiKey(args.api_key)) if args.api_key else None,
    ) as client:
        await asyncio.gather(
            *(limited(client, run) for run in range(args.num_runs))
        )


if __name__ == "__main__":
    asyncio.run(main())
