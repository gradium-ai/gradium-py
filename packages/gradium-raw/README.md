# gradium-raw

Low-level Python bindings for the [Gradium](https://gradium.ai) Voice AI HTTP
and WebSocket API. Full documentation:
[docs.gradium.ai](https://docs.gradium.ai).

The package stays as close as possible to the API reference:

- One method of `GradiumRawClient` per endpoint, named after the operation.
- One frozen dataclass per request, message and response, with the fields of
  the API. The scalars are `NewType`s from `gradium_raw.types`.
- No client-side validation and no retries: the server judges every request.
  Fields you leave out are `UNSET` and are not sent, `None` is sent as `null`,
  and `extra` carries the fields this package does not know yet.

Want buffered and streamed requests, NumPy audio and errors as exceptions?
Use [`gradium`](https://pypi.org/project/gradium/), which is built on this
package.

## Installation

```bash
pip install gradium-raw
```

Create an API key at [gradium.ai](https://gradium.ai). The examples below read
it from `GRADIUM_API_KEY`; the raw client takes it as `api_key` and does not
look at the environment itself.

```bash
export GRADIUM_API_KEY=gd_...
```

## Text-to-speech over a WebSocket

```python
import asyncio
import os

from gradium_raw import GradiumRawClient, decode_audio, tts
from gradium_raw.types import ApiKey, AudioFormat, VoiceId


async def main():
    api_key = ApiKey(os.environ["GRADIUM_API_KEY"])
    async with GradiumRawClient(api_key=api_key) as client:
        async with client.stream_text_to_speech() as stream:
            await stream.send(
                tts.SetupRequest(
                    voice_id=VoiceId("YTpq7expH9539ERJ"),
                    output_format=AudioFormat("wav"),
                )
            )
            await stream.send(tts.TextRequest(text="Hello, world!"))
            await stream.send(tts.EndOfStreamRequest())

            audio = b""
            async for message in stream:
                if isinstance(message, tts.AudioResponse):
                    audio += decode_audio(message.audio)
                elif isinstance(message, tts.ErrorResponse):
                    raise RuntimeError(message.message)
    print(f"{len(audio)} bytes of audio")


asyncio.run(main())
```

An `error` message is returned like any other: the stream does not raise, you
decide when the exchange is over.

## HTTP endpoints

```python
import asyncio
import os

from gradium_raw import ApiError, GradiumRawClient
from gradium_raw.schemas import GetVoicesQuery
from gradium_raw.types import ApiKey, Count


async def main():
    api_key = ApiKey(os.environ["GRADIUM_API_KEY"])
    async with GradiumRawClient(api_key=api_key) as client:
        credits = await client.get_credits()
        print(credits.remaining_credits)

        try:
            voices = await client.get_voices(GetVoicesQuery(limit=Count(10)))
        except ApiError as error:  # a 4xx or 5xx answer
            print(error.status, error.detail)
        else:
            for voice in voices:
                print(voice.uid, voice.name)


asyncio.run(main())
```

## Links

- Documentation: [docs.gradium.ai](https://docs.gradium.ai)
- High-level client: [`gradium`](https://pypi.org/project/gradium/)
- Source: [github.com/gradium-ai/gradium-py](https://github.com/gradium-ai/gradium-py)
