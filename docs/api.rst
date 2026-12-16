``gradium`` Reference
=====================

The reference of the high-level package. The data structures of the API
(setups, responses, ``schemas``, ``types``) belong to ``gradium-raw`` and are
listed in :doc:`raw_api`: ``gradium`` re-exports them as ``gradium.schemas`` and
``gradium.types``.

GradiumClient
-------------

.. autoclass:: gradium.GradiumClient
   :members:
   :special-members: __init__

Speech Requests
---------------

Each kind of speech request comes in a buffered form (``tts``, ``stt``,
``s2s``), a streamed form (``tts_stream``, ``stt_stream``, ``s2s_stream``)
and a realtime form (``tts_realtime``, ``stt_realtime``, ``s2s_realtime``).

Setups
~~~~~~

The setups are the request dataclasses of ``gradium-raw``, under another name:

* ``gradium.TTSSetup`` is :class:`gradium_raw.tts.SetupRequest`
* ``gradium.STTSetup`` is :class:`gradium_raw.stt.SetupRequest`
* ``gradium.S2SSetup`` is :class:`gradium_raw.s2s.SetupRequest`

Streams and Results
~~~~~~~~~~~~~~~~~~~

.. automodule:: gradium.speech
   :members: AudioChunk, TextWithTimestamps, TTSStream, TTSResult, STTStream, STTResult, S2SStream, S2SResult
   :no-undoc-members:

Realtime Connections
--------------------

.. automodule:: gradium.realtime
   :members: TTSRealtime, STTRealtime, S2SRealtime
   :inherited-members:

Audio Helpers
-------------

.. automodule:: gradium.audio
   :members: pcm16_bytes, pcm16_array, pcm_array
   :no-undoc-members:

Errors
------

.. automodule:: gradium.errors
   :members: GradiumError, ServerError, ConnectionClosedError, ProtocolError
   :show-inheritance:

``gradium.ApiError`` and ``gradium.DecodeError`` are the errors of
``gradium-raw``, see :doc:`raw_api`.
