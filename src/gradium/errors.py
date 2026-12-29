"""Errors raised by the high level client.

The ones of `gradium.api` still apply underneath and are re-exported here:
`ApiError` for an HTTP request the server refuses, `DecodeError` for a payload
that does not have the documented shape, and the errors of aiohttp for
anything that goes wrong with the connection.
"""

from .api import ApiError, DecodeError
from .api.types import ClientReqId, CloseCode

__all__ = [
    "ApiError",
    "ConnectionClosedError",
    "CredentialsError",
    "DecodeError",
    "GradiumError",
    "ProtocolError",
    "ServerError",
]


class GradiumError(RuntimeError):
    """Base class of the errors raised by this package."""


class ServerError(GradiumError):
    """The server ended a speech request with an `error` message.

    Attributes:
        message: The reason given by the server.
        code: The WebSocket close code that goes with it, e.g. 1008 for a
            refused API key.
        client_req_id: The request the error is about, on a multiplexed
            connection.
    """

    def __init__(
        self,
        message: str,
        code: CloseCode | None = None,
        client_req_id: ClientReqId | None = None,
    ) -> None:
        super().__init__(f"{message} ({code})" if code is not None else message)
        self.message = message
        self.code = code
        self.client_req_id = client_req_id


class ConnectionClosedError(GradiumError):
    """The connection was closed before the speech request completed.

    Attributes:
        code: The WebSocket close code, when there is one.
        reason: The reason sent with the close code, when there is one.
    """

    def __init__(
        self, code: CloseCode | None = None, reason: str | None = None
    ) -> None:
        super().__init__(
            "connection closed before the end of the request"
            f" (code {code}): {reason or 'no reason given'}"
        )
        self.code = code
        self.reason = reason


class CredentialsError(GradiumError):
    """There are no credentials to authenticate with, e.g. the platform a
    workload runs on gives it no identity token."""


class ProtocolError(GradiumError):
    """The server sent a message that has no place at this point of a
    request, e.g. anything but `ready` in answer to a setup."""
