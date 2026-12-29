"""Speech-to-speech on the WebSocket, message by message.

    uv run examples/api/s2s_streaming.py --audio speech.wav \
        --model-name s2s-translate --stt-model-name stt-translate \
        --target-language fr

The client sends a setup and the input audio in chunks. The server answers
with the output audio and its text while the input is still going up. The
output is 16-bit PCM, written to a wav file with the sample rate of the `ready`
message.
"""

import argparse
import asyncio
import json
import os
import wave

from gradium.api import (
    ApiKeyAuth,
    GradiumApiClient,
    decode_audio,
    encode_audio,
    s2s,
)
from gradium.api.types import (
    ApiKey,
    AudioFormat,
    BaseUrl,
    JsonEncoded,
    ModelName,
    VoiceId,
)

CHUNK_BYTES = 4096


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Speech-to-speech with gradium.api"
    )
    parser.add_argument("--url", default="https://api.gradium.ai/api/")
    parser.add_argument(
        "--api-key",
        default=os.environ.get("GRADIUM_API_KEY"),
        required="GRADIUM_API_KEY" not in os.environ,
        help="API key (defaults to $GRADIUM_API_KEY)",
    )
    parser.add_argument("--audio", required=True, help="A WAV file")
    parser.add_argument("--out", default="s2s-out.wav")
    parser.add_argument("--model-name", required=True)
    parser.add_argument("--stt-model-name", default="default")
    parser.add_argument("--tts-model-name", default="default")
    parser.add_argument("--voice-id", default="cLONiZ4hQ8VpQ4Sz")
    parser.add_argument("--target-language")
    args = parser.parse_args()

    with open(args.audio, "rb") as f:
        recording = f.read()
    json_config = {}
    if args.target_language is not None:
        json_config["target_language"] = args.target_language

    output = bytearray()
    sample_rate = 0
    async with GradiumApiClient(
        auth=ApiKeyAuth(ApiKey(args.api_key)), base_url=BaseUrl(args.url)
    ) as client:
        async with client.stream_speech_to_speech() as stream:

            async def send() -> None:
                await stream.send(
                    s2s.SetupRequest(
                        model_name=ModelName(args.model_name),
                        stt_model_name=ModelName(args.stt_model_name),
                        tts_model_name=ModelName(args.tts_model_name),
                        input_format=AudioFormat("wav"),
                        output_format=AudioFormat("pcm"),
                        voice_id=VoiceId(args.voice_id),
                        json_config=JsonEncoded(json.dumps(json_config)),
                    )
                )
                for i in range(0, len(recording), CHUNK_BYTES):
                    chunk = recording[i : i + CHUNK_BYTES]
                    await stream.send(
                        s2s.AudioRequest(audio=encode_audio(chunk))
                    )
                await stream.send(s2s.EndOfStreamRequest())

            async def receive() -> None:
                nonlocal sample_rate
                async for message in stream:
                    if isinstance(message, s2s.ReadyResponse):
                        sample_rate = message.sample_rate
                    elif isinstance(message, s2s.AudioResponse):
                        output.extend(decode_audio(message.audio))
                    elif isinstance(message, s2s.TextResponse) and message.text:
                        print(message.text, end=" ", flush=True)
                    elif isinstance(message, s2s.ErrorResponse):
                        raise SystemExit(f"server error: {message.message}")

            await asyncio.gather(send(), receive())

    with wave.open(args.out, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(sample_rate)
        out.writeframes(bytes(output))
    print(
        f"\nWrote {len(output) // 2} samples ({sample_rate} Hz) to {args.out}"
    )


if __name__ == "__main__":
    asyncio.run(main())
