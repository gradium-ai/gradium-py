Quick Start
===========

Install the package, get an API key, and run one request of each kind. Every
snippet runs inside an ``async`` function, as in the first one.

Installation
------------

.. code-block:: bash

   pip install gradium

Getting Your API Key
--------------------

Create an API key at `gradium.ai <https://gradium.ai>`_ and export it. The
client reads it from ``GRADIUM_API_KEY`` when you do not pass ``api_key``:

.. code-block:: bash

   export GRADIUM_API_KEY=gd_...

Text-to-Speech
--------------

``client.tts`` returns once the whole audio is synthesized:

.. code-block:: python

   import asyncio
   import pathlib

   from gradium import GradiumClient, TTSSetup
   from gradium.types import AudioFormat, VoiceId


   async def text_to_speech():
       client = GradiumClient()
       result = await client.tts(
           TTSSetup(
               voice_id=VoiceId("YTpq7expH9539ERJ"),
               output_format=AudioFormat("wav"),
           ),
           "Hello, this is a test of the Gradium TTS API.",
       )
       pathlib.Path("output.wav").write_bytes(result.raw_data)


   asyncio.run(text_to_speech())

The ``voice_id`` is a voice of the library (see :doc:`api_doc`) or one of
your own.

TTS Streaming
-------------

``client.tts_stream`` hands over the audio as it is generated, so playback can
start before the end of the text:

.. code-block:: python

   async def stream_tts():
       client = GradiumClient()
       stream = await client.tts_stream(
           TTSSetup(
               voice_id=VoiceId("YTpq7expH9539ERJ"),
               output_format=AudioFormat("pcm"),
           ),
           "This is streaming text-to-speech.",
       )
       async for chunk in stream.iter_bytes():
           print(f"Received {len(chunk)} bytes")

Speech-to-Text
--------------

``client.stt`` takes a recording and returns the transcript:

.. code-block:: python

   from gradium import STTSetup


   async def speech_to_text():
       client = GradiumClient()
       result = await client.stt(
           STTSetup(
               input_format=AudioFormat("wav"),
               json_config={"language": "en"},  # or "any" to detect it
           ),
           pathlib.Path("audio.wav").read_bytes(),
       )
       print(result.text)
       for piece in result.text_with_timestamps:
           print(f"{piece.start_s:.2f}s: {piece.text}")

STT Streaming
-------------

``client.stt_stream`` sends the audio while you read the transcript. The audio
can be an async iterable of chunks, from a microphone for instance:

.. code-block:: python

   async def stream_stt():
       client = GradiumClient()
       audio = pathlib.Path("audio.wav").read_bytes()
       stream = await client.stt_stream(
           STTSetup(
               input_format=AudioFormat("wav"),
               json_config={"language": "en"},
           ),
           audio,
       )
       async for piece in stream.iter_text():
           print(f"[{piece.start_s:.2f}s] {piece.text}")

Managing Voices
---------------

.. code-block:: python

   async def list_voices():
       client = GradiumClient()
       for voice in await client.voice_list(include_catalog=True):
           print(voice.uid, voice.name)

Checking Credits
----------------

.. code-block:: python

   async def check_credits():
       client = GradiumClient()
       credits = await client.credits()
       print(f"Credits remaining: {credits.remaining_credits}")

Handling Errors
---------------

A server that refuses a speech request raises ``gradium.ServerError``, an HTTP
call it refuses raises ``gradium.ApiError``:

.. code-block:: python

   import gradium


   async def handle_errors():
       client = GradiumClient()
       try:
           await client.credits()
       except gradium.ApiError as error:
           print(f"HTTP {error.status}: {error.detail}")

From the Command Line
---------------------

The package installs a ``gradium`` command:

.. code-block:: bash

   gradium tts "Hello world" -o hello.wav
   gradium stt hello.wav --language en

Next Steps
----------

* :doc:`api_doc` covers every feature: voices, pronunciation dictionaries,
  multiplexing, the voice designer, advanced options.
* :doc:`api` is the reference of the ``gradium`` package, :doc:`gradium_api` the
  one of ``gradium.api``.
* The `examples <https://github.com/gradium-ai/gradium-py/tree/main/examples>`_
  and the `Google Colab notebook
  <https://github.com/gradium-ai/gradium-py/tree/main/notebooks>`_ run against
  the live API.
