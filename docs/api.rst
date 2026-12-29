``gradium`` Reference
=====================

The reference of the high-level package. The data structures of the API
(setups, responses, ``schemas``, ``types``) belong to ``gradium.api`` and are
listed in :doc:`gradium_api`: ``gradium`` re-exports them as ``gradium.schemas`` and
``gradium.types``.

GradiumClient
-------------

.. autoclass:: gradium.GradiumClient
   :members:
   :special-members: __init__

Credentials
-----------

.. automodule:: gradium.auth
   :members: auth_from_env, WorkloadIdentity, IdentityTokenFile, GitHubActionsIdentityToken, workload_identity_from_env

``ApiKeyAuth``, ``AccessTokenAuth``, ``HeaderAuth`` and the ``Auth`` protocol
are those of :mod:`gradium.api.auth`, re-exported by ``gradium`` and
``gradium.auth``.

Speech Requests
---------------

Each kind of speech request comes in a buffered form (``tts``, ``stt``,
``s2s``), a streamed form (``tts_stream``, ``stt_stream``, ``s2s_stream``)
and a realtime form (``tts_realtime``, ``stt_realtime``, ``s2s_realtime``).

Setups
~~~~~~

The setups are the request dataclasses of ``gradium.api``, under another name:

* ``gradium.TTSSetup`` is :class:`gradium.api.tts.SetupRequest`
* ``gradium.STTSetup`` is :class:`gradium.api.stt.SetupRequest`
* ``gradium.S2SSetup`` is :class:`gradium.api.s2s.SetupRequest`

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
   :members: GradiumError, ServerError, ConnectionClosedError, CredentialsError, ProtocolError
   :show-inheritance:

``gradium.ApiError`` and ``gradium.DecodeError`` are the errors of
``gradium.api``, see :doc:`gradium_api`.
