"""Errors raised by the raw client.

The transport is aiohttp, and its errors (`aiohttp.ClientError`) reach the
caller untouched: connection failures, a refused WebSocket handshake, a
timeout. `ApiError` joins that family for the responses the server refuses.
"""

import json
from typing import Any

import aiohttp

from .types import HttpStatus


class GradiumRawError(Exception):
    """Base class of the errors raised by this package."""


class ApiError(GradiumRawError, aiohttp.ClientResponseError):
    """The server answered an HTTP request with a 4xx or 5xx status.

    Attributes:
        status: HTTP status code.
        message: The reason given by the server when its body has one,
            otherwise the HTTP reason phrase.
        body: The response body, as text.
        headers: The response headers.
    """

    def __init__(
        self,
        response: aiohttp.ClientResponse,
        body: str,
    ) -> None:
        self.body = body
        detail = self.detail
        aiohttp.ClientResponseError.__init__(
            self,
            response.request_info,
            response.history,
            status=response.status,
            message=(
                detail if isinstance(detail, str) else response.reason or body
            ),
            headers=response.headers,
        )

    @property
    def http_status(self) -> HttpStatus:
        return HttpStatus(self.status)

    @property
    def detail(self) -> Any:
        """The `detail` (or legacy `error`) of a JSON error body.

        A string for most errors, a list of validation errors for a 422.
        None when the body is not a JSON object or has neither key.
        """
        try:
            parsed = json.loads(self.body)
        except ValueError:
            return None
        if not isinstance(parsed, dict):
            return None
        return parsed.get("detail", parsed.get("error"))


class DecodeError(GradiumRawError):
    """A payload from the server does not have the shape the API documents.

    Attributes:
        payload: What was received.
    """

    def __init__(self, message: str, *, payload: Any) -> None:
        super().__init__(message)
        self.payload = payload


class WebSocketError(GradiumRawError, aiohttp.ClientError):
    """The WebSocket connection failed while reading."""
