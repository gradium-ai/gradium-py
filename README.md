# Gradium Python Client

Python client library for the [Gradium Voice AI API](https://gradium.ai):
text-to-speech, speech-to-text, speech-to-speech, voices and usage. The full
documentation is at [docs.gradium.ai](https://docs.gradium.ai).

<a target="_blank" href="https://colab.research.google.com/github/gradium-ai/gradium-py/blob/main/notebooks/gradium_example_eu.ipynb"><img src="https://colab.research.google.com/assets/colab-badge.svg" alt="Open In Colab"/></a>

## Two layers

The `gradium` package has two layers.

| Import | What it is |
| :--- | :--- |
| `gradium` | The client most applications want. Buffered, streamed and realtime speech requests, audio as bytes or NumPy arrays, errors as exceptions, and the `gradium` command. |
| `gradium.api` | A thin layer over the HTTP and WebSocket API: one method per endpoint, one dataclass per message, the names and fields of the API reference. Validates nothing and keeps no state. |

Use `gradium` unless you want to see and control exactly what goes over the
wire, for instance to build your own client on top. `GradiumClient` is built
on `gradium.api` and exposes its API client as `client.api`, so you never have
to choose upfront: every endpoint `GradiumClient` does not wrap is one
attribute away.

## Installation

```bash
pip install gradium
```

## Text-to-speech with `gradium`

```python
import asyncio
import pathlib

from gradium import GradiumClient, TTSSetup
from gradium.types import AudioFormat, VoiceId


async def main():
    client = GradiumClient()  # reads GRADIUM_API_KEY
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

## Text-to-speech with `gradium.api`

```python
import asyncio
import os

from gradium.api import ApiKeyAuth, GradiumApiClient, decode_audio, tts
from gradium.api.types import ApiKey, AudioFormat, VoiceId


async def main():
    auth = ApiKeyAuth(ApiKey(os.environ["GRADIUM_API_KEY"]))
    async with GradiumApiClient(auth=auth) as client:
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

## Command line

`gradium` installs a command, which you can also run with `uvx gradium`:

```bash
# Text-to-speech: the format follows the file extension
uvx gradium tts "Hello world" -o output.wav
uvx gradium tts "Hello world" --voice-id YTpq7expH9539ERJ -o output.ogg
uvx gradium tts "Hello world" > output.wav  # without -o, to stdout

# Speech-to-text
uvx gradium stt audio.wav                # detects the language
uvx gradium stt audio.wav --language en  # or name it
uvx gradium stt audio.wav --json  # one JSON line per piece, with timestamps

# Other formats than wav need the `sphn` extra
uvx --from 'gradium[cli]' gradium stt audio.mp3
```

Run `uvx gradium --help` for all the options. The API key is read from
`GRADIUM_API_KEY`, or given with `--api-key`. Without a key, the command and
`GradiumClient` use the short-lived access token in `GRADIUM_ACCESS_TOKEN`, if
there is one, or the workload identity that `GRADIUM_PROVIDER_UID` names (see
"Workload Identity Federation" in the docs). A failure prints
`gradium: error: ...` and exits with status 1.

## Errors

A speech request the server ends with an error raises `gradium.ServerError`,
an HTTP call it refuses raises `gradium.ApiError` (with `.status` and
`.detail`), and a connection that drops mid-request raises
`gradium.ConnectionClosedError`.

## Upgrading from 0.6

Setups are dataclasses instead of dictionaries and results are dataclasses
instead of dictionaries. See the
[migration guide](https://github.com/gradium-ai/gradium-py/blob/main/docs/migration.rst).

## Examples, notebook and documentation

- [`examples/`](https://github.com/gradium-ai/gradium-py/tree/main/examples) uses the `gradium` client:
  `tts_streaming.py`, `stt_streaming.py`, `s2s_streaming.py`,
  `voice_designer.py`, and `self_hosted/example_tts.py` for a self-hosted
  deployment.
- [`examples/api/`](https://github.com/gradium-ai/gradium-py/tree/main/examples/api) uses `gradium.api`: `tts_streaming.py`,
  `stt_streaming.py`, `s2s_streaming.py`, `voices.py` and `temp_token.py`.
- The [Google Colab notebook](https://github.com/gradium-ai/gradium-py/blob/main/notebooks/gradium_example_eu.ipynb) runs the
  client against the live API.
- [`docs/`](https://github.com/gradium-ai/gradium-py/tree/main/docs) is the Sphinx source of the Python documentation, with a
  [migration guide](https://github.com/gradium-ai/gradium-py/blob/main/docs/migration.rst) from 0.6. The API documentation lives
  at [docs.gradium.ai](https://docs.gradium.ai).

Run an example with [uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
uv run examples/tts_streaming.py \
    --text "Hello, this is a test of the Gradium TTS streaming API." \
    --api-key gsk_...
uv run --with sphn examples/stt_streaming.py \
    --audio test_file.mp3 \
    --api-key gsk_...
```

## Development

The package lives in `src/gradium`. With [uv](https://docs.astral.sh/uv/),
`uv sync` installs it in editable mode with the development tools.

```bash
make format       # ruff format and autofix
make lint         # ruff format --check, ruff check, ty check
make test         # unit tests, against a scripted local server
make integration  # tests against the live API, see below
make package      # build the sdist and the wheel, smoke test them
make doc          # build the documentation in docs/_build/html
```

`make integration` calls the real API: it takes its credentials from the
environment like the client does (`GRADIUM_API_KEY`, `GRADIUM_ACCESS_TOKEN`,
or `GRADIUM_PROVIDER_UID` for a workload identity, as in CI) and spends a few
credits. Set `GRADIUM_BASE_URL` to test another
deployment. `make package` leaves the distributions in `dist/`.
