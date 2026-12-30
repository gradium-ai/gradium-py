"""Base classes of the API data structures and their JSON conversion.

Requests and responses are frozen dataclasses whose fields are the JSON keys
of the API. The conversion does not validate anything: values are passed
through as they are, and it is the server that judges a request.

Two things make the dataclasses as expressive as the JSON they stand for:

- `UNSET` marks a request field that is left out of the payload, which is
  not the same as sending `null`.
- `extra` holds the keys this package does not know. On a request they are
  sent with the rest, so a new server option can be used before this package
  names it. On a response they are the fields the server added since.
"""

import dataclasses
import enum
import functools
import types
import typing
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Final, TypeVar

from .errors import DecodeError


class Unset(enum.Enum):
    """Type of `UNSET`, the marker of a field left out of a request."""

    UNSET = "UNSET"

    def __repr__(self) -> str:
        return "UNSET"

    def __bool__(self) -> bool:
        return False


UNSET: Final = Unset.UNSET

EXTRA_FIELD: Final = "extra"


@dataclasses.dataclass(frozen=True, kw_only=True)
class Request:
    """Something sent to the server: a body, a query or a WebSocket message.

    Attributes:
        extra: Additional keys to send, merged over the named fields.
    """

    extra: Mapping[str, Any] = dataclasses.field(default_factory=dict)


@dataclasses.dataclass(frozen=True, kw_only=True)
class Response:
    """Something received from the server.

    Attributes:
        extra: The keys of the payload that have no field in the dataclass.
    """

    extra: Mapping[str, Any] = dataclasses.field(default_factory=dict)


def encode(value: Any) -> Any:
    """Turn a request into the JSON value to send.

    Fields set to `UNSET` are left out, `None` is sent as `null`, and the
    `extra` keys are merged over the named fields.
    """
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        payload: dict[str, Any] = {}
        for field in dataclasses.fields(value):
            if field.name == EXTRA_FIELD:
                continue
            item = getattr(value, field.name)
            if item is not UNSET:
                payload[field.name] = encode(item)
        payload.update(encode(getattr(value, EXTRA_FIELD, {})))
        return payload
    if isinstance(value, Mapping):
        return {
            key: encode(item)
            for key, item in value.items()
            if item is not UNSET
        }
    if isinstance(value, Sequence) and not isinstance(
        value, str | bytes | bytearray
    ):
        return [encode(item) for item in value]
    return value


T = TypeVar("T")
Decoder = Callable[[Any], Any]


def _identity(value: Any) -> Any:
    return value


def _decoder_for(hint: Any) -> Decoder:
    """Build the decoder of a type hint.

    Only containers and dataclasses need work: scalars are returned as they
    are, and so is any value whose shape is not the expected one.
    """
    origin = typing.get_origin(hint)

    if origin is typing.Union or origin is types.UnionType:
        decoders = [
            _decoder_for(arg)
            for arg in typing.get_args(hint)
            if arg is not type(None) and arg is not Unset
        ]
        decoders = [d for d in decoders if d is not _identity]
        if not decoders:
            return _identity
        inner = decoders[0]
        return lambda value: None if value is None else inner(value)

    if origin in (list, Sequence):
        (item_hint,) = typing.get_args(hint) or (Any,)
        item = _decoder_for(item_hint)
        if item is _identity:
            return _identity
        return lambda value: (
            [item(v) for v in value] if isinstance(value, list) else value
        )

    if origin in (dict, Mapping):
        args = typing.get_args(hint)
        item = _decoder_for(args[1]) if len(args) == 2 else _identity
        if item is _identity:
            return _identity
        return lambda value: (
            {k: item(v) for k, v in value.items()}
            if isinstance(value, dict)
            else value
        )

    if isinstance(hint, type) and dataclasses.is_dataclass(hint):
        return lambda value: (
            decode(hint, value) if isinstance(value, dict) else value
        )

    return _identity


def _is_nullable(hint: Any) -> bool:
    """Whether a field of type `hint` can hold None."""
    if hint is Any or hint is None or hint is type(None):
        return True
    origin = typing.get_origin(hint)
    if origin is typing.Union or origin is types.UnionType:
        return any(_is_nullable(arg) for arg in typing.get_args(hint))
    return False


class _Field(typing.NamedTuple):
    name: str
    decoder: Decoder
    required: bool
    """The field has no default: the payload must have it."""
    null_is_missing: bool
    """The field has a default and cannot hold None: `null` takes the
    default, as a missing key does."""


@functools.cache
def _plan(cls: type) -> tuple[tuple[_Field, ...], bool]:
    """The fields of `cls`, and whether it has an `extra` field."""
    hints = typing.get_type_hints(cls)
    fields = []
    has_extra = False
    for field in dataclasses.fields(cls):  # ty: ignore[invalid-argument-type]
        if field.name == EXTRA_FIELD:
            has_extra = True
            continue
        hint = hints[field.name]
        required = (
            field.default is dataclasses.MISSING
            and field.default_factory is dataclasses.MISSING
        )
        fields.append(
            _Field(
                name=field.name,
                decoder=_decoder_for(hint),
                required=required,
                null_is_missing=not required and not _is_nullable(hint),
            )
        )
    return tuple(fields), has_extra


def decode(cls: type[T], payload: Any) -> T:
    """Build a response dataclass from a decoded JSON object.

    Keys without a field go to `extra`. A missing key takes the default of
    its field, and so does `null` in a field that cannot hold None, e.g. a
    list.

    Raises:
        DecodeError: If `payload` is not an object, or lacks a field that has
            no default.
    """
    if not isinstance(payload, dict):
        raise DecodeError(
            f"expected a JSON object for {cls.__name__}, "
            f"got {type(payload).__name__}",
            payload=payload,
        )
    fields, has_extra = _plan(cls)
    kwargs: dict[str, Any] = {}
    known: set[str] = set()
    for field in fields:
        if field.name in payload:
            known.add(field.name)
            value = payload[field.name]
            if value is None and field.null_is_missing:
                continue
            kwargs[field.name] = field.decoder(value)
        elif field.required:
            raise DecodeError(
                f"{cls.__name__} is missing the field `{field.name}`",
                payload=payload,
            )
    if has_extra and len(payload) > len(known):
        kwargs[EXTRA_FIELD] = {
            key: value for key, value in payload.items() if key not in known
        }
    return cls(**kwargs)
