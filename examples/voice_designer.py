"""Voice designer: make voices from a text description.

Generates draft voices from a prompt, waits for them, writes a short preview of
each to a wav file and optionally keeps one as a permanent voice.

    uv run examples/voice_designer.py --prompt "A calm, low voice" --promote 0

The API key is read from `GRADIUM_API_KEY` unless `--api-key` is given.
"""

import argparse
import asyncio
import pathlib

from gradium import ApiKeyAuth, GradiumClient
from gradium.types import ApiKey, BaseUrl, Count, LanguageCode


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Design a voice")
    parser.add_argument(
        "--prompt",
        default="A deep, warm male voice with a slight British accent",
        help="Description of the wanted voice",
    )
    parser.add_argument(
        "--language", default="en", help="Voice language: en, fr, es, pt, de"
    )
    parser.add_argument(
        "--n-samples", type=int, default=2, help="Number of drafts"
    )
    parser.add_argument(
        "--text",
        default="Hello! This is what my new voice sounds like.",
        help="Preview text (keep it short)",
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        default=pathlib.Path("."),
        help="Directory where the preview wav files are written",
    )
    parser.add_argument(
        "--promote",
        type=int,
        metavar="INDEX",
        help="Index of the draft to keep as a permanent voice",
    )
    parser.add_argument(
        "--name", default="Designed voice", help="Name of the kept voice"
    )
    parser.add_argument(
        "--api-key", help="API key (defaults to $GRADIUM_API_KEY)"
    )
    parser.add_argument("--base-url", default="https://api.gradium.ai/api")
    return parser.parse_args()


async def main() -> None:
    args = parse_args()

    async with GradiumClient(
        base_url=BaseUrl(args.base_url),
        auth=ApiKeyAuth(ApiKey(args.api_key)) if args.api_key else None,
    ) as client:
        print(f"Generating {args.n_samples} draft(s) for: {args.prompt!r}")
        drafts = await client.voice_generate(
            args.prompt,
            language=LanguageCode(args.language),
            n_samples=Count(args.n_samples),
        )
        ids = [draft.embedding_id for draft in drafts]
        await client.voice_embedding_wait(ids)

        args.out_dir.mkdir(parents=True, exist_ok=True)
        for index, draft in enumerate(drafts):
            preview = await client.voice_tts(draft.embedding_id, args.text)
            out = args.out_dir / f"draft_{index}_{draft.embedding_id}.wav"
            out.write_bytes(preview.raw_data)
            print(
                f"[{index}] {draft.embedding_id} -> {out}"
                f" (expires {draft.expires_at})"
            )

        if args.promote is not None:
            voice = await client.voice_from_embedding(
                ids[args.promote], name=args.name
            )
            print(f"Kept draft {args.promote} as voice {voice.uid}")


if __name__ == "__main__":
    asyncio.run(main())
