# Python Client Guide

This documentation covers the Gradium API.

This API exposes our Text-To-Speech and Speech-To-Text models, which offers low-latency, high-quality & natural sounding output and best in class accuracy.  

For issues, questions, or feature requests, please contact us at support@gradium.ai


## Features

- **Multilingual**: We currently support five languages: English (en), French (fr), German (de), Spanish (es) and Portuguese (pt) for our Text-To-Speech and Speech-To-Text with more languages to come. 
- **Low-latency**: Our servers are based in Europe and in the US, with our expected time-to-first-token is below 300ms when streaming.
- **Voice selection**: We provide a voice library, with multiple voices to choose from in different languages. You can also clone voices instantaneously using a 10'' voice sample. 

## Installation

```bash
pip install gradium
```

The package also holds `gradium.api`, a thin client that mirrors the HTTP and
WebSocket API one to one and that `GradiumClient` is built on, see
[the API client](gradium_api.rst).

## Quick Start

```python
import asyncio
import pathlib

from gradium import ApiKeyAuth, GradiumClient, TTSSetup
from gradium.types import ApiKey, AudioFormat, VoiceId


async def main():
    client = GradiumClient(auth=ApiKeyAuth(ApiKey("your-api-key")))

    result = await client.tts(
        TTSSetup(
            voice_id=VoiceId("YTpq7expH9539ERJ"),
            output_format=AudioFormat("wav"),
        ),
        "Welcome to Gradium! Transform your text into natural-sounding speech in seconds.",
    )

    pathlib.Path("welcome.wav").write_bytes(result.raw_data)


if __name__ == "__main__":
    asyncio.run(main())
```

Every snippet below runs inside an `async` function, like `main` above.

## Creating a Client

The client takes its credentials as one `auth` argument:

- `ApiKeyAuth`: an API key, sent as `x-api-key`.
- `AccessTokenAuth`: a short-lived access token, sent as
  `Authorization: Bearer` and never renewed.
- `HeaderAuth`: headers of your choosing, for a self-hosted deployment.
- `WorkloadIdentity`: access tokens got and renewed by workload identity
  federation (see below).

`headers` takes no credentials: an `Authorization` or `x-api-key` header
there is refused.

### Using API Key Directly

```python
from gradium import ApiKeyAuth, GradiumClient
from gradium.types import ApiKey

client = GradiumClient(auth=ApiKeyAuth(ApiKey("gd_your_api_key_here")))
```

### Using Environment Variable

Set the `GRADIUM_API_KEY` environment variable:

```bash
export GRADIUM_API_KEY=gd_your_api_key_here
```

Then create the client without `auth`:

```python
client = GradiumClient()
```

A workload that holds a short-lived access token instead of a key sets
`GRADIUM_ACCESS_TOKEN`. An API key is used first if there is one. The client
reads the token once, so create a new client when it expires.

### Workload Identity Federation

A workload that runs on a platform able to vouch for it (GitHub Actions,
Kubernetes, a cloud provider) does not need a stored secret. It exchanges the
identity token its platform issues for a Gradium access token, valid at most
an hour, and renews it before it expires. Which workloads get in, and as which
service account, is set up in the Gradium console as a provider and its rules.

Configured by the environment, as for a Kubernetes projected service account
token:

```bash
export GRADIUM_PROVIDER_UID=<uid of the provider>
export GRADIUM_IDENTITY_TOKEN_FILE=/var/run/secrets/tokens/gradium
```

In a GitHub Actions job with the `id-token: write` permission,
`GRADIUM_PROVIDER_UID` alone is enough: the identity token is asked of GitHub.
An API key or an access token in the environment is used first.

Or in code, with any source of identity tokens, sync or async:

```python
from gradium import GradiumClient, IdentityTokenFile, WorkloadIdentity
from gradium.types import ProviderId

identity = WorkloadIdentity(
    ProviderId("<uid of the provider>"),
    IdentityTokenFile("/var/run/secrets/tokens/gradium"),
)
client = GradiumClient(auth=identity)
```

The identity token must carry the audience the provider expects,
`https://api.gradium.ai` unless it was set up otherwise:
`GitHubActionsIdentityToken(audience=...)` asks for another one. A failed
renewal keeps the current token while it is valid; once it has expired, the
`ApiError` of the exchange (status 400 and `invalid_grant` when the identity
token is refused) reaches the caller.

### Sharing a Connection Pool

Without further ceremony, every call opens its own HTTP session and closes it
when it is done. Use the client as an async context manager to share one
session between calls:

```python
async with GradiumClient() as client:
    voices = await client.voice_list()
    credits = await client.credits()
```

### Self-Hosted Deployments

Point the client at your deployment with `base_url`. If it authenticates
requests differently from the Gradium cloud, pass its headers as `HeaderAuth`,
and `tts_route`, `stt_route` or `s2s_route` if the WebSocket endpoints live at
other paths:

```python
from gradium import HeaderAuth
from gradium.types import BaseUrl, HeaderName, HeaderValue, UrlPath

client = GradiumClient(
    auth=HeaderAuth(
        {HeaderName("Authorization"): HeaderValue("Bearer my-token")}
    ),
    base_url=BaseUrl("https://gradium.internal.example.com/api/"),
    tts_route=UrlPath("v2/speech/tts"),
)
```

Given `auth`, the client does not look at the environment: the Gradium
credentials it may hold are not sent to another party's server.

### Types

Settings and results are dataclasses. Their fields take the plain types you
expect, with the scalars that mean something (an id, a format, a duration)
wrapped in a `NewType` from `gradium.types`: `VoiceId`, `AudioFormat`,
`LanguageCode`, `Seconds`, `Count` and so on. A plain string works at runtime,
the wrapper is there so that your type checker catches an id passed where a
language was expected. The fields you leave out of a setup are not sent.

### Handling Errors

Nothing is checked on your side before a request goes out: the server refuses
what it does not accept, and the client turns that into an exception.

- `gradium.ServerError` (a `RuntimeError`): the server ended a speech request
  with an `error` message. `.message` has the reason, `.code` the WebSocket
  close code, for instance 1008 for a refused API key.
- `gradium.ApiError` (an `aiohttp.ClientResponseError`): an HTTP request, such
  as a voice or credits call, got a 4xx or 5xx answer. `.status` is the HTTP
  status, `.detail` the reason in the body, `.body` the whole body.
- `gradium.ConnectionClosedError`: the connection dropped before the request
  completed.
- `aiohttp.ClientError`: the connection could not be established.

```python
import gradium

try:
    result = await client.tts(setup, "Hello!")
except gradium.ServerError as error:
    print(f"The server refused the request: {error.message} ({error.code})")
except gradium.ConnectionClosedError:
    print("The connection dropped, try again.")

try:
    voice = await client.voice_get(VoiceId("unknown"))
except gradium.ApiError as error:
    print(f"HTTP {error.status}: {error.detail}")
```

## Text-to-Speech (TTS)

### Basic Usage

```python
from gradium import TTSSetup
from gradium.types import AudioFormat, ModelName, VoiceId

result = await client.tts(
    TTSSetup(
        model_name=ModelName("default"),
        voice_id=VoiceId("YTpq7expH9539ERJ"),
        output_format=AudioFormat("wav"),
    ),
    "Hello, world!",
)

with open("output.wav", "wb") as f:
    f.write(result.raw_data)

print(f"Sample rate: {result.sample_rate}")
print(f"Request ID: {result.request_id}")
```

### Setup Parameters

- **`model_name`**: The TTS model to use (default: `"default"`)
- **`voice_id`**: The voice id of the voice to be used. The voice id can be found in the voice library section of this documentation or in the studio.
- **`output_format`**: Audio format of the output data (supported: `"pcm"`,
  `"wav"`, `"opus"`, ...)
