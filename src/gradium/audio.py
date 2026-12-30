"""Conversion between numpy arrays and the PCM audio of the API.

The API carries PCM audio as 16-bit signed little-endian mono samples. These
helpers only turn arrays into those bytes and back: whether a sample rate or a
format suits a request is for the server to say.
"""

from collections.abc import AsyncIterable, AsyncIterator, Iterable
from typing import Any, TypeAlias

import numpy as np
import numpy.typing as npt

AudioInput: TypeAlias = bytes | bytearray | memoryview | npt.NDArray[Any]
"""A chunk of audio: encoded bytes, or an array of PCM samples."""

BYTES_CHUNK_SIZE = 4096
"""Size of the chunks a `bytes` recording is sent in."""

SAMPLES_CHUNK_SIZE = 1920
"""Size of the chunks an array of samples is sent in: 80 ms at 24 kHz."""


def pcm16_bytes(samples: npt.NDArray[Any]) -> bytes:
    """Encode an array of samples as 16-bit little-endian PCM.

    Args:
        samples: One channel of audio. An `int16` array is taken as is. A
            floating point array is taken to be in [-1.0, 1.0]: it is scaled
            to the 16-bit range, and what falls outside is clipped.

    Raises:
        TypeError: If the array is neither `int16` nor floating point.
        ValueError: If the array does not have exactly one dimension, as
            there is then no telling how its channels are laid out.
    """
    if samples.ndim != 1:
        raise ValueError(
            f"audio array must have one dimension, got {samples.ndim}"
        )
    if np.issubdtype(samples.dtype, np.floating):
        # float16 rounds the positive limit up to 1.0, which would wrap
        # to -32768. Clip before scaling so even large finite inputs saturate.
        samples = samples.astype(
            np.result_type(samples.dtype, np.float32), copy=False
        )
        samples = np.clip(samples, -1.0, 32767.0 / 32768.0)
        samples = (samples * 32768.0).astype("<i2")
    elif samples.dtype != np.int16:
        raise TypeError(
            f"audio array must be int16 or floating point, got {samples.dtype}"
        )
    return samples.astype("<i2", copy=False).tobytes()


def to_bytes(audio: AudioInput) -> bytes:
    """The bytes to send for a chunk of audio."""
    if isinstance(audio, np.ndarray):
        return pcm16_bytes(audio)
    return bytes(audio)


def pcm16_array(data: bytes) -> npt.NDArray[np.int16]:
    """Decode 16-bit little-endian PCM into an `int16` array."""
    return np.frombuffer(data, dtype="<i2").astype(np.int16, copy=False)


def pcm_array(data: bytes) -> npt.NDArray[np.float32]:
    """Decode 16-bit little-endian PCM into a `float32` array in [-1, 1)."""
    return pcm16_array(data).astype(np.float32) / 32768.0


async def chunks(
    audio: AudioInput | Iterable[AudioInput] | AsyncIterable[AudioInput],
) -> AsyncIterator[bytes]:
    """Yield the chunks to send for a recording or a stream of audio.

    A whole recording (bytes or an array) is cut into chunks. An iterable is
    taken to be chunked already and is sent chunk for chunk.
    """
    if isinstance(audio, np.ndarray):
        for start in range(0, len(audio), SAMPLES_CHUNK_SIZE):
            yield pcm16_bytes(audio[start : start + SAMPLES_CHUNK_SIZE])
    elif isinstance(audio, bytes | bytearray | memoryview):
        data = bytes(audio)
        for start in range(0, len(data), BYTES_CHUNK_SIZE):
            yield data[start : start + BYTES_CHUNK_SIZE]
    elif isinstance(audio, AsyncIterable):
        async for chunk in audio:
            yield to_bytes(chunk)
    else:
        for chunk in audio:
            yield to_bytes(chunk)
