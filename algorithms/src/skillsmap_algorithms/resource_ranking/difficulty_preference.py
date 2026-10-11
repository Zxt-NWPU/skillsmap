"""Small, deterministic difficulty adjustment for resource match scores.

Difficulty preference is a secondary fit signal, not evidence of resource
quality or a replacement for target/foundation matching. The fixed +0.04
bonus is deliberately below every single component weight used by the current
matcher (0.10 or greater). Other known difficulty levels receive no penalty:
a preference is a ranking nudge, not an exclusion rule. The bonus is clamped
to the match-score range.
"""

from __future__ import annotations

import math
from numbers import Real
from typing import Any


METHOD_VERSION = "resource-difficulty-preference-additive-0.1.0"
DIFFICULTIES = frozenset({"beginner", "intermediate", "advanced", "unknown"})
_KNOWN_DIFFICULTIES = frozenset({"beginner", "intermediate", "advanced"})
_MAX_DIFFICULTY_ADJUSTMENT = 0.04


def _normalise_difficulty(value: Any, *, allow_none: bool = False) -> str | None:
    if value is None and allow_none:
        return None
    if not isinstance(value, str):
        raise ValueError("difficulty values must be strings")
    normalised = value.strip().casefold()
    if allow_none and normalised in {"", "unknown"}:
        return None
    if normalised not in DIFFICULTIES:
        raise ValueError(f"unsupported difficulty value: {normalised or '<empty>'}")
    return normalised


def adjust_difficulty_score(
    base_score: float,
    resource_difficulty: str,
    preferred_difficulty: str | None,
) -> dict[str, Any]:
    """Return a new internal score record adjusted for an explicit preference.

    ``base_score`` must be finite and in ``[0, 1]``. ``None``, a blank string,
    or ``"unknown"`` means no usable user preference and preserves the score.
    A resource with unknown difficulty also preserves the score; its difficulty
    fit remains ``None`` rather than receiving an inferred match.

    Invalid scores or non-empty, unsupported difficulty values raise
    ``ValueError``. Inputs are scalar values and are never mutated.
    """
    if isinstance(base_score, bool) or not isinstance(base_score, Real):
        raise ValueError("base_score must be a finite number in [0, 1]")
    try:
        score = float(base_score)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("base_score must be a finite number in [0, 1]") from exc
    if not math.isfinite(score) or not 0.0 <= score <= 1.0:
        raise ValueError("base_score must be a finite number in [0, 1]")

    resource_level = _normalise_difficulty(resource_difficulty)
    preferred_level = _normalise_difficulty(preferred_difficulty, allow_none=True)

    fit: float | None = None
    nominal_adjustment = 0.0
    if preferred_level is None:
        status = "no_preference"
        reason = "未设置有效难度偏好，沿用原分"
    elif resource_level == "unknown":
        status = "resource_difficulty_unknown"
        reason = "资料难度未知，不推断适配"
    elif resource_level == preferred_level:
        status = "matched"
        fit = 1.0
        nominal_adjustment = _MAX_DIFFICULTY_ADJUSTMENT
        reason = "资料难度符合偏好"
    else:
        status = "mismatched"
        # Keep the pre-existing API's descriptive fit scale for known but
        # different levels; the explicit status disambiguates this partial fit.
        fit = 0.5
        reason = "资料难度不符合偏好，不扣基础分"

    final_score = min(1.0, max(0.0, score + nominal_adjustment))
    applied_adjustment = final_score - score
    if nominal_adjustment > 0 and applied_adjustment == 0:
        reason += "，原分已达上限"

    return {
        "match_score": final_score,
        "base_score": score,
        "difficulty_fit": fit,
        "difficulty_status": status,
        "resource_difficulty": resource_level,
        "preferred_difficulty": preferred_level,
        "difficulty_adjustment": applied_adjustment,
        "reason": reason,
        "method_version": METHOD_VERSION,
    }
