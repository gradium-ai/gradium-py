"""Text-to-speech on the WebSocket, message by message.

    uv run examples/api/tts_streaming.py --text "Hello world"

The client sends a setup, the text and an end of stream. The server answers
with `ready`, then `audio` and `text` messages, then `end_of_stream`. Audio
stays base64-encoded in the messages, and an `error` message is returned like
any other: the loop has to look for it.
"""

import argparse
import asyncio
import os

from gradium.api import ApiKeyAuth, GradiumApiClient, decode_audio, tts
from gradium.api.types import (
    ApiKey,
    AudioFormat,
    BaseUrl,
    VoiceId,
)


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Text-to-speech with gradium.api"
    )
    parser.add_argument("--url", default="https://api.gradium.ai/api/")
    parser.add_argument(
        "--api-key",
        default=os.environ.get("GRADIUM_API_KEY"),
        required="GRADIUM_API_KEY" not in os.environ,
        help="API key (defaults to $GRADIUM_API_KEY)",
    )
    parser.add_argument(
        "--text", default="Hello, this is a test of the Gradium API."
    )
    parser.add_argument("--voice-id", default="YTpq7expH9539ERJ")
    parser.add_argument("--out", default="out.wav")
    args = parser.parse_args()

    audio = bytearray()
    async with GradiumApiClient(
        auth=ApiKeyAuth(ApiKey(args.api_key)), base_url=BaseUrl(args.url)
    ) as client:
        async with client.stream_text_to_speech() as stream:
            await stream.send(
                tts.SetupRequest(
                    voice_id=VoiceId(args.voice_id),
                    output_format=AudioFormat("wav"),
                )
            )
            for word in args.text.split():
                await stream.send(tts.TextRequest(text=word))
            await stream.send(tts.EndOfStreamRequest())

            async for message in stream:
                if isinstance(message, tts.ReadyResponse):
                    print(f"ready: request {message.request_id}")
                elif isinstance(message, tts.AudioResponse):
                    audio += decode_audio(message.audio)
                elif isinstance(message, tts.TextResponse):
                    print(f"[{message.start_s}s] {message.text}")
                elif isinstance(message, tts.ErrorResponse):
                    raise SystemExit(f"server error: {message.message}")

    with open(args.out, "wb") as f:
        f.write(audio)
    print(f"Wrote {len(audio)} bytes to {args.out}")


if __name__ == "__main__":
    asyncio.run(main())
