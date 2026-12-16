"""Encoding of the audio carried by the WebSocket messages."""

import base64

from .types import Base64Audio


def encode_audio(audio: bytes) -> Base64Audio:
    """Encode audio bytes for the `audio` field of a message."""
    return Base64Audio(base64.b64encode(audio).decode("ascii"))


def decode_audio(audio: Base64Audio) -> bytes:
    """Decode the `audio` field of a message."""
    return base64.b64decode(audio)
