``gradium.api`` Reference
=========================

``gradium.api`` mirrors the HTTP and WebSocket API of Gradium. Import it when
you want exactly what goes over the wire, or reach it from the high-level
client as ``client.api``.

The subpackage holds to a few rules:

* One method of :class:`~gradium.api.GradiumApiClient` per endpoint, named
  after the operation of the API reference.
* One frozen dataclass per request, message and response, with the names and
  fields of the API.
* The scalars that mean something are ``NewType`` wrappers from
  :mod:`gradium.api.types`. Plain values work at runtime, a type checker asks
  for the wrapper.
* Nothing is validated before it is sent: the server judges every request.
* A request field left out is :data:`~gradium.api.UNSET` and is not sent.
  ``None`` is sent as ``null``. The ``extra`` field of a request carries keys
  this subpackage does not know, and the ``extra`` of a response holds the ones
  the server added since.

Example
-------

.. code-block:: python

   import asyncio

   from gradium.api import ApiKeyAuth, GradiumApiClient, decode_audio, tts
   from gradium.api.types import ApiKey, AudioFormat, VoiceId


   async def main():
       auth = ApiKeyAuth(ApiKey("gd_..."))
       async with GradiumApiClient(auth=auth) as client:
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

.. autoclass:: gradium.api.GradiumApiClient
   :members:
   :special-members: __init__

Credentials
-----------

.. automodule:: gradium.api.auth
   :members: Auth, ApiKeyAuth, AccessTokenAuth, HeaderAuth

Streams
-------

.. automodule:: gradium.api.streams
   :members: WebSocketStream, HttpStream

Request Markers and Audio
-------------------------

.. autodata:: gradium.api.UNSET
   :no-value:

.. autoclass:: gradium.api.Unset

.. autofunction:: gradium.api.encode_audio

.. autofunction:: gradium.api.decode_audio

Text-to-Speech Messages
-----------------------

.. automodule:: gradium.api.tts
   :members: SetupRequest, TextRequest, PostRequest, ReadyResponse, FlushedResponse
   :no-undoc-members:

Speech-to-Text Messages
-----------------------

.. automodule:: gradium.api.stt
   :members: SetupRequest, FlushRequest, ReadyResponse, TextResponse, EndTextResponse, StepResponse, VadPrediction, FlushedResponse
   :no-undoc-members:

Speech-to-Speech Messages
-------------------------

.. automodule:: gradium.api.s2s
   :members: SetupRequest, ReadyResponse
   :no-undoc-members:

Messages Shared by the Speech Endpoints
---------------------------------------

The audio, log, error and end-of-stream messages are the same on every speech
endpoint. They are also available from :mod:`gradium.api.tts`,
:mod:`gradium.api.stt` and :mod:`gradium.api.s2s`.

.. automodule:: gradium.api.messages
   :members: AudioRequest, EndOfStreamRequest, AudioResponse, SpokenTextResponse, LogResponse, ErrorResponse, EndOfStreamResponse, UnknownResponse
   :no-undoc-members:

HTTP Endpoint Schemas
---------------------

.. automodule:: gradium.api.schemas
   :members:
   :no-undoc-members:

Types
-----

.. automodule:: gradium.api.types
   :members:

Errors
------

.. automodule:: gradium.api.errors
   :members:
   :show-inheritance:
