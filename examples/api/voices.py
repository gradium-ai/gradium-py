"""Credits and voices over HTTP.

    uv run examples/api/voices.py --voice-id YTpq7expH9539ERJ

Prints the credit balance, lists voices of the catalog, then fetches one voice
by id. A refusal from the server raises `gradium.api.ApiError`, which carries
the HTTP status.
"""

import argparse
import asyncio
import os

from gradium.api import ApiKeyAuth, GradiumApiClient, schemas
from gradium.api.types import ApiKey, BaseUrl, Count, VoiceId


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Credits and voices with gradium.api"
    )
    parser.add_argument("--url", default="https://api.gradium.ai/api/")
    parser.add_argument(
        "--api-key",
        default=os.environ.get("GRADIUM_API_KEY"),
        required="GRADIUM_API_KEY" not in os.environ,
        help="API key (defaults to $GRADIUM_API_KEY)",
    )
    parser.add_argument("--limit", type=int, default=10, help="Voices to list")
    parser.add_argument("--voice-id", default="YTpq7expH9539ERJ")
    args = parser.parse_args()

    async with GradiumApiClient(
        auth=ApiKeyAuth(ApiKey(args.api_key)), base_url=BaseUrl(args.url)
    ) as client:
        balance = await client.get_credits()
        print(
            f"{balance.remaining_credits} of {balance.allocated_credits}"
            f" credits left ({balance.billing_period})"
        )

        voices = await client.get_voices(
            schemas.GetVoicesQuery(
                include_catalog=True, limit=Count(args.limit)
            )
        )
        for voice in voices:
            print(f"{voice.uid}  {voice.name}  {voice.language}")

        voice = await client.get_voice(VoiceId(args.voice_id))
        print(
            f"\n{voice.uid}: {voice.name}, language {voice.language},"
            f" catalog voice: {voice.is_catalog}"
        )


if __name__ == "__main__":
    asyncio.run(main())
