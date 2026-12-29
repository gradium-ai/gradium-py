"""Text-to-speech against a self-hosted or proxied Gradium model.

The model is served at the base URL itself and authenticates with an
`Authorization` header instead of `x-api-key`.

    uv run examples/self_hosted/example_tts.py \
        --base-url wss-host.example.com/websocket \
        --api-key "$GRADIUM_API_KEY" \
        --text "Hello world" \
        --voice default
"""

import argparse
import asyncio
import os

from gradium import GradiumClient, HeaderAuth, TTSSetup
from gradium.types import (
    AudioFormat,
    BaseUrl,
    HeaderName,
    HeaderValue,
    UrlPath,
    VoiceId,
)


async def run(args: argparse.Namespace) -> None:
    async with GradiumClient(
        base_url=BaseUrl(args.base_url),
        auth=HeaderAuth(
            {
                HeaderName("Authorization"): HeaderValue(
                    f"Api-Key {args.api_key}"
                )
            }
        ),
        tts_route=UrlPath(""),
    ) as client:
        result = await client.tts(
            TTSSetup(
                voice_id=VoiceId(args.voice),
                output_format=AudioFormat(args.output_format),
            ),
            args.text,
        )

    with open(args.output, "wb") as f:
        f.write(result.raw_data)
    print(f"Wrote {len(result.raw_data)} bytes to {args.output}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Text-to-speech against a self-hosted Gradium model."
    )
    parser.add_argument(
        "--base-url",
        required=True,
        help="Model websocket base URL, e.g. wss-host.example.com/websocket",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("GRADIUM_API_KEY"),
        help="API key (defaults to $GRADIUM_API_KEY)",
    )
    parser.add_argument(
        "--text",
        default="This is a test of the Gradium text to speech model.",
        help="Text to synthesize",
    )
    parser.add_argument(
        "--voice", default="default", help="Id of the voice to use"
    )
    parser.add_argument(
        "--output-format",
        default="wav",
        help="Audio output format (default: %(default)s)",
    )
    parser.add_argument("--output", default="out.wav", help="Output audio file")
    args = parser.parse_args()
    if not args.api_key:
        parser.error("pass --api-key or set GRADIUM_API_KEY")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
