"""Speech-to-speech: send an audio file, write the converted speech.

    uv run --with sphn examples/s2s_streaming.py --audio in.mp3 \
        --model-name s2s-translate --stt-model-name stt-translate \
        --target-language fr

Audio goes up and comes back at the same time, on one connection. The text
being spoken is printed as it arrives and the output is written to `--out`.
The API key is read from `GRADIUM_API_KEY` unless `--api-key` is given.
"""

import argparse
import asyncio
import time
from typing import Any

import numpy as np
import sphn  # ty: ignore[import-not-found]

from gradium import ApiKeyAuth, AudioChunk, GradiumClient, S2SSetup, s2s
from gradium.types import (
    ApiKey,
    AudioFormat,
    BaseUrl,
    ModelName,
    VoiceId,
)

INPUT_SAMPLE_RATE = 24000
"""Sample rate of the `pcm_24000` input format."""

CHUNK_SAMPLES = 1920
"""80 ms of input audio."""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Convert speech to speech")
    parser.add_argument("--url", default="https://api.gradium.ai/api")
    parser.add_argument(
        "--api-key", help="API key (defaults to $GRADIUM_API_KEY)"
    )
    parser.add_argument("--audio", required=True, help="Input audio file")
    parser.add_argument(
        "--out", default="s2s-out.wav", help="Output audio file"
    )
    parser.add_argument("--model-name", required=True, help="S2S model name")
    parser.add_argument(
        "--stt-model-name", default="default", help="STT model name"
    )
    parser.add_argument(
        "--tts-model-name", default="default", help="TTS model name"
    )
    parser.add_argument(
        "--voice-id", default="cLONiZ4hQ8VpQ4Sz", help="Output voice id"
    )
    parser.add_argument(
        "--target-language",
        help="Language to translate to (omit to keep the original language)",
    )
    parser.add_argument(
        "--voice-matching",
        action="store_true",
        help="Make the output sound like the speaker",
    )
    return parser.parse_args()


async def main() -> None:
    args = parse_args()

    samples, _ = sphn.read(args.audio, sample_rate=INPUT_SAMPLE_RATE)
    mono = samples[0]
    print(f"loaded audio, {len(mono)} samples")

    json_config: dict[str, Any] = {}
    if args.target_language is not None:
        json_config["target_language"] = args.target_language
    if args.voice_matching:
        json_config["voice_matching"] = True
    setup = S2SSetup(
        model_name=ModelName(args.model_name),
        stt_model_name=ModelName(args.stt_model_name),
        tts_model_name=ModelName(args.tts_model_name),
        input_format=AudioFormat("pcm_24000"),
        output_format=AudioFormat("pcm_48000"),
        voice_id=VoiceId(args.voice_id),
        json_config=json_config,
    )

    output = bytearray()
    spoken: list[str] = []
    start = time.monotonic()

    async with GradiumClient(
        base_url=BaseUrl(args.url),
        auth=ApiKeyAuth(ApiKey(args.api_key)) if args.api_key else None,
    ) as client:
        async with client.s2s_realtime(setup) as connection:
            ready = await connection.wait_for_ready()
            print(f"Ready: {ready.request_id}")

            async def send() -> None:
                for i in range(0, len(mono), CHUNK_SAMPLES):
                    await connection.send_audio(mono[i : i + CHUNK_SAMPLES])
                await connection.send_eos()

            async def receive() -> None:
                async for event in connection:
                    if isinstance(event, AudioChunk):
                        output.extend(event.audio)
                    elif isinstance(event, s2s.TextResponse) and event.text:
                        spoken.append(event.text)
                        print(event.text, end=" ", flush=True)

            await asyncio.gather(send(), receive())
    elapsed = time.monotonic() - start

    pcm = np.frombuffer(output, dtype="<i2").astype(np.float32) / 32768.0
    sphn.write_wav(args.out, pcm, ready.sample_rate)
    print(
        f"\nWrote {len(pcm)} samples ({ready.sample_rate} Hz) to {args.out}"
        f" in {elapsed:.2f}s"
    )
    print(f"Transcript: {' '.join(spoken)}")


if __name__ == "__main__":
    asyncio.run(main())
