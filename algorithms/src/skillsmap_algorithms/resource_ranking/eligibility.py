"""Access admission rules for supplied resource candidates.

This module intentionally does not validate ResourceCandidate structure. The
existing resource-ranking validator owns that job; this helper only makes a
conservative decision from an explicit access state.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


ACCESS_UNREACHABLE = "access_unreachable"


def resource_access_rejection(resource: Any) -> str | None:
    """Return a stable rejection reason only for an explicit unreachable state.

    ``reachable`` and ``unverified`` remain eligible under this rule. Missing,
    null, malformed, or unrecognized states produce no access conclusion and
    return ``None``; callers must still run the existing structure validator.
    This function never probes URLs or changes the supplied resource.
    """
    if not isinstance(resource, Mapping):
        return None
    if resource.get("verification_status") == "unreachable":
        return ACCESS_UNREACHABLE
    return None
