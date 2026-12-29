"""Text-to-speech authenticated with a temporary token.

    uv run examples/api/temp_token.py --text "Hello world"

A backend swaps its API key for a short-lived token, which a browser or mobile
client then uses to open one WebSocket without ever holding the key. Both
sides run here: the first client has the key and asks for the token, the
second one has no key and connects with the token only.
"""

import argparse
import asyncio
import os

from gradium.api import ApiKeyAuth, GradiumApiClient, decode_audio, tts
from gradium.api.types import ApiKey, AudioFormat, BaseUrl, VoiceId


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Synthesize speech with a temporary token"
    )
    parser.add_argument("--url", default="https://api.gradium.ai/api/")
    parser.add_argument(
        "--api-key",
        default=os.environ.get("GRADIUM_API_KEY"),
        required="GRADIUM_API_KEY" not in os.environ,
        help="API key (defaults to $GRADIUM_API_KEY)",
    )
    parser.add_argument(
        "--text",
        default="Hello, this is a test of the temporary token authentication.",
    )
    parser.add_argument("--voice-id", default="YTpq7expH9539ERJ")
    parser.add_argument("--out", default="out.wav")
    args = parser.parse_args()

    async with GradiumApiClient(
        auth=ApiKeyAuth(ApiKey(args.api_key)), base_url=BaseUrl(args.url)
    ) as backend:
        token = await backend.generate_temp_token()
    print(f"Token {token.token[:20]}... expires at {token.expires_at}")

    audio = bytearray()
    async with GradiumApiClient(base_url=BaseUrl(args.url)) as keyless:
        async with keyless.stream_text_to_speech(token=token.token) as stream:
            await stream.send(
                tts.SetupRequest(
                    voice_id=VoiceId(args.voice_id),
                    output_format=AudioFormat("wav"),
                )
            )
            await stream.send(tts.TextRequest(text=args.text))
            await stream.send(tts.EndOfStreamRequest())
            async for message in stream:
                if isinstance(message, tts.AudioResponse):
                    chunk = decode_audio(message.audio)
                    audio += chunk
                    print(f"Received audio chunk: {len(chunk)} bytes")
                elif isinstance(message, tts.ErrorResponse):
                    raise SystemExit(f"server error: {message.message}")

    with open(args.out, "wb") as f:
        f.write(audio)
    print(f"Wrote {len(audio)} bytes to {args.out}")


if __name__ == "__main__":
    asyncio.run(main())