- **`json_config`**: Advanced model settings, see [Advanced Options](#advanced-options).
- **`pronunciation_id`**: A pronunciation dictionary to apply, see [Pronunciation Dictionaries](#pronunciation-dictionaries).

The setup also has `voice`, `voice_emb`, `close_ws_on_eos`, `client_req_id`,
`retry_for_s` and `log_level` fields, which follow the API reference.

When using `"pcm"` output format, the audio will adhere to the following
specifications:
- **Sample Rate**: 48000 Hz (48kHz)
- **Format**: PCM (Pulse Code Modulation)
- **Bit Depth**: 16-bit signed integer
- **Channels**: Single channel (mono)
- **Chunk Size**: 3840 samples per chunk (80ms at 48kHz)

When using the `"wav"` output format, the audio chunks are in WAV format,
at 48kHz, 16-bit signed integer mono.

When using the `"opus"` output format, the audio chunks use the Opus codec
wrapped in an Ogg container.

Alternative output formats include `"ulaw_8000"`, `"alaw_8000"`, `"pcm_8000"`,
`"pcm_16000"`, and `"pcm_24000"`.


### Streaming TTS

The TTS can be used in a streaming fashion. The first chunks of audio will be
available as soon as they are generated.

```python
stream = await client.tts_stream(
    TTSSetup(
        model_name=ModelName("default"),
        voice_id=VoiceId("LFZvm12tW_z0xfGo"),
        output_format=AudioFormat("pcm"),
    ),
    "This is a longer text that will be streamed.",
)

async for audio_chunk in stream.iter_bytes():
    print(f"Received {len(audio_chunk)} bytes")
```

A stream owns a WebSocket. Reading it to the end closes it. To stop early,
use the stream as an async context manager, or call `await stream.aclose()`.

`iter_bytes()` gives the audio only. To also get the text and the other
messages of the server, read `stream.iter_events()`: it yields an
`AudioChunk` (with the decoded audio in `.audio`) for audio, and the response
dataclass of the message for everything else.

```python
from gradium import AudioChunk, tts

async with stream:
    async for event in stream.iter_events():
        if isinstance(event, AudioChunk):
            print(f"{len(event.audio)} bytes at {event.start_s}s")
        elif isinstance(event, tts.TextResponse):
            print(f"Text: {event.text}")
```

### Using Custom Voices

```python
result = await client.tts(
    TTSSetup(
        model_name=ModelName("default"),
        voice_id=VoiceId("YTpq7expH9539ERJ"),
        output_format=AudioFormat("wav"),
    ),
    "Hello with my custom voice!",
)
```

### Output Formats

```python
# WAV format
result = await client.tts(
    TTSSetup(
        voice_id=VoiceId("YTpq7expH9539ERJ"), output_format=AudioFormat("wav")
    ),
    "Hello",
)

# PCM format: the data is sampled at 48kHz, 16-bit signed integer, mono
result = await client.tts(
    TTSSetup(
        voice_id=VoiceId("YTpq7expH9539ERJ"), output_format=AudioFormat("pcm")
    ),
    "Hello",
)

# Get numpy array from PCM
pcm_array = result.pcm()  # float32 in [-1, 1)
pcm16_array = result.pcm16()  # int16
```

`pcm()` and `pcm16()` raise a `ValueError` when the request did not ask for a
`pcm` output format.

### Flushing and Pauses

The model only generates audio when it has enough context to do so, so generally
the audio lags a few words behind the text input. The `<flush>` tag can be
used to force the model to output the audio for all the text that has been
input so far.

```python
setup = TTSSetup(
    voice_id=VoiceId("YTpq7expH9539ERJ"), output_format=AudioFormat("wav")
)
sample_text = "Hello, this is a test from the Gradium Text to Speech system. <flush> We are testing the flush."
test_audio = await client.tts(setup, sample_text)
```

Pauses can be generated by inserting a "break time" tag as show below.
The brak time is specified in seconds and should be between 0.1 and 2.0s.
The tag must be preceeded and followed by a space.

```python
sample_text = 'Hello, this is a test from the Gradium Text to Speech system. <break time="1.5s" /> We are testing the pause.'

test_audio = await client.tts(setup, sample_text)
```

### Text with Timestamps

The model also returns word-level timestamps for the generated audio.

```python
result = await client.tts(setup, "Hello, world!")

for item in result.text_with_timestamps:
    print(f"{item.text}: {item.start_s:.2f}s - {item.stop_s:.2f}s")
```

On a stream, `stream.text_with_timestamps` fills up while you read it.


### Async Generator Input

```python
async def text_generator():
    yield "Hello, "
    yield "this is "
    yield "a streaming "
    yield "example."


stream = await client.tts_stream(
    TTSSetup(
        voice_id=VoiceId("YTpq7expH9539ERJ"), output_format=AudioFormat("pcm")
    ),
    text_generator(),
)

async for chunk in stream.iter_bytes():
    pass
```

The text can be any iterable of strings, sync or async, for instance the
output of a language model. The server joins consecutive pieces with a space,
so cut them on whitespace, never inside a word.

### Pronunciation Dictionaries

Pronunciation dictionaries allow you to customize how specific words or phrases are pronounced in your TTS output. This is particularly useful for:
- Brand names, technical terms, or proper nouns
- Acronyms that should be pronounced in a specific way
- Words with non-standard pronunciations in your use case


You can create and manage pronunciation dictionaries in the Gradium Studio, on the pronunciation page, or from Python:

```python
from gradium.schemas import PronunciationRuleCreate
from gradium.types import LanguageCode

dictionary = await client.pronunciation_create(
    name="Brands",
    language=LanguageCode("en"),
    rules=[
        PronunciationRuleCreate(original="Gradium", rewrite="Gray-dee-um"),
        PronunciationRuleCreate(
            original="API", rewrite="A P I", case_sensitive=True
        ),
    ],
)
print(dictionary.uid)

dictionaries = await client.pronunciation_list(language=LanguageCode("en"))
dictionary = await client.pronunciation_get(dictionary.uid)

# `rules` replaces the whole list. Fields you leave out are kept.
await client.pronunciation_update(
    dictionary.uid,
    rules=[PronunciationRuleCreate(original="Gradium", rewrite="Gray-dee-um")],
)

await client.pronunciation_delete(dictionary.uid)
```

Once you have a dictionary and its ID, use it in your TTS requests by passing
the `pronunciation_id` field in the setup, the way you pass the `voice_id`:

```python
from gradium.types import PronunciationId

result = await client.tts(
    TTSSetup(
        voice_id=VoiceId("YTpq7expH9539ERJ"),
        output_format=AudioFormat("wav"),
        pronunciation_id=PronunciationId(
            "bb1ckYhNHCcIJjdK"
        ),  # Whatever your ID is.
    ),
    "The text you want to generate.",
)

with open("output.wav", "wb") as f:
    f.write(result.raw_data)
```

## Multiplexing

Multiplexing allows you to send multiple independent TTS requests over a single WebSocket connection. Each request is tracked independently using a unique identifier, allowing concurrent processing of multiple text inputs without opening multiple connections.

When multiplexing is enabled, each message you send to the server must include a `client_req_id` field. The server will stamp all response messages (audio chunks, metadata, etc.) with the same `client_req_id`, allowing you to match responses to their corresponding requests.

To enable multiplexing, set `close_ws_on_eos=False` in your setup. This tells the server to keep the WebSocket connection open after completing individual requests. Open the connection with `client.tts_realtime()`, which hands you the connection message by message, and send one setup per request.

```python
import asyncio
import collections
import dataclasses

from gradium import AudioChunk
from gradium.types import ClientReqId
from gradium import tts

setup = TTSSetup(
    voice_id=VoiceId("RI2y7oBdsQJmkgFF"),
    output_format=AudioFormat("wav"),
    close_ws_on_eos=False,  # Enable multiplexing
)
texts = [
    "First request. Second part, last one.",
    "Second request. Second part, last one again.",
]

async with client.tts_realtime(send_setup_on_start=False) as connection:

    async def send_loop():
        for idx, text in enumerate(texts):
            req = ClientReqId(f"req-{idx:02d}")
            await connection.send_setup(
                dataclasses.replace(setup, client_req_id=req)
            )
            await connection.send_text(text, req)
            await connection.send_eos(req)

    async def recv_loop():
        audio = collections.defaultdict(list)
        num_eos = 0
        async for msg in connection:
            if isinstance(msg, AudioChunk):
                audio[msg.client_req_id].append(msg.audio)
            elif isinstance(msg, tts.EndOfStreamResponse):
                num_eos += 1
                if num_eos == len(texts):
                    break
        return audio

    _, audio = await asyncio.gather(send_loop(), recv_loop())
    audio = {k: b"".join(v) for k, v in audio.items()}
```

The same connection works without multiplexing: leave `send_setup_on_start`
at its default and `client.tts_realtime(setup)` sends the setup when you enter
the block. Messages arrive as `AudioChunk` for audio, or as the response
dataclass of the message (`tts.ReadyResponse`, `tts.TextResponse`,
`tts.FlushedResponse`, `tts.EndOfStreamResponse`, ...), so tell them apart with
`isinstance`. An `error` message from the server raises a `ServerError`.


## Advanced Options

Some models support advanced options that can be passed using the `json_config`
field. In the Python api, this field is a dictionary mapping
string to values (either float or string).

This parameter can be used to control:
- Speed of the generated speech via the `padding_bonus` parameter.
- Stability of the generated speech via the `temp` temperature parameter.
- Voice similarity using the `cfg_coef` parameter.
- Rewrite rules using `rewrite_rules`.

**Speed Control** You can guide the speed of the model using the padding bonus
parameter. Default value is 0.0. Negative values mean that the speaker will speak
faster (values between -4.0 and -0.1) Positive values mean that the speaker will
speak slower (values between 0.1 and 4.0)

```python
sample_text = "Hello, this is a test from the Gradium Text to Speech system. We are testing the speed."

slower_audio = await client.tts(
    TTSSetup(
        voice_id=VoiceId("YTpq7expH9539ERJ"),
        output_format=AudioFormat("wav"),
        json_config={"padding_bonus": 2.0},
    ),
    sample_text,
)

faster_audio = await client.tts(
    TTSSetup(
        voice_id=VoiceId("YTpq7expH9539ERJ"),
        output_format=AudioFormat("wav"),
        json_config={"padding_bonus": -2.0},
    ),
    sample_text,
)
```

**Temperature Control** The temperature for the generation can be set with
values ranging from 0 to 1.4. A value of 0 corresponds to a deterministic
generation, while higher values lead to more diverse outputs. Default value is
0.7.

```python
setup = TTSSetup(
    voice_id=VoiceId("YTpq7expH9539ERJ"),
    output_format=AudioFormat("wav"),
    json_config={"temp": 0.3},
)

audio = await client.tts(setup, sample_text)
```

**Voice Similarity Control** The `cfg_coef` parameter can be used to control the
similarity of the generated speech to the target voice. Values range from 1.0 to
4.0. The default value is 2.0. The higher the value, the more the model
replicates the cloned voice but larger values can lead to audio artifacts.

**Rewrite Rules** The `rewrite_rules` parameter can be used to pass text
rewriting rules that are applied before the text is synthesized. The rules
should be passed as a string. More details on the rules themselves can be found
below in this document. Values such as `"en"`, `"fr"`, `"de"`, `"es"`, `"pt"`
enable all the rewriting rules for a given language.

## Voices Library

Gradium provides a selection of high-quality voices across multiple languages. Here are our voices.

### Flagship Voices


| Name | Voice ID &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;| Language | Country | Age Group | Gender | Description |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **Emma** | `YTpq7expH9539ERJ` | `en` | `us` 🇺🇸 | Adult | Feminine | A pleasant and smooth female voice ready to assist your customers and also eager to have nice conversations. |
| **Kent** | `LFZvm12tW_z0xfGo` | `en` | `us` 🇺🇸 | Adult | Masculine | A relaxed and authentic American adult voice that connects like a genuine friend. |
| **Sydney** | `jtEKaLYNn6iif5PR` | `en` | `us` 🇺🇸 | Adult | Feminine | A joyful and airy American adult voice that makes corporate training feel helpful and light.|
| **John** | `KWJiFWu2O9nMPYcR` | `en` | `us` 🇺🇸 | Adult | Masculine | A warm low-pitched American adult voice with the resonant quality of a classic radio broadcaster. |
| **Eva** | `ubuXFxVQwVYnZQhy` | `en` | `gb` 🇬🇧 | Adult | Feminine | A joyful and dynamic British adult voice ideal for lively conversations. |
| **Jack** | `m86j6D7UZpGzHsNu` | `en` | `gb` 🇬🇧 | Adult | Masculine | A pleasant British voice suited for helpful service, casual conversations, or intense narrations. |
| **Elise** | `b35yykvVppLXyw_l` | `fr` | `fr` 🇫🇷 | Adult | Feminine | A warm and smooth French adult voice ideal for friendly conversation and welcoming support. |
| **Leo** | `axlOaUiFyOZhy4nv` | `fr` | `fr` 🇫🇷 | Adult | Masculine | A warm and smooth French adult voice ideal for friendly conversation and welcoming support. |
| **Mia** | `-uP9MuGtBqAvEyxI` | `de` | `de` 🇩🇪 | Adult | Feminine | A joyful and energetic German voice perfect for professional context as well as enthusiastic discussions. |
| **Maximilian** | `0y1VZjPabOBU3rWy` | `de` | `de` 🇩🇪 | Adult | Masculine | A warm and smooth German adult voice ideal for friendly conversation and professional narration. |
| **Valentina** | `B36pbz5_UoWn4BDl` | `es` | `mx` 🇲🇽 | Adult | Feminine | A warm and engaging Mexican female voice perfect for natural storytelling and connecting like a genuine friend. |
| **Sergio** | `xu7iJ_fn2ElcWp2s` | `es` | `es` 🇪🇸 | Adult | Masculine | A warm and smooth Spanish adult voice ideal for friendly conversation and professional narration. |
| **Alice** | `pYcGZz9VOo4n2ynh` | `pt` | `br` 🇧🇷 | Adult | Feminine | A warm and smooth Brazilian female voice ideal for professional service and pleasant narration or even an enthusiastic conversation! |
| **Davi** | `M-FvVo9c-jGR4PgP` | `pt` | `br` 🇧🇷 | Adult | Masculine | An engaging and smooth Brazilian adult voice ideal for helpful service and relaxing conversations. |


### All Voices 

<details>
  <summary>View all voices</summary>

Name | voice_id | Language | Country | Perceived age | Perceived gender | Description
| :--- | :--- | :--- | :--- | :--- | :--- | :---
Eva | ubuXFxVQwVYnZQhy | en | gb | Adult | Feminine | A joyful and dynamic British adult voice ideal for lively conversations
Jack | m86j6D7UZpGzHsNu | en | gb | Adult | Masculine | A pleasant British voice suited for helpful service casual conversations or intense narrations
Emma | YTpq7expH9539ERJ | en | us | Adult | Feminine | A pleasant and smooth female voice ready to assist your customers and also eager to have nice converstations
Kent | LFZvm12tW_z0xfGo | en | us | Adult | Masculine | A relaxed and authentic American adult voice that connects like a genuine friend.
Mia | -uP9MuGtBqAvEyxI | de | de | Adult | Feminine | A joyful and energetic German voice perfect for professional context as well as enthusiastic discussions.
Maximilian | 0y1VZjPabOBU3rWy | de | de | Adult | Masculine | A warm and smooth German adult voice ideal for friendly conversation and professional narration.
Valentina | B36pbz5_UoWn4BDl | es | mx | Adult | Feminine | A warm and engaging Mexican female voice perfect for natural storytelling and connecting like a genuine friend.
Sergio | xu7iJ_fn2ElcWp2s | es | es | Adult | Masculine | A warm and smooth Spanish adult voice ideal for friendly conversation and professional narration.
Elise | b35yykvVppLXyw_l | fr | fr | Adult | Feminine | A warm and smooth French adult voice ideal for friendly conversation and welcoming support.
Leo | axlOaUiFyOZhy4nv | fr | fr | Adult | Masculine | A warm and smooth French adult voice ideal for friendly conversation and welcoming support.
Alice | pYcGZz9VOo4n2ynh | pt | br | Adult | Feminine | A warm and smooth Brazilian female voice ideal for professional service and pleasant narration or even an enthusiastic conversation!
Davi | M-FvVo9c-jGR4PgP | pt | br | Adult | Masculine | An engaging and smooth Brazilian adult voice ideal for helpful service and relaxing conversations.
Max | NoJdNY6JTz-VJLwz | en | ca | Young Adult | Masculine | A clear calm and measured male voice.
Kelly | Lxc7YlPC8ckLJA8H | en | gb | Adult | Feminine | Clear soft and measured female narration.
Arjun | -_aUUFZaJ0CT1gks | en | in | Adult | Masculine | A warm voice with a clear low-pitch and a smooth texture.
Hunter | W5htOuyiFI4Fwhxs | en | au | Adult | Masculine | A joyful and smooth Australian adult voice that keeps listeners tuned in with radio charm.
Tiffany | Eu9iL_CYe8N-Gkx_ | en | us | Young Adult | Feminine | A warm and smooth American young adult voice that greets customers with a smile you can hear.
Christina | 2H4HY2CBNyJHBCrP | en | us | Adult | Feminine | A joyful low-pitched American adult voice that handles business and service with efficiency.
Maria | KNYHZTB8ZqdAZv5Q | en | us | Adult | Feminine | A joyful high-pitched American adult voice that teaches and tutors with genuine energy.
Mark | dh0EzP6jCroK6prq | en | us | Adult | Masculine | A warm low-pitched American adult voice that resonates with professional radio quality.
Logan | XJc-Y9tkSd1UA7s4 | en | us | Young Adult | Masculine | A joyful and smooth American young adult voice that fits the energetic vibe of a gym coach.
Juan | 78zAgQK6xmExb8wS | en | us | Adult | Masculine | A joyful and smooth American adult voice that welcomes and hosts with vibrant energy.
Kaitlyn | 56DcpvEI0Gawpidh | en | us | Adult | Feminine | A warm and smooth American adult voice that offers the kindness of a helpful neighbor.
Michelle | lt88kyLfD8Mqemla | en | in | Young Adult | Feminine | A warm and smooth Indian English young adult voice for clear and friendly service.
Mary | wPx6HPbUQkaUHGhq | en | us | Adult | Feminine | A joyful high-pitched American adult voice that connects perfectly with younger audiences.
Cameron | c8BzreHTk1GG2R4z | en | us | Adult | Masculine | A steady low-pitched American adult voice ideal for tech reviews and casual explanations.
Jeremy | 9QHzSiOYUD-RzEzM | en | us | Adult | Masculine | A composed American adult voice that sounds intelligent and tech-savvy.
Jesse | hOhCtzjR-cRG4T5T | en | us | Young Adult | Masculine | A joyful high-pitched American young adult voice with a unique airy texture for character roles.
Sean | cu0XE3Cxmg_GmSJ3 | en | us | Adult | Masculine | A joyful American adult voice that brings the spirited energy of a rodeo announcer.
Charles | P0GYBrxlhTy5CC87 | en | gb | Adult | Masculine | A warm and smooth British adult voice that hosts with a classic reliable radio presence.
Olivia | kr-Om35JRqmA3Hzq | en | us | Young Adult | Feminine | A warm low-pitched American young adult voice that guides meditation with soothing calm.
Shelby | O0uTTRx5zcetDFX4 | en | us | Young Adult | Feminine | A joyful high-pitched American young adult voice that brings enthusiasm to web content.
Patrick | Z5GIOZR45ieZ8M-W | en | us | Adult | Masculine | A joyful and smooth American adult voice perfect for clear and engaging public service announcements.
Richard | HndphaVV7KTCfKQT | en | us | Adult | Masculine | A joyful high-pitched American adult voice that captures the excitement of sports commentary.
Jason | FOFDH8py3aghc5kb | en | us | Adult | Masculine | A joyful American adult voice that delivers radio content with a distinct engaging tone.
Kimberly | Abqwk2RWxlBEyv0j | en | gb | Adult | Feminine | A joyful high-pitched British adult voice that welcomes listeners with cheerful efficiency.
Timothy | v5lib8tjaosy5sxQ | en | us | Adult | Masculine | A warm low-pitched American adult voice with a nostalgic friendly resonance.
Nathan | 4NU5PqxX2BdMEtWe | en | us | Adult | Masculine | A warm and smooth American adult voice that sounds just like your friendly neighbor.
Adam | EbIA5CIcQoa6NNd2 | en | us | Adult | Masculine | A joyful and smooth American adult voice that greets the morning with radio-ready energy.
Abigail | KRo-uwfno-KcEgBM | en | us | Adult | Feminine | A warm and airy American adult voice that adds a touch of magic and empathy to any story.
Melissa | 8Tm8RKFEbnkRtkdA | en | us | Adult | Feminine | A joyful and smooth American adult voice that facilitates with upbeat enthusiasm.
Allison | yU6yxQ3e8LKRwU84 | en | us | Adult | Feminine | A joyful high-pitched American adult voice that brings high energy to training and teaching.
Kelsey | MQC0U1yWvZXrppaF | en | us | Adult | Feminine | A balanced American adult voice that fits realistic everyday service interactions.
Haley | aq7ltaIQ6ZJUY0jR | en | gb | Adult | Feminine | A confident and warm British adult voice versatile enough for e-learning support and storytelling.
Anna | PS7enm5lVZiIvEKV | en | us | Adult | Feminine | A warm and smooth American adult voice that provides comfort and supportive guidance.
Katherine | bvNlBZ3DWDoVy_Yc | en | us | Young Adult | Feminine | A warm and smooth American young adult voice that balances business professionalism with kindness.
Steven | zyLIanWKViHkc6Wp | en | gb | Adult | Masculine | A steady and smooth British adult voice that offers helpful and consistent management advice.
Brian | ptMwY_gvmFxXMmDf | en | us | Adult | Masculine | A steady American adult voice with a low-pitched tone suitable for distinct character roles.
Jose | LqFNS0u6EII7VHBx | en | us | Adult | Masculine | A warm low-pitched American adult voice that offers the reassuring guidance of a mentor.
Madison | cuXxqSrGVntdhFpZ | en | gb | Young Adult | Feminine | A warm low-pitched British young adult voice that feels like a friendly neighbor.
Dylan | d9Fl9x8luXXX7u6E | en | us | Adult | Masculine | A warm and smooth American adult voice that keeps the flow going as a DJ or host.
Rebecca | GJSxJhSTPAGIPDwy | en | us | Adult | Feminine | A warm and airy American adult voice that manages and assists with a gentle touch.
Samuel | pxKsJ_4kEMid5XpZ | en | au | Young Adult | Masculine | A warm and smooth Australian young adult voice that sounds like a friendly bartender or colleague.
Eric | knw-ddWDPNORRA4Z | en | us | Adult | Masculine | A joyful and smooth American adult voice that makes sales and service feel cheerful and easy.
Alyssa | 22YWyuFACaMHsPh5 | en | us | Young Adult | Feminine | A warm and smooth American young adult voice that adds a relatable human touch to readings.
Alexandra | 4nAcNUlNhEA_Kyjo | en | us | Adult | Feminine | A joyful and smooth American adult voice ideal for reading and hosting duties.
Jasmine | QPHuXnvRPQ57oXYy | en | us | Adult | Feminine | A joyful high-pitched American adult voice that commands the room with managerial confidence.
Benjamin | IBVzgY91NZ1IJ0oP | en | gb | Adult | Masculine | A joyful and smooth British adult voice that leads events and shows with master-of-ceremony flair.
Aaron | Ve1zknlflaRwcAQw | en | gb | Adult | Masculine | A composed and smooth British adult voice perfect for technical and IT-related explanations.
Jordan | ws0Wb0PZXl21_Bbz | en | us | Young Adult | Masculine | A joyful American young adult voice that motivates with the energy of a fitness instructor.
Christian | x69x43aS-5mVLCX2 | en | gb | Adult | Masculine | A warm and smooth British adult voice that sounds like a kind and knowledgeable scholar.
Thomas | m7fJRmVaJjG2TL1c | en | gb | Adult | Masculine | A warm and smooth British adult voice that brings an actor's versatility to conversation.
Morgan | MGiwMOFxVe4a2aSU | en | gb | Adult | Feminine | A warm and airy British adult voice that guides listeners into a state of meditation.
Cody | SqHUVuEiTPSlIB5r | en | us | Adult | Masculine | A warm and resonant American adult voice that delivers radio quality with a professional touch.
Alex | 91EdXxJDbWICDBgz | en | us | Adult | Neutral | A joyful high-pitched American adult voice that grabs attention in advertisements.
Brianna | fggSYM_FGJ30QTTl | en | us | Young Adult | Feminine | A warm and smooth American young adult voice ideal for music radio and educational content.
Kevin | J2qsArcdozbto5Hn | en | au | Adult | Masculine | A joyful Australian adult voice that engages audiences as a TV host or tutor.
Victoria | 8dBmiTurwb7KcxLY | en | us | Adult | Feminine | A warm and smooth American adult voice that conveys the reliability of a helpful colleague.
Nicole | T7UL6gmeDqqYiVe1 | en | us | Adult | Feminine | A joyful American adult voice with a sarcastic edge perfect for entertaining podcasts.
Jennifer | auZu0iT-fniQ4cJd | en | us | Adult | Feminine | A warm and smooth American adult voice that is always ready to help like a good friend.
Courtney | UX3Hi2ZmK7tT0c3G | en | gb | Adult | Feminine | A joyful high-pitched British adult voice perfect for sales and professional announcements.
Stephanie | ikbJkd83GvuyoSLb | en | us | Adult | Feminine | A joyful and smooth American adult voice that sounds like a modern relatable mom.
Kyle | CjQcj4yeIs6h0uAb | en | us | Adult | Masculine | A joyful American adult voice that wakes up the audience with morning radio energy.
Lauren | SG3KnxbSOkkrY097 | en | us | Adult | Feminine | An assertive and smooth American adult voice that fits the modern urban businesswoman persona.
Alexis | 74asmf7CXzjfopIX | en | us | Adult | Feminine | A joyful American adult voice that delivers customer service scripts with a bright distinct tone.
Megan | exG4bLr-lZ_bI0jF | en | us | Adult | Feminine | A joyful high-pitched American adult voice that mixes customer service clarity with influencer energy.
Jonathan | 4u2uvwrHdTA2gRnZ | en | us | Adult | Masculine | A joyful high-pitched American adult voice with the charm of an old-timey character actor.
Robert | gTAO-3xLZ8_WSfbm | en | us | Adult | Masculine | A warm and resonant American adult voice that brings a professional acting polish to any script.
Alexander | 8sWSyTC7byLsbHkr | en | us | Adult | Masculine | A warm low-pitched American adult voice that motivates with the resonance of a fitness coach.
Rachel | dEcrv3B8XGHoox2_ | en | gb | Adult | Feminine | A warm low-pitched British adult voice that balances professional business tones with a calming presence.
Kayla | 9VXl5t2IMagUQAzg | en | gb | Adult | Feminine | A joyful British adult voice with a precise tone ideal for automated yet friendly service.
Elizabeth | u8rA2xOF_0LRnNSb | en | us | Adult | Feminine | A consistent and smooth American adult voice that provides clear and reliable customer service.
Amanda | ZZb4X9ueHSdRlv9q | en | gb | Young Adult | Feminine | A joyful and hip British young adult voice that brings energy to podcasts and modern content.
Brittany | 3bIdO9CHnAh_pRAf | en | in | Adult | Feminine | A joyful and smooth Indian English adult voice that is perfect for friendly HR and service roles.
William | VeVmpxxbyJiWrGNG | en | au | Adult | Masculine | A joyful high-pitched Australian adult voice that sounds like an energetic high school coach.
Hannah | lP7D1y02OQFtffU3 | en | us | Young Adult | Feminine | A warm and airy American young adult voice that creates a calm atmosphere for yoga and meditation.
Anthony | 2V3TjbyQGPlkY6ON | en | au | Adult | Masculine | A joyful and smooth Australian adult voice that brings a cartoonish MC-style energy.
Justin | 6Mp6PGnaCdb-US21 | en | us | Adult | Masculine | A distinct American adult voice with a characterful tone ideal for niche roles.
James | MZWrEHL2Fe_uc2Rv | en | us | Adult | Masculine | A warm and resonant American adult voice that excels at storytelling and persuasive advertising.
David | OceLYI_PPbqsdgdV | en | gb | Young Adult | Masculine | A warm and smooth British young adult voice that captures the relaxed tone of a college student.
Ryan | AqRuVz8-e8u3BR00 | en | us | Adult | Masculine | A warm low-pitched American adult voice with a resonant rural charm for sales and storytelling.
Taylor | EfuzJVuTmw_mA7PC | en | us | Adult | Feminine | A warm and efficient American adult voice that fits perfectly for automated customer support.
Sarah | aW5dxfdkzIFCIdXc | en | us | Young Adult | Feminine | A clear American young adult voice that is precise and perfect for student-focused reading.
Joseph | MhsYZQ4bIfcDpokF | en | gb | Adult | Masculine | A warm and relatable British adult voice with a genuine blue-collar friendliness.
Samantha | mn5sS7D8kYKETZXA | en | us | Adult | Feminine | A warm and professional American adult voice that is both helpful and authoritatively managerial.
Austin | -0MuXG9RcCsuSVtb | en | us | Mature | Masculine | A warm rough-textured American mature voice that embodies the kindness of a gentle grandfather.
Daniel | apU2CMobTyu92tZj | en | au | Adult | Masculine | A joyful and smooth Australian adult voice that brings a cheerful down-to-earth vibe to any chat.
Emily | i1kmq28cO60ia35K | en | us | Young Adult | Feminine | A warm and smooth American young adult voice perfect for modern podcasting and influencing.
Brandon | 2j8TWGsIiUl4G3kj | en | us | Young Adult | Masculine | A high-pitched joyful American young adult voice that sounds like your friendliest colleague.
Tyler | Ow5IKhni2ED3Xxhl | en | gb | Adult | Masculine | A warm and smooth British adult voice that blends tech-savviness with a friendly radio persona.
Nicholas | n2Gv34jje2ZiiNzK | en | us | Adult | Masculine | A joyful American adult voice with a relatable slightly clumsy charm perfect for sitcom-style scripts.
Ashley | QZMzHBlnJRjll_71 | en | us | Adult | Feminine | A warm low-pitched American adult voice that feels like a cool supportive friend or aunt.
Joshua | bDlMqRew31ZJwrD- | en | us | Adult | Masculine | A joyful and resonant American adult voice that brings the classic energy of a radio host.
Jessica | wYY8mXKrKtwKsaXZ | en | us | Adult | Feminine | A consistent and smooth American adult voice that handles customer service with patience and clarity.
Jacob | ixaCTlZ5Xqf2XzQH | en | us | Mature | Masculine | A steady American mature voice with a unique old-timey texture for distinct conversational roles.
Christopher | fs2Qj_X2Z2WvWJSU | en | gb | Adult | Masculine | A smooth British adult voice that conveys the trustworthy tone of a reliable expert.
Matthew | X-wgJsZwQKhfebgK | en | us | Adult | Masculine | A high-pitched joyful American adult voice that pops with energy perfect for reading ads.
Michael | Mj0Pzs94jCw8oVOC | en | us | Adult | Masculine | A low-pitched casual American adult voice with a sporty vibe for conversational content.
Olivier | vMYQUSzm6GRkJX6d | fr | fr | Adult | Masculine | Friendly male voice tone is warm and welcoming.
Manon | p1fSBpcmVWngBqVd | fr | fr | Young Adult | Feminine | A gentle and warm voice with a calm and measured pace.
Jade | 3mM3xaoFjNMQa22C | fr | fr | Young Adult | Feminine | A young female speaker with a clear high-pitched and smooth voice.
Amélie | J4XbCGPYNMigXcfZ | fr | fr | Young Adult | Feminine | A friendly voice with a clear tone and pleasant pitch.
Adrien | 0LMAi0x_YVG_GLeM | fr | fr | Young Adult | Masculine | Clear smooth and moderately paced voice with a warm tone.
Sarah | -dOnYAX4N4GqSOee | fr | fr | Young Adult | Feminine | A warm and smooth French young adult voice perfect for friendly interactions and welcoming service.
Jennifer | N8xxxD_d-ZinGVI4 | fr | fr | Young Adult | Feminine | A warm and smooth French young adult voice ideal for friendly support and welcoming conversation.
Élodie | zba0owtqy4Gnewn9 | fr | fr | Adult | Feminine | A confident French adult voice that excels in corporate training compliance and narration.
Justine | TJv-kucMsUo24VQe | fr | fr | Young Adult | Feminine | A confident and upbeat French young adult voice perfect for youth brands and energetic explanations.
Océane | YE0-JPiElafJrZaC | fr | fr | Young Adult | Feminine | A polished French young adult voice designed for professional broadcasting and reporting.
Léa | QY_BJKHMElKDO12- | fr | fr | Adult | Feminine | A formal French adult voice that delivers financial reports and news with absolute precision.
Sarah | QkmUhBH4hIV2_BkY | fr | fr | Adult | Feminine | A confident and compassionate French adult voice ideal for biographies support and non-fiction.
Mathieu | D-IpHY1UI0iX9xQD | fr | fr | Adult | Masculine | An assertive and energetic French adult voice perfect for high-stakes promos and executive presentations.
Clément | twLGV8mrH_ycNpUn | fr | fr | Adult | Masculine | A confident and sincere French adult voice that lends credibility to expert topics and emotional appeals.
Julie | k1wgs3k8-wRxTJO6 | fr | fr | Adult | Feminine | A joyful and enthusiastic French adult voice that makes news and education feel fresh and engaging.
Dylan | Hdf5cdfaGrLDTD63 | fr | fr | Adult | Masculine | A sincere and emotional French adult voice that offers genuine support and relatable warmth.
Marion | 1VAVLmmbQFDw7TMn | fr | fr | Adult | Feminine | A warm and trustworthy French adult voice that shines in storytelling education and fantasy roles.
Pauline | 2AtP1urAQkZaeI2U | fr | fr | Adult | Feminine | A professional and articulate French adult voice suited for serious journalism and formal announcements.
Vincent | B09t5S64xLaKwXeW | fr | fr | Adult | Masculine | A warm and wise French adult voice perfect for historical narration and supportive guidance.
Pierre | AroCL6f1qizjiZ_a | fr | fr | Young Adult | Masculine | An energetic French young adult voice that brings a lively journalistic flair to news and updates.
Guillaume | qTA0lxFpynJdoxx7 | fr | fr | Young Adult | Masculine | A joyful and adventurous French young adult voice ideal for dynamic storytelling and sports reporting.
Romain | zpmn3GOfiU_i5QGo | fr | fr | Adult | Masculine | A warm and steady French adult voice that delivers quick instructions and interviews with clarity.
Kévin | IB53xJtufx1sbfbt | fr | fr | Adult | Masculine | A sincere and emotional French adult voice that brings depth and wisdom to narratives and heartfelt ads.
Florian | kw_VWSocR7vyA9Ty | fr | fr | Adult | Masculine | A joyful and relatable French adult voice that sounds like a friendly journalist or the guy next door.
Antoine | hx1RAC4Lqd9xyTAr | fr | fr | Adult | Masculine | A gritty and confident French adult voice perfect for intense narration and expert instruction.
Quentin | pdcyd1mLmo0fcg3O | fr | fr | Adult | Masculine | A confident and sincere French adult voice that connects effortlessly in tech explainers and documentaries.
Mélanie | xynYWquoAsrvM7UY | fr | ca | Adult | Feminine | A warm and clear Canadian French adult voice designed for friendly assistance and educational guidance.
Adam | aNiSRZ0BhQxO1FPx | fr | fr | Adult | Masculine | A warm and formal French adult voice that brings a calm professional touch to corporate communications.
Anaïs | ImBVnxSeLsdCfNIV | fr | fr | Young Adult | Feminine | A distinctive French young adult voice with a sharp tone perfect for lifestyle and character roles.
Marine | GmGF_3ETsY2Zq7_w | fr | fr | Adult | Feminine | A warm and nurturing French adult voice ideal for storytelling education and empathetic support.
Maxime | s0PhgjzOTRD5wo5L | fr | ca | Adult | Masculine | A joyful and instructional Canadian French voice that makes learning and support feel effortless.
Alexandre | HBfu9XA3QfzAG1MN | fr | ca | Adult | Masculine | A high-energy and assertive Canadian French voice perfect for fast-paced promos and clear instructions.
Camille | w9V1722uEmTkWqnR | fr | fr | Adult | Feminine | A joyful and professional French adult voice that delivers corporate and journalistic scripts with energy.
Marie | BbLb4TxdlrldgpHI | fr | fr | Adult | Feminine | A warm and professional French adult voice ideal for calm instruction and empathetic communication.
Thomas | 8nsAoui8Y5RK9PYw | fr | fr | Adult | Masculine | A confident and sincere French adult voice that drives action in commercials and educational explainers.
Chloé | rIYDMY3dLccdauWA | fr | fr | Adult | Feminine | A bright and versatile French adult voice perfect for friendly assistance education and lifestyle content.
Nicolas | mxcKXLymdLQCdlEq | fr | fr | Adult | Masculine | An assertive and warm French adult voice that brings strength and character to narration and promos.
Laura | Jlh1B0PKQJyup0sQ | fr | fr | Adult | Feminine | A helpful and clear French adult voice that excels in both educational content and empathetic service.
Amandine | NvHEAMGiPT4u8iT- | fr | fr | Adult | Feminine | A versatile and joyful French adult voice capable of shifting from warm education to playful character work.
Valentin | WWHSNJCSTm77dyGd | fr | fr | Adult | Masculine | A warm and lively French adult voice that brings a spark of genuine enthusiasm to any script.
Manu | L6OaiBybqikfCBk0 | fr | fr | Young Adult | Masculine | A pleasant voice with a low pitch and smooth texture.
Sofia | s4CzgVHP5cEkB9LD | es | es | Adult | Feminine | Soft low-pitched and smooth with a slow and measured pace.
Pablo | aCWBiYUiQ4VwW8_b | es | es | Adult | Masculine | A warm low-pitched Spanish adult voice that brings a calm smooth authority to any script.
Carlos | yPxeHKlCzaHeKd_V | es | es | Adult | Masculine | A warm and versatile Spanish adult voice that adapts seamlessly from ads to professional settings.
Adrián | r5WB0b126tlHSrku | es | mx | Young Adult | Masculine | A warm and smooth Mexican young adult voice that naturally bridges journalism and conversation.
Alberto | h39kz1iyoymcjcqh | es | es | Young Adult | Masculine | A warm Spanish young adult voice with a hosting flair perfect for media and customer engagement.
Elena | PqjKPYFyGNsg1YU- | es | es | Young Adult | Feminine | A warm and engaging Spanish young adult voice that makes journalism and education feel accessible.
Javier | wGhY_zZCoQ5gB0ce | es | ar | Adult | Masculine | A warm and smooth Argentine adult voice that delivers professional and social content with charm.
Sergio | -8ZoUJpVU98rxpv9 | es | mx | Young Adult | Masculine | An energetic Mexican young adult voice that brings a bright modern feel to customer service and ads.
David | zdE2H9vw2vcMl_Pt | es | mx | Adult | Masculine | A joyful and smooth Mexican adult voice that fits perfectly in both casual chats and formal spots.
Ana | ynR4CAbXMiOv-vGC | es | es | Young Adult | Feminine | A warm and versatile Spanish young adult voice ideal for everything from ads to professional service.
Sara | lPCVUcicz2XRaLE3 | es | es | Adult | Feminine | A warm and knowledgeable Spanish adult voice that balances journalistic clarity with conversational ease.
Marta | VAb2M8nKHlUUZBk4 | es | mx | Young Adult | Feminine | A warm and relatable Mexican young adult voice perfect for connecting with Gen Z audiences.
Daniel | R3L8t75ZEoZCPUA9 | es | es | Adult | Masculine | A confident low-pitched Spanish adult voice that commands respect in professional and service contexts.
Alejandro | eorxD0DWv--n7l3p | es | es | Young Adult | Masculine | A joyful and smooth Spanish young adult voice that adds a fresh energy to advertisements.
Cristina | Bwl2KLUPxf82_ZaJ | es | mx | Adult | Feminine | A joyful and resonant Mexican adult voice ideal for vibrant social media and character work.
Carmen | zhH3lPUo-JxmlOJT | es | co | Young Adult | Feminine | An energetic Colombian young adult voice that captures the lively spirit of a millennial streamer.
María | k2B3TJiffePxjeBn | es | co | Young Adult | Feminine | A warm and smooth Colombian young adult voice that brings a friendly touch to education and ads.
Miguel | Gijj_GPBfJVcP-FZ | es | es | Adult | Masculine | A steady Spanish adult voice with a robotic edge perfect for automated customer service.
Laura | xB86uC_i8sO2U41- | pt | br | Adult | Feminine | A smooth and pleasant voice perfect for a nice chat.
Frederico | L7890s1B44FqSiGC | pt | br | Adult | Masculine | A clear low-pitched voice spoken with a smooth texture
Eduardo | hAdJ9w9xBQkFgrRl | pt | br | Adult | Masculine | A clear low-pitched voice with a smooth texture.
Rodrigo | EzmLkNorEpZG_oNv | pt | pt | Young Adult | Masculine | A low-pitched Portuguese young adult voice that delivers information with calm confidence.
Bruna | Du_Dcv4fgXBDdubR | pt | pt | Adult | Feminine | A high-pitched energetic Portuguese adult voice perfect for engaging corporate training and narration.
Daniel | _cP-0vSYfMmzR4al | pt | br | Adult | Masculine | A joyful and dynamic Brazilian adult voice that brings excitement to radio hosting and promos.
Leonardo | YUKEEk7Y4Igsj1Ts | pt | pt | Adult | Masculine | An energetic and varied Portuguese adult voice ideal for lively radio spots and character work.
Thiago | QZtWUy8jmIroWiOu | pt | br | Adult | Masculine | A warm and versatile Brazilian adult voice that balances professional hosting with genuine kindness.
Pedro | Yee42wDKxEFHi0BS | pt | br | Young Adult | Masculine | A smooth low-pitched Brazilian young adult voice with a cool steady tone for scripts.
Matheus | wT1bHy1Vq_0Bn73I | pt | pt | Adult | Masculine | A resonant and warm Portuguese adult voice that brings authority and kindness to educational content.
Jéssica | Fmt16x6anKfMMeSx | pt | br | Adult | Feminine | A smooth Brazilian adult voice designed for clear and professional customer service.
Fernando | 8QUaJGjSFdgHkuI8 | pt | br | Young Adult | Masculine | A warm and friendly Brazilian young adult voice that sounds like the approachable guy next door.
Juliana | B6aHVROMF8FuKR07 | pt | pt | Young Adult | Feminine | A high-pitched energetic Portuguese young adult voice perfect for animated characters and lively dialogue.
Ana | 24cfpJbYGXZLE39T | pt | br | Adult | Feminine | A joyful and neighborly Brazilian adult voice that feels instantly familiar and welcoming.
Gustavo | T4yRIRCLji61Fz-N | pt | br | Adult | Masculine | A high-pitched friendly Brazilian adult voice ideal for approachable and caring roles.
Bruno | isyT17KHEj84P9w9 | pt | br | Adult | Masculine | A warm and helpful Brazilian adult voice that conveys genuine reliability and kindness.
Maria | 73lMH7Zcc411nxJz | pt | pt | Adult | Feminine | A cheerful and helpful Portuguese adult voice that brightens any conversational script.
Letícia | h6qFHXR3-bqPg_PE | pt | br | Adult | Feminine | A warm and empathetic Brazilian adult voice perfect for podcasting and supportive messaging.
Rafael | KpDAXeGeen7P9Uri | pt | pt | Adult | Masculine | A warm and friendly Portuguese adult voice ideal for relatable radio hosting and conversation.
Gabriel | 4ubKCfFxLeBg-cbl | pt | br | Adult | Masculine | An energetic and joyful Brazilian adult voice that commands attention with charismatic flair.
Lucas | AaTW_13X1yYe_OnX | pt | br | Adult | Masculine | A warm low-pitched Brazilian adult voice that adds a kind educational tone to any project.
João | YHOBjtajNBEHUI_K | pt | br | Adult | Masculine | A smooth and clear Brazilian adult voice perfect for conversational delivery.
Moritz | IIZIkBSZAmb9nFZb | de | de | Adult | Masculine | Clear low-pitched male voice with a smooth texture and a slow measured pace.
Lisa | kAoOc9Yb5EQDzA-N | de | de | Adult | Feminine | A soft and clear voice with a varied pitch.
Hans | vbg20SqFS_gBntTQ | de | at | Adult | Masculine | A calm low-pitched male delivery with a pleasant tone.
Franziska | VXA4-0_ZN4o8q3vK | de | de | Adult | Feminine | A warm and smooth German adult voice that offers deep support with kindness.
David | zyla-_bhVQtNTBdT | de | de | Adult | Masculine | A smooth German adult voice that educates with a calm low tone.
Lea | lSVEPWl_N_7MtcHe | de | de | Adult | Feminine | A warm and smooth German adult voice that teaches with a friendly approachable style.
Stefanie | hXjVvZ6oDDGQAQFj | de | de | Young Adult | Feminine | A confident and airy German young adult voice that reads with sincerity and clarity.
Tom | xq0vDziADfAmg6Uh | de | de | Adult | Masculine | An airy German adult voice that speaks publicly with a formal high pitch.
Niklas | -qKylkN2UPxd7Mmg | de | de | Adult | Masculine | A joyful and smooth German adult voice that handles customer care with formal positivity.
Michelle | fJDF4lEH590XplFv | de | de | Adult | Feminine | A joyful and smooth German adult voice that coaches with high energy and encouragement.
Jasmin | h2o5CDDhV5wE3Bwi | de | de | Adult | Feminine | A balanced and airy German adult voice that makes book reading feel light and accessible.
Dominik | ZOiGbnYdgKSBM_rH | de | de | Adult | Masculine | A balanced and smooth German adult voice designed for formal customer care.
Sabrina | dK5Glio51HTxdMu0 | de | de | Adult | Feminine | A balanced and smooth German adult voice perfect for professional book reading.
Dennis | YHkMHL6WppbXd42a | de | de | Adult | Masculine | An airy German adult voice that delivers technical information with formal grace.
Julian | LAmPTQZkwYJKRCKt | de | de | Adult | Masculine | A balanced and resonant German adult voice that coaches with a calm steady presence.
Jannik | RPw-aWdY8NBiIWeg | de | de | Adult | Masculine | A joyful and resonant German adult voice that motivates and coaches with authority.
Melanie | bauuigqCZbJFfk5q | de | de | Adult | Feminine | A warm and smooth German adult voice that brings a professional deep perspective.
Christian | WxHB2b5HxA0Kuq5u | de | de | Adult | Masculine | A joyful and smooth German adult voice that reports with energy and professionalism.
Nadine | 9O8ZawShJ7UwURjK | de | de | Adult | Feminine | A warm and smooth German adult voice that educates with journalistic precision.
Nicole | t1Y_yKjku5R46F9t | de | de | Adult | Feminine | A warm and airy German adult voice that delivers journalistic content with a kind touch.
Sebastian | KEMqb7dQlTCAEUx6 | de | de | Mature | Masculine | A steady resonant German mature voice that brings the comforting wisdom of a grandfather.
Lena | df4Al5gt14Am4Qaf | de | de | Adult | Feminine | A grounded and smooth German adult voice that reports the news with a steady tone.
Fabian | 42-EbMFThYfhVB83 | de | de | Adult | Masculine | A warm German adult voice that teaches with a high engaging energy.
Patrick | 3-pqEMoGtIq7wXtH | de | de | Adult | Masculine | A steady and smooth German adult voice that explains educational topics with journalistic clarity.
Christina | 9LhjfdN9LOrygqDi | de | de | Adult | Feminine | A warm and smooth German adult voice that offers insightful guidance with a friendly tone.
Jessica | --9DFXOPx8kJFsbe | de | de | Adult | Feminine | An airy German adult voice that delivers formal journalism with a light touch.
Jennifer | XFttJvHwReWtWQNQ | de | de | Adult | Feminine | A steady and smooth German adult voice that reports professionally and formally.
Vanessa | 8eZwfGLoSF2N0RB3 | de | de | Adult | Feminine | A warm and smooth German adult voice that engages listeners as a lively podcast host.
Maria | sz-H9BxaRaqxQ2S0 | de | de | Adult | Feminine | A relaxed and airy German adult voice that hosts podcasts with a cool vibe.
Jonas | 6tFmjkrmrdhO2bXV | de | de | Adult | Masculine | A warm German adult voice that contemplates and converses with philosophical insight.
Anna | D8iRHK1qJhqfE00v | de | de | Adult | Feminine | A balanced airy German adult voice that brings deep empathy to conversation.
Marcel | Cw79FL0p0J6UM9El | de | de | Adult | Masculine | A balanced German adult voice that handles customer care with a clear high-pitched tone.
Kevin | AySdCEnP2nqRo1WM | de | de | Adult | Masculine | A steady and smooth German adult voice that maintains a formal journalistic standard.
Tobias | uycTGmIXbw_Y83p9 | de | de | Adult | Masculine | A low-pitched German adult voice that delivers technical details with care and precision.
Daniel | H0GE4TqfCQGmpQhL | de | de | Adult | Masculine | A warm and resonant German adult voice that sounds like a friendly student peer.
Tim | -WFy9WtlQNE-dEV2 | de | de | Adult | Masculine | A steady and resonant German adult voice ideal for professional customer care interactions.
Philipp | ZsVFAOnjnEPxJVDI | de | de | Adult | Masculine | A balanced German adult voice that reads books with a smooth immersive flow.
Maximilian | H3Rh9kJcd4gZidvN | de | de | Adult | Masculine | A warm German adult voice that educates with a calm low-pitched authority.
Sarah | ApPgTz3nMHOsWxhK | de | de | Adult | Feminine | A warm low-pitched German adult voice that offers the soothing understanding of a close confidant.
Florian | XnSnbQW98he4aULg | de | de | Adult | Masculine | A warm German adult voice that delivers news with a high resonant clarity.
Katharina | AEJ61XaIaRill4cJ | de | de | Adult | Feminine | A steady low-pitched German adult voice designed for steady and engaging book reading.
Mona | T2NDxsof9FHYxgJj | de | de | Adult | Feminine | A warm and smooth German adult voice that brings a tutor's patience to any script.
Laura | wBgI9XmASQwvQ13w | de | de | Adult | Feminine | A warm German adult voice that teaches and guides with a kind high-pitched tone.
Felix | uF8PfAXrv6qU9UEM | de | de | Adult | Masculine | A smooth German adult voice perfect for straightforward journalistic reporting.
Julia | FRTqjB2TL-Ix9GXW | de | de | Adult | Feminine | A warm and conversational German adult voice that sounds like a relatable student.
Alexander | xki1DK6Ks6tuDmcb | de | de | Adult | Masculine | A warm German adult voice that reports with journalistic integrity and a resonant tone.
Lukas | 5UkFVe2B8OqLo-5R | de | de | Adult | Masculine | A low-pitched German adult voice that conveys the authority of a seasoned expert.
Jan | 1D38wv1wp-H7QcyM | de | de | Adult | Masculine | A balanced German adult voice with a high pitch ideal for clear customer care.
  

</details>

## Custom Voices

Create and manage your own custom voice clones. Custom voices are passed to TTS using the `voice_id` field (not `voice`).

### List All Custom Voices

```python
all_custom_voices = await client.voice_list()
for voice in all_custom_voices:
    print(voice.uid, voice.name)
```

`voice_list()` returns the custom voices of your organization. Pass
`include_catalog=True` to add the voices of the Gradium library, and `skip` and
`limit` to page through the result.

### Get Specific Voice

```python
voice = await client.voice_get(VoiceId("abc123def456"))
print(voice.name, voice.language)
```

### Create Custom Voice

```python
from gradium.types import LanguageCode, Seconds

voice = await client.voice_create(
    "my_voice_sample.wav",
    language=LanguageCode("en"),
    name="My Custom Voice",
    description="A voice created from my recording",
    start_s=Seconds(0.0),
)
print(voice.uid)
```

`language` is required: the voice's ISO language code.

### Update Voice

`voice_update` sends exactly what you give it. Leave a field out to keep it,
pass `None` to clear it.

```python
await client.voice_update(
    VoiceId("abc123def456"),
    name="Updated Voice Name",
    description="Updated description",
    start_s=Seconds(1.5),
    language=LanguageCode("fr"),
)

await client.voice_update(VoiceId("abc123def456"), description=None)
```

### Delete Voice

```python
await client.voice_delete(VoiceId("abc123def456"))
```

### Find Similar Voices

Find the voices that sound closest to a recording, or to a voice you already
have. Both return the matches closest first, each with its `similarity`.

```python
matches = await client.voice_match(
    "speaker.wav", language=LanguageCode("en"), top_k=Count(3)
)
for match in matches:
    print(match.voice.name, match.similarity)

similar = await client.voice_similar(
    VoiceId("abc123def456"), language=LanguageCode("en")
)
```

## Voice Designer

Design a voice from a text description instead of an audio sample. The flow has
three steps: generate draft embeddings from a prompt, preview the drafts with a
short text, then promote the one you like to a permanent voice.

### Generate Drafts

```python
from gradium.types import Count

drafts = await client.voice_generate(
    "A deep, warm male voice with a slight British accent",
    language=LanguageCode("en"),  # en | fr | es | pt | de
    n_samples=Count(4),  # 1 to 5, default 1
)
for draft in drafts:
    print(draft.embedding_id, draft.ready, draft.expires_at)
# vox_emb_x7Kp2mQ9aL4wRt8b False 2026-09-11T10:00:00Z
# ...
```

Generation is billed per sample and fails with an `ApiError` whose `status` is
402 when the account does not have enough credits. Each draft is a
`vox_emb_...` embedding computed asynchronously on the server, typically
within seconds. Drafts expire unless promoted.

Check one draft with `voice_embedding_get`:

```python
status = await client.voice_embedding_get(drafts[0].embedding_id)
print(status.ready)
```

Or let the client wait until all the drafts are ready:

```python
from gradium.types import Seconds

drafts = await client.voice_generate(
    "A soft, cheerful female voice",
    language=LanguageCode("fr"),
    n_samples=Count(2),
)
ready = await client.voice_embedding_wait(
    [draft.embedding_id for draft in drafts],
    timeout=Seconds(120.0),
    poll_interval=Seconds(1.0),
)
```

`voice_embedding_wait` raises a `TimeoutError` if a draft is not ready in time.
`voice_embedding_list()` lists the drafts of your organization and
`voice_embedding_delete(embedding_id)` removes one.

### Preview a Draft

Render a short text with a draft embedding. The result is a `TTSResult`, as
with `client.tts`, but only `raw_data` and `output_format` are filled in.

```python
from gradium.types import EmbeddingId

preview = await client.voice_tts(
    EmbeddingId("vox_emb_x7Kp2mQ9aL4wRt8b"),
    "Hello! This is what my new voice sounds like.",
    output_format=AudioFormat("wav"),  # wav | opus | pcm
)
with open("preview.wav", "wb") as f:
    f.write(preview.raw_data)
```

Previews are meant to be short and are billed as regular TTS. The API rejects
text above its length limit with a 400 error. A 404 error means the draft is
missing, expired or not ready yet.

### Promote a Draft to a Voice

```python
voice = await client.voice_from_embedding(
    EmbeddingId("vox_emb_x7Kp2mQ9aL4wRt8b"),
    name="Storyteller EN",
    description="Warm narrator voice",  # optional
)
print(voice.uid)
```

The new voice behaves like any other custom voice and never expires. Creating
it is free. A 409 error means the custom voices quota is reached, the draft is
not usable (missing, not ready or not yours), or a voice was already created
from it.

### Enhance and Localize

Two more operations make drafts out of an existing voice (or another draft).
They are handled like the drafts of `voice_generate`: wait for them, preview
them and promote the one you like.

```python
# Cleaner version of a voice.
enhanced = await client.voice_enhance(VoiceId("abc123def456"))

# The same voice speaking another language, with an accent.
accents = await client.voice_accents()  # {"fr": ["fr-FR", ...], ...}
localized = await client.voice_localize(
    VoiceId("abc123def456"),
    target_language=LanguageCode("fr"),
    accent=accents[LanguageCode("fr")][0],
)
```

## Credit Management

Credits are consumed based on the audio generated: **1 credit equals 1 character of TTS**.
One minute is approximately 750 characters, so 1h of TTS generation is approximately 45 000 characters.

### Get Credit Information

```python
credits_info = await client.credits()
print(credits_info.remaining_credits, "of", credits_info.allocated_credits)
print(credits_info.billing_period, credits_info.next_rollover_date)
```

`client.usage_summary()` reports what the API key consumed: sessions, audio
and text volumes, and credits.

## Speech-to-Text (STT)

The Speech-to-Text model converts audio input into text transcriptions, supporting real-time streaming and a semantic VAD.

### Transcribing a Recording

`client.stt` takes the whole recording, as bytes in the input format or as an
array of PCM samples, and returns the transcript once the server is done.

```python
import pathlib

from gradium import STTSetup

result = await client.stt(
    STTSetup(
        input_format=AudioFormat("wav"),
        json_config={"language": "en"},
    ),
    pathlib.Path("speech.wav").read_bytes(),
)

print(result.text)
for piece in result.text_with_timestamps:
    print(f"{piece.start_s:.2f}s - {piece.stop_s:.2f}s: {piece.text}")
```

### Basic Streaming Usage

```python
# `audio_data` is mono, 24 kHz audio as an int16 NumPy array, from a file or
# a microphone.

# Audio generator that yields audio chunks
async def audio_generator(audio_data, chunk_size=1920):
    for i in range(0, len(audio_data), chunk_size):
        yield audio_data[i : i + chunk_size]


# Create STT stream
stream = await client.stt_stream(
    STTSetup(
        model_name=ModelName("default"),
        input_format=AudioFormat("pcm"),
        json_config={"language": "en"},
    ),
    audio_generator(audio_data),
)

# Process transcription results
async for piece in stream.iter_text():
    print(piece.start_s, piece.text)
```

The audio can be a whole recording or an iterable (sync or async) of chunks,
and each chunk is either bytes in the input format or a NumPy array of samples
(`int16`, or floating point in [-1, 1]). The client sends it in the
background while you read the transcript. An array that has more than one
dimension, or that is neither `int16` nor floating point, is refused locally
with an exception. Anything else is for the server to judge.

`iter_text()` yields a piece of transcript as soon as it is recognized, so
its `stop_s` is `None` at that point. The server announces the end of each
piece a little later: `stream.text_with_timestamps` has it filled in by then,
and so has the result of `client.stt`.

### Setup Parameters

- **`model_name`**: The STT model to use (default: `"default"`)
- **`input_format`**: Audio format of the input data (supported: `"pcm"`,
  `"wav"`, `"opus"`)
- **`json_config`**: Advanced model settings, see [Advanced Options](#advanced-options-1).

When using `"pcm"` input format, the audio must adhere to the following
specifications:
- **Sample Rate**: 24000 Hz (24kHz)
- **Format**: PCM (Pulse Code Modulation)
- **Bit Depth**: 16-bit signed integer
- **Channels**: Single channel (mono)
- **Chunk Size**: Recommended 1920 samples per chunk (80ms at 24kHz)

When using `"wav"` input format, the audio must be a valid WAV file using
PCM data (so `AudioFormat` = 1 in the WAV header). Supported bits per sample
are 16, 24 and 32 bits.

When using `"opus"` input format, the audio must be some ogg wrapped opus data
stream.

### Message Types

The STT stream returns different types of messages:
- **Text Messages** (`text`): Contain transcription results together with timestamps.
- **VAD Messages** (`step`): Provide Voice Activity Detection information to determine
  when the speaker has finished speaking.

`stream.iter_events()` yields all of them, as dataclasses of `gradium.stt`:

```python
from gradium import stt

stream = await client.stt_stream(
    STTSetup(input_format=AudioFormat("pcm"), json_config={"language": "en"}),
    audio_generator(audio_data),
)
async for event in stream.iter_events():
    # Text messages containing transcription results
    if isinstance(event, stt.TextResponse):
        print(f"Transcription: {event.text}")

    # VAD (Voice Activity Detection) messages
    elif isinstance(event, stt.StepResponse):
        # Use the third prediction to detect turn completion.
        # VAD steps occur every 80ms
        inactivity_probability = event.vad[2].inactivity_prob
        print(f"Inactivity probability: {inactivity_probability}")
```

### Driving the Connection Yourself

When audio comes from a live source and you want to flush the model or keep
one connection open for the whole call, use `client.stt_realtime()`. You send
audio with `send_audio`, end the request with `send_eos` and read the
messages by iterating over the connection:

```python
async with client.stt_realtime(
    STTSetup(input_format=AudioFormat("pcm"), json_config={"language": "en"})
) as stt_connection:
    await stt_connection.send_audio(audio_data[:1920])
    await stt_connection.send_flush()  # transcribe what is buffered now
    await stt_connection.send_eos()
    async for event in stt_connection:
        if isinstance(event, stt.TextResponse):
            print(event.text)
```

### Advanced Options

Some models support advanced options that can be passed using the `json_config`
field. In the Python api, this field is a dictionary mapping
string to values (either float or string).

This parameter can be used to control:
- Stability of the generated speech via the `text` temperature parameter.
- Expected language via the `language` parameter.
- Delay to generate the text in audio frames via the `delay_in_frames` parameter.

**Temperature Control** Sets the temperature used for text generation. The
default value is 0 resulting in some greedy sampling. Higher values (up to 1)
result in more diverse outputs, in particular these can be helpful if no
text is recognized.

**Language Control** Sets the expected language of the audio. This can help
grounding the model to a specific language and improve transcription quality.
If multiple languages are expected, this can be set to the main language.

**Delay Control** Sets the delay in audio frames (80ms each) before text
is generated. Higher delays allow the model to gather more context before
generating text, which can improve quality at the cost of latency.
The allowed values are `7, 8, 10, 12, 14, 16, 20, 24, 36, 48`.

```python
setup = STTSetup(
    input_format=AudioFormat("pcm"),
    json_config={"language": "fr", "temp": 0.2, "delay_in_frames": 12},
)
```

## Speech-to-Speech (S2S)

`client.s2s` and `client.s2s_stream` take audio in and give speech out, with
the text that was spoken. They work like their text-to-speech and
speech-to-text counterparts.

```python
from gradium import S2SSetup

result = await client.s2s(
    S2SSetup(
        voice_id=VoiceId("YTpq7expH9539ERJ"),
        input_format=AudioFormat("wav"),
        output_format=AudioFormat("wav"),
        json_config={"target_language": "en"},
    ),
    pathlib.Path("bonjour.wav").read_bytes(),
)
print(result.text)
pathlib.Path("hello.wav").write_bytes(result.raw_data)
```

## Watermark Verification

Check whether a recording was generated by Gradium:

```python
verdict = await client.watermark_verify("suspicious.wav")
print(verdict.generated_by_gradium, verdict.confidence)
```

## Other Endpoints

`GradiumClient` wraps the endpoints most applications use. The others are on
`client.api`, a [`GradiumApiClient`](gradium_api.rst) with one method per endpoint.
For instance, to hand a short-lived token to a browser so that it can open a
WebSocket without your API key:

```python
token = await client.api.generate_temp_token()
print(token.token, token.expires_at)
```
