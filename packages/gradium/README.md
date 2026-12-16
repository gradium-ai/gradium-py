# gradium

Async Python client of the [Gradium](https://gradium.ai) Voice AI API:
text-to-speech, speech-to-text, speech-to-speech, voice cloning and design,
pronunciation dictionaries, usage. Full documentation:
[docs.gradium.ai](https://docs.gradium.ai).

`gradium` is built on [`gradium-raw`](https://pypi.org/project/gradium-raw/),
which mirrors the HTTP and WebSocket API one to one. It is installed with it,
and available as `client.raw` for the endpoints this package does not wrap.

## Installation

```bash
pip install gradium
```

Create an API key at [gradium.ai](https://gradium.ai) and export it:

```bash
export GRADIUM_API_KEY=gd_...
```

## Text-to-speech

```python
import asyncio
import pathlib

from gradium import GradiumClient, TTSSetup
from gradium.types import AudioFormat, VoiceId


async def main():
    client = GradiumClient()
    result = await client.tts(
        TTSSetup(
            voice_id=VoiceId("YTpq7expH9539ERJ"),
            output_format=AudioFormat("wav"),
        ),
        "Hello, world!",
    )
    pathlib.Path("hello.wav").write_bytes(result.raw_data)


asyncio.run(main())
```

`client.tts_stream` hands over the audio as it is generated, and the text can
be an iterable (sync or async) of pieces, such as the output of a language
model.

## Speech-to-text

```python
import asyncio
import pathlib

from gradium import GradiumClient, STTSetup
from gradium.types import AudioFormat


async def main():
    client = GradiumClient()
    stream = await client.stt_stream(
        STTSetup(
            input_format=AudioFormat("wav"),
            json_config={"language": "en"},  # or "any" to detect it
        ),
        pathlib.Path("speech.wav").read_bytes(),
    )
    async for piece in stream.iter_text():
        print(f"[{piece.start_s:.2f}s] {piece.text}")


asyncio.run(main())
```

## Errors

A speech request the server ends with an error raises `gradium.ServerError`,
an HTTP call it refuses raises `gradium.ApiError` (with `.status` and
`.detail`), and a connection that drops mid-request raises
`gradium.ConnectionClosedError`.

## Command line

```bash
gradium tts "Hello world" -o hello.wav
gradium stt hello.wav --language en
```

Without `-o`, `gradium tts` writes the audio to the standard output. Install
`gradium[cli]` to transcribe formats other than wav.

## Upgrading from 0.6

Setups are dataclasses instead of dictionaries and results are dataclasses
instead of dictionaries. See the
[migration guide](https://github.com/gradium-ai/gradium-py/blob/main/docs/migration.rst).

## Links

- Documentation: [docs.gradium.ai](https://docs.gradium.ai)
- Raw client: [`gradium-raw`](https://pypi.org/project/gradium-raw/)
- Source and examples: [github.com/gradium-ai/gradium-py](https://github.com/gradium-ai/gradium-py)
