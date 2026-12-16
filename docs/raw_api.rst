``gradium_raw`` Reference
=========================

``gradium-raw`` mirrors the HTTP and WebSocket API of Gradium. Install it on
its own with ``pip install gradium-raw`` when you want exactly what goes over
the wire, or reach it from the high-level client as ``client.raw``.

The package holds to a few rules:

* One method of :class:`~gradium_raw.GradiumRawClient` per endpoint, named
  after the operation of the API reference.
* One frozen dataclass per request, message and response, with the names and
  fields of the API.
* The scalars that mean something are ``NewType`` wrappers from
  :mod:`gradium_raw.types`. Plain values work at runtime, a type checker asks
  for the wrapper.
* Nothing is validated before it is sent: the server judges every request.
* A request field left out is :data:`~gradium_raw.UNSET` and is not sent.
  ``None`` is sent as ``null``. The ``extra`` field of a request carries keys
  this package does not know, and the ``extra`` of a response holds the ones
  the server added since.

Example
-------

.. code-block:: python

   import asyncio

   from gradium_raw import GradiumRawClient, decode_audio, tts
   from gradium_raw.types import ApiKey, AudioFormat, VoiceId


   async def main():
       async with GradiumRawClient(api_key=ApiKey("gd_...")) as client:
           credits = await client.get_credits()
           print(credits.remaining_credits)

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

Client
------

.. autoclass:: gradium_raw.GradiumRawClient
   :members:
   :special-members: __init__

Streams
-------

.. automodule:: gradium_raw.streams
   :members: WebSocketStream, HttpStream

Request Markers and Audio
-------------------------

.. autodata:: gradium_raw.UNSET
   :no-value:

.. autoclass:: gradium_raw.Unset

.. autofunction:: gradium_raw.encode_audio

.. autofunction:: gradium_raw.decode_audio

Text-to-Speech Messages
-----------------------

.. automodule:: gradium_raw.tts
   :members: SetupRequest, TextRequest, PostRequest, ReadyResponse, FlushedResponse
   :no-undoc-members:

Speech-to-Text Messages
-----------------------

.. automodule:: gradium_raw.stt
   :members: SetupRequest, FlushRequest, ReadyResponse, TextResponse, EndTextResponse, StepResponse, VadPrediction, FlushedResponse
   :no-undoc-members:

Speech-to-Speech Messages
-------------------------

.. automodule:: gradium_raw.s2s
   :members: SetupRequest, ReadyResponse
   :no-undoc-members:

Messages Shared by the Speech Endpoints
---------------------------------------

The audio, log, error and end-of-stream messages are the same on every speech
endpoint. They are also available from :mod:`gradium_raw.tts`,
:mod:`gradium_raw.stt` and :mod:`gradium_raw.s2s`.

.. automodule:: gradium_raw.messages
   :members: AudioRequest, EndOfStreamRequest, AudioResponse, SpokenTextResponse, LogResponse, ErrorResponse, EndOfStreamResponse, UnknownResponse
   :no-undoc-members:

HTTP Endpoint Schemas
---------------------

.. automodule:: gradium_raw.schemas
   :members:
   :no-undoc-members:

Types
-----

.. automodule:: gradium_raw.types
   :members:

Errors
------

.. automodule:: gradium_raw.errors
   :members:
   :show-inheritance:
