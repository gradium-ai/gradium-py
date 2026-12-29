Migrating from 0.6 to 0.7
=========================

.. note::

   **Version 0.8: credentials take one argument.** ``GradiumClient`` and
   ``GradiumApiClient`` no longer take ``api_key=``, and ``headers=`` refuses
   ``Authorization`` and ``x-api-key``. Pass credentials as ``auth=``:

   ==============================================  ========================================================
   Before                                          After
   ==============================================  ========================================================
   ``api_key=ApiKey("gd_...")``                    ``auth=ApiKeyAuth(ApiKey("gd_..."))``
   ``headers={"Authorization": "Bearer ..."}``     ``auth=AccessTokenAuth(AccessToken("..."))``
   ``headers={"Authorization": "Api-Key ..."}``    ``auth=HeaderAuth({"Authorization": "Api-Key ..."})``
   ==============================================  ========================================================

   Without ``auth``, ``GradiumClient`` still reads ``GRADIUM_API_KEY``,
   ``GRADIUM_ACCESS_TOKEN`` or ``GRADIUM_PROVIDER_UID``, in this order.

Version 0.7 splits the library in two layers and replaces the dictionaries
of 0.6 with dataclasses. Most code needs a mechanical change: build a setup
instead of a dict, read attributes instead of keys. This page lists every
difference, with the old and the new form side by side.

The two layers
--------------

* ``gradium`` is the high-level client. ``pip install gradium`` still gives
  you everything the 0.6 package did, and the ``gradium`` command.
* ``gradium.api`` mirrors the HTTP and WebSocket API. ``GradiumClient`` is
  built on it, and ``client.api`` is the
  :class:`~gradium.api.GradiumApiClient` it uses. Use it for the endpoints
  ``GradiumClient`` does not wrap.

Setups are dataclasses
----------------------

A setup is a dataclass, and the fields you leave out are not sent. The
scalars are ``NewType`` wrappers from ``gradium.types`` (``VoiceId``,
``AudioFormat``, ``LanguageCode``, ``Seconds``, ``Count``, ...). Plain
strings still work at runtime, a type checker asks for the wrapper.

.. code-block:: python

   # 0.6
   result = await client.tts(
       setup={"voice_id": "YTpq7expH9539ERJ", "output_format": "wav"},
       text="Hello",
   )

   # 0.7
   from gradium import TTSSetup
   from gradium.types import AudioFormat, VoiceId

   result = await client.tts(
       TTSSetup(
           voice_id=VoiceId("YTpq7expH9539ERJ"),
           output_format=AudioFormat("wav"),
       ),
       "Hello",
   )

``json_config`` stays a dictionary:
``TTSSetup(voice_id=..., json_config={"padding_bonus": 2.0})``.

Results are dataclasses
-----------------------

Every result and message is a dataclass.

.. code-block:: python

   # 0.6
   remaining = credits["remaining_credits"]
   voice_id = voice["uid"]

   # 0.7
   remaining = credits.remaining_credits
   voice_id = voice.uid

Streams
-------

* ``stream._text_with_timestamps`` is now ``stream.text_with_timestamps``.
* ``stream._stream``, which yielded raw dictionaries, is replaced by
  ``stream.iter_events()``. It yields ``AudioChunk`` (with the decoded audio
  in ``.audio``) for audio and the response dataclass of the message for the
  rest, so use ``isinstance`` in place of ``msg["type"]``.

.. code-block:: python

   # 0.6
   async for msg in stream._stream:
       if msg["type"] == "text":
           print(msg["text"])

   # 0.7
   from gradium import stt

   async for event in stream.iter_events():
       if isinstance(event, stt.TextResponse):
           print(event.text)

Speech-to-text pieces
~~~~~~~~~~~~~~~~~~~~~

``iter_text()`` yields a piece as soon as it is recognized, with
``stop_s=None``. The result of the buffered ``client.stt()`` has ``stop_s``
filled in from the ``end_text`` messages of the server; 0.6 reported
``stop_s == start_s``.

Realtime connections
--------------------

``client.tts_realtime(**setup)`` takes a setup object. The messages you
receive are ``AudioChunk`` (decoded audio in ``.audio``) or response
dataclasses. The classes moved from ``gradium.stream.Tts``, ``Stt`` and
``S2s`` to ``gradium.realtime.TTSRealtime``, ``STTRealtime`` and
``S2SRealtime``.

.. code-block:: python

   # 0.6
   async with client.tts_realtime(voice_id="...", output_format="pcm") as tts:
       async for msg in tts:
           if msg["type"] == "audio":
               play(base64.b64decode(msg["audio"]))

   # 0.7
   from gradium import AudioChunk

   setup = TTSSetup(
       voice_id=VoiceId("..."), output_format=AudioFormat("pcm")
   )
   async with client.tts_realtime(setup) as tts:
       async for event in tts:
           if isinstance(event, AudioChunk):
               play(event.audio)

