"""Server messages the tests script their fake server with."""

TTS_READY = {
    "type": "ready",
    "request_id": "req-tts",
    "model_name": "default",
    "sample_rate": 48000,
    "frame_size": 3840,
}
STT_READY = {
    "type": "ready",
    "request_id": "req-stt",
    "model_name": "default",
    "sample_rate": 24000,
    "frame_size": 1920,
    "delay_in_frames": 10,
}
LOW_CREDITS = {
    "code": "low_credits",
    "message": "Top up to avoid interruptions.",
}
"""A notice, as the `notices` of a `ready` message carry it."""
LOG = {
    "type": "log",
    "level": "warning",
    "message": "unused json_config keys: tmep",
}
END_OF_STREAM = {"type": "end_of_stream"}
