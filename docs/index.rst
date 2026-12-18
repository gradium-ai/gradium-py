Gradium Python Client
=====================

The Gradium Python library is an async client of the Gradium API: speech
synthesis, speech recognition, speech-to-speech, voice management and usage
tracking. It ships as two packages.

``gradium``
   The client most applications want. Buffered, streamed and realtime speech
   requests, audio as bytes or NumPy arrays, errors as exceptions, and the
   ``gradium`` command line tool.

``gradium-api``
   A thin layer over the HTTP and WebSocket API, one method per endpoint and
   one dataclass per message, with the names and fields of the API reference.
   It validates nothing and keeps no state. ``gradium`` is built on it, and
   you can use it alone when you want full control of what goes over the
   wire.

Installation
------------

.. code-block:: bash

   pip install gradium

This installs ``gradium-api`` too. To get only the API client:

.. code-block:: bash

   pip install gradium-api

Quick Example
-------------

.. code-block:: python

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

Where to Go Next
----------------

Start with :doc:`quickstart` to run each kind of request once, then use
:doc:`api_doc` as the guide to every feature. If you used version 0.6 or
earlier, :doc:`migration` lists what changed.

.. toctree::
   :maxdepth: 2
   :caption: Getting started

   quickstart
   migration

.. toctree::
   :maxdepth: 2
   :caption: Guides

   api_doc
   faq
   rewriting_rules

.. toctree::
   :maxdepth: 2
   :caption: Wire protocols

   websocket_protocols
   post_tts_description

.. toctree::
   :maxdepth: 2
   :caption: Reference

   api
   gradium_api

Links
-----

* `GitHub Repository <https://github.com/gradium-ai/gradium-py>`_
* `Gradium Website <https://gradium.ai>`_
* `API Documentation <https://docs.gradium.ai>`_

Indices and tables
==================

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
