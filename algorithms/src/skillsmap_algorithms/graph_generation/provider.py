"""Model-independent safety helpers used by graph and goal algorithms.

Network transports live in the API integration layer. This package does not
construct HTTP clients or read model credentials.
"""

from __future__ import annotations

from copy import deepcopy

from collections.abc import Mapping
import re
from typing import Any


class ModelOutputError(RuntimeError):
    """Raised when a provider adapter returned malformed or unsafe output."""


_SECRET_PATTERNS = (
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
    re.compile(r"(?i)\b(api[_-]?key|password|secret|token)\s*[:=]\s*[^\s,;]+"),
)
_SENSITIVE_KEYS = {
    "api_key", "apikey", "password", "secret", "client_secret",
    "token", "access_token", "refresh_token", "authorization", "credentials",
}
_GOAL_FIELD_PATHS = frozenset({
    "spec.title", "spec.domain", "spec.purpose", "spec.current_level",
    "spec.boundary.included_topics", "spec.boundary.excluded_topics",
    "spec.boundary.target_depth", "spec.boundary.notes",
    "spec.explanation_preference",
})


def redact_secrets(value: Any) -> Any:
    """Copy data, drop credential fields and redact credential-like text."""
    if isinstance(value, Mapping):
        return {
            str(key): redact_secrets(item)
            for key, item in value.items()
            if str(key).casefold().replace("-", "_") not in _SENSITIVE_KEYS
        }
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    if isinstance(value, tuple):
        return [redact_secrets(item) for item in value]
    if isinstance(value, str):
        result = value
        for pattern in _SECRET_PATTERNS:
            result = pattern.sub("[REDACTED]", result)
        return result
    return value


def normalize_goal_field_notes(output: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize a bounded bullet-list note without changing its advice status.

    No fields are invented, no invalid ability/path/type is dropped, and the
    strict validator must still accept the resulting object. The caller can
    separately record this serialization repair; it is not semantic approval.
    """
    value = deepcopy(dict(output))
    suggestions = value.get("suggestions")
    if isinstance(suggestions, Mapping):
        notes = suggestions.get("spec.boundary.notes")
        if (isinstance(notes, list) and 0 < len(notes) <= 20
                and all(isinstance(note, str) and note.strip() for note in notes)):
            joined = "\n".join(notes)
            if len(joined) <= 2000:
                value["suggestions"] = {**suggestions, "spec.boundary.notes": joined}
    return value


def _validate_goal_field_response(output: Mapping[str, Any]) -> dict[str, Any]:
    """Reject malformed suggestions and any model claim about learner ability."""
    if set(output) - {"suggestions", "questions"}:
        raise ModelOutputError("field proposal response contains unknown fields")
    suggestions = output.get("suggestions", {})
    questions = output.get("questions", [])
    if not isinstance(suggestions, Mapping):
        raise ModelOutputError("field proposal suggestions must be an object")
    if not isinstance(questions, list) or len(questions) > 10 or any(
        not isinstance(question, str) or not question.strip() or len(question) > 500
        for question in questions
    ):
        raise ModelOutputError("field proposal questions are invalid")
    scalar_limits = {
        "spec.title": 120, "spec.domain": 160, "spec.purpose": 2000,
        "spec.boundary.notes": 2000, "spec.explanation_preference": 500,
    }
    clean_suggestions = {}
    for path, value in suggestions.items():
        if not isinstance(path, str) or path not in _GOAL_FIELD_PATHS:
            raise ModelOutputError("field proposal contains an unknown field path")
        if path == "spec.current_level":
            raise ModelOutputError("model suggestions cannot assert current ability")
        if path in {"spec.boundary.included_topics", "spec.boundary.excluded_topics"}:
            valid = (isinstance(value, list) and 0 < len(value) <= 1000
                     and all(isinstance(item, str) and item.strip() and len(item) <= 300 for item in value))
            if not valid:
                raise ModelOutputError("field proposal topic suggestions are invalid")
        elif path == "spec.boundary.target_depth":
            if not isinstance(value, str) or value not in {"basic", "application", "deep", "unspecified"}:
                raise ModelOutputError("field proposal depth suggestion is invalid")
        elif (not isinstance(value, str) or not value.strip() or len(value) > scalar_limits[path]):
            raise ModelOutputError("field proposal text suggestion is invalid")
        clean_suggestions[path] = value
    return {
        "suggestions": clean_suggestions,
        "questions": list(dict.fromkeys(question.strip() for question in questions)),
    }