Module-level functions are gone
-------------------------------

``gradium.voices.get(client, ...)``, ``gradium.usages.get(client)``,
``gradium.speech.tts(client, ...)`` and their siblings no longer exist. Call
the methods of ``GradiumClient``:

==============================================  ====================================
0.6                                             0.7
==============================================  ====================================
``gradium.voices.get(client)``                  ``client.voice_list()``
``gradium.voices.get(client, voice_uid)``       ``client.voice_get(voice_uid)``
``gradium.voices.create(client, ...)``          ``client.voice_create(...)``
``gradium.voices.update(client, ...)``          ``client.voice_update(...)``
``gradium.voices.delete(client, ...)``          ``client.voice_delete(...)``
``gradium.voices.generate(client, ...)``        ``client.voice_generate(...)``
``gradium.voices.embedding_get(client, ...)``   ``client.voice_embedding_get(...)``
``gradium.voices.tts(client, ...)``             ``client.voice_tts(...)``
``gradium.voices.from_embedding(client, ...)``  ``client.voice_from_embedding(...)``
``gradium.usages.get(client)``                  ``client.credits()``
``gradium.usages.summary(client)``              ``client.usage_summary()``
``gradium.speech.tts(client, ...)``             ``client.tts(...)``
``gradium.speech.stt(client, ...)``             ``client.stt(...)``
==============================================  ====================================

Voices
------

* ``client.voice_get()`` without an id no longer lists the voices. Use
  ``client.voice_list()``.
* ``client.voice_delete()`` returns ``None``.
* ``client.voice_update()`` sends what it is given and nothing else. Pass
  ``None`` to clear a field, leave it out to keep it.
* ``client.voice_generate()`` returns a ``list[GeneratedEmbedding]`` and has no
  ``wait=`` argument. Wait with ``client.voice_embedding_wait(ids,
  timeout=..., poll_interval=...)``.

.. code-block:: python

   # 0.6
   drafts = await gradium.voices.generate(
       client, "A soft voice", language="fr", n_samples=2, wait=True
   )

   # 0.7
   drafts = await client.voice_generate(
       "A soft voice", language=LanguageCode("fr"), n_samples=Count(2)
   )
   await client.voice_embedding_wait([d.embedding_id for d in drafts])

No client-side validation
-------------------------

The client no longer checks what the server accepts. ``client.stt(setup,
audio)`` and ``client.s2s(setup, audio)`` have no ``sample_rate`` argument,
and the format and sample-rate checks are gone: the server refuses what it
does not take, and that refusal arrives as an exception.

Two checks remain, because the array cannot be encoded otherwise: an array of
samples that is not ``int16`` or floating point, or that does not have exactly
one dimension, raises ``TypeError`` or ``ValueError``.

Float samples at or beyond full scale now saturate instead of wrapping around.

Errors
------

* A server ``error`` message raises ``gradium.ServerError``, a
  ``RuntimeError`` with ``.message`` and ``.code``.
* An HTTP refusal raises ``gradium.ApiError``, an
  ``aiohttp.ClientResponseError`` with ``.status``, ``.detail`` and ``.body``.
* A connection dropped in the middle of a request raises
  ``gradium.ConnectionClosedError``.

Self-hosted deployments
-----------------------

Pass ``auth=HeaderAuth(...)`` and ``tts_route=`` to ``GradiumClient``
instead of subclassing it and overriding ``headers``:

.. code-block:: python

   client = GradiumClient(
       auth=HeaderAuth({HeaderName("Authorization"): HeaderValue("Bearer ...")}),
       base_url=BaseUrl("https://gradium.internal.example.com/api/"),
       tts_route=UrlPath("v2/speech/tts"),
   )

Given ``auth``, the client does not read the environment: a deployment that
authenticates its own way is not sent the Gradium credentials.

One-shot HTTP TTS requests now go to ``speech/tts``, the documented path,
instead of ``post/speech/tts``.

Session handling
----------------

``GradiumClient`` can be used with ``async with`` to share one HTTP session
between calls. Without it, each call opens and closes its own, as before.

Command line
------------

The commands are the same. Three behaviors changed:

* ``gradium tts`` without ``-o`` writes the audio to the standard output.
  0.6 documented this and raised an error instead.
* ``gradium stt`` has a ``--language`` option. It defaults to ``any``, which
  lets the server detect the language.
* A failure prints ``gradium: error: ...`` and exits with status 1.

New in 0.7
----------

* Pronunciation dictionaries: ``pronunciation_create``, ``pronunciation_list``,
  ``pronunciation_get``, ``pronunciation_update`` and ``pronunciation_delete``.
* Voices: ``voice_match``, ``voice_similar``, ``voice_enhance``,
  ``voice_localize``, ``voice_accents``, ``voice_embedding_list`` and
  ``voice_embedding_delete``.
* ``watermark_verify``.
* Every other endpoint, through ``client.api``.
