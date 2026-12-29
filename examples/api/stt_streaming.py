"""Speech-to-text on the WebSocket, message by message.

    uv run examples/api/stt_streaming.py --audio speech.wav --language en

The client sends a setup, the audio in chunks and an end of stream. Sending and
receiving run side by side: the server answers while the audio is still going
up. `text` messages carry the transcript, `end_text` closes the previous piece
with its stop time, and `step` messages carry the voice activity predictions.
"""

import argparse
import asyncio
import json
import os

from gradium.api import ApiKeyAuth, GradiumApiClient, encode_audio, stt
from gradium.api.types import (
    ApiKey,
    AudioFormat,
    BaseUrl,
    JsonEncoded,
)

CHUNK_BYTES = 4096


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Speech-to-text with gradium.api"
    )
    parser.add_argument("--url", default="https://api.gradium.ai/api/")
    parser.add_argument(
        "--api-key",
        default=os.environ.get("GRADIUM_API_KEY"),
        required="GRADIUM_API_KEY" not in os.environ,
        help="API key (defaults to $GRADIUM_API_KEY)",
    )
    parser.add_argument("--audio", required=True, help="A WAV file")
    parser.add_argument("--language", default="en")
    args = parser.parse_args()

    with open(args.audio, "rb") as f:
        recording = f.read()

    async with GradiumApiClient(
        auth=ApiKeyAuth(ApiKey(args.api_key)), base_url=BaseUrl(args.url)
    ) as client:
        async with client.stream_speech_to_text() as stream:

            async def send() -> None:
                await stream.send(
                    stt.SetupRequest(
                        input_format=AudioFormat("wav"),
                        json_config=JsonEncoded(
                            json.dumps({"language": args.language})
                        ),
                    )
                )
                for i in range(0, len(recording), CHUNK_BYTES):
                    chunk = recording[i : i + CHUNK_BYTES]
                    await stream.send(
                        stt.AudioRequest(audio=encode_audio(chunk))
                    )
                await stream.send(stt.EndOfStreamRequest())

            async def receive() -> None:
                async for message in stream:
                    if isinstance(message, stt.ReadyResponse):
                        print(
                            f"ready: model samples at {message.sample_rate} Hz"
                        )
                    elif isinstance(message, stt.TextResponse):
                        print(f"[{message.start_s:.2f}s] {message.text}")
                    elif isinstance(message, stt.EndTextResponse):
                        print(f"  ends at {message.stop_s:.2f}s")
                    elif isinstance(message, stt.ErrorResponse):
                        raise SystemExit(f"server error: {message.message}")

            await asyncio.gather(send(), receive())


if __name__ == "__main__":
    asyncio.run(main())
