"""Speech-to-text: transcript and voice activity of an audio file.

    uv run --with sphn examples/stt_streaming.py --audio speech.mp3 --language en

The file is resampled to 24 kHz mono and sent in chunks of 80 ms, the way a
microphone would feed it. The API key is read from `GRADIUM_API_KEY` unless
`--api-key` is given.
"""

import argparse
import asyncio
from typing import Any

import sphn  # ty: ignore[import-not-found]

from gradium import ApiKeyAuth, GradiumClient, STTSetup, stt
from gradium.types import ApiKey, AudioFormat, BaseUrl, ModelName

SAMPLE_RATE = 24000
"""Sample rate of the `pcm` input format."""

VAD_STEPS_SHOWN = 10


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Transcribe an audio file")
    parser.add_argument("--url", default="https://api.gradium.ai/api")
    parser.add_argument(
        "--api-key", help="API key (defaults to $GRADIUM_API_KEY)"
    )
    parser.add_argument(
        "--audio", required=True, help="Audio file to transcribe"
    )
    parser.add_argument("--model-name", default="default", help="Model to use")
    parser.add_argument("--language", default="en", help="Language spoken")
    parser.add_argument("--temp", type=float, help="Sampling temperature")
    return parser.parse_args()


async def main() -> None:
    args = parse_args()

    samples, _ = sphn.read(args.audio, sample_rate=SAMPLE_RATE)
    mono = samples[0]
    print(f"loaded audio, {len(mono)} samples")

    json_config: dict[str, Any] = {"language": args.language}
    if args.temp is not None:
        json_config["temp"] = args.temp
    setup = STTSetup(
        model_name=ModelName(args.model_name),
        input_format=AudioFormat("pcm"),
        json_config=json_config,
    )

    async with GradiumClient(
        base_url=BaseUrl(args.url),
        auth=ApiKeyAuth(ApiKey(args.api_key)) if args.api_key else None,
    ) as client:
        stream = await client.stt_stream(setup, mono)
        vad_steps = 0
        async for event in stream.iter_events():
            if isinstance(event, stt.TextResponse):
                print(f"[{event.start_s:.2f}s] {event.text}")
            elif isinstance(event, stt.StepResponse):
                # One step per 80 ms frame. The prediction of the third
                # horizon is the one we recommend for the end of a turn.
                vad_steps += 1
                if vad_steps <= VAD_STEPS_SHOWN:
                    horizons = {
                        p.horizon_s: p.inactivity_prob for p in event.vad
                    }
                    print(f"VAD step {event.step_idx}: {horizons}")
    print(
        f"Transcript: {' '.join(p.text for p in stream.text_with_timestamps)}"
    )


if __name__ == "__main__":
    asyncio.run(main())
