"""Validation and provenance shared only by experimental internal protocols."""

from __future__ import annotations

from collections.abc import Mapping
from math import isfinite


class ResearchInputError(ValueError):
    """Malformed research input; no production state has been changed."""


def number(value, name, *, minimum=0.0, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ResearchInputError(f"{name} must be finite numeric data")
    if value < minimum or (maximum is not None and value > maximum):
        raise ResearchInputError(f"{name} outside permitted range")
    return float(value)


def probability(value, name):
    return number(value, name, maximum=1.0)


def identifier(value, name):
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ResearchInputError(f"{name} must be a nonempty stable identifier")
    return value


def identifiers(value, name, *, limit=256):
    if not isinstance(value, list) or len(value) > limit:
        raise ResearchInputError(f"{name} must be a bounded list")
    result = [identifier(item, name) for item in value]
    if len(set(result)) != len(result):
        raise ResearchInputError(f"duplicate {name}")
    return result


def object_input(value):
    if not isinstance(value, Mapping):
        raise ResearchInputError("context must be an object")
    return value


def bounded_items(value, name, *, limit=64):
    if not isinstance(value, list) or len(value) > limit or any(not isinstance(x, Mapping) for x in value):
        raise ResearchInputError(f"{name} must contain at most {limit} objects")
    return value


def provenance(method, **fields):
    return dict(method_version=method, experimental=True, proposal_only=True,
                write_performed=False, model_calls=0, learning_effect_verified=False,
                **fields)
