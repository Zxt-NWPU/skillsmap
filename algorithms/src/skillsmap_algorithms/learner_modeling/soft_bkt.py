"""Optional uncalibrated soft-evidence BKT calculations for learner modeling."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping


_CONFIG = Path(__file__).resolve().parents[4] / "algorithms" / "configs" / "memory-soft-bkt.json"


def load_default_config() -> dict[str, Any]:
    with _CONFIG.open(encoding="utf-8") as stream:
        return json.load(stream)


def update_probability(prior: float, correct: bool, reliability: float, config: Mapping[str, Any]) -> float:
    """Apply a reliability-weighted observation and then a BKT transition."""
    for name, value in (("prior", prior), ("reliability", reliability)):
        if not isinstance(value, (int, float)) or not 0.0 <= value <= 1.0:
            raise ValueError(f"{name} must be between 0 and 1")
    guess = float(config["guess"])
    slip = float(config["slip"])
    transition = float(config["transition"])
    if not all(0.0 < value < 1.0 for value in (guess, slip)) or not 0.0 <= transition <= 1.0:
        raise ValueError("guess/slip must be in (0, 1) and transition in [0, 1]")

    if reliability == 0.0 or prior in {0.0, 1.0}:
        posterior = prior
    else:
        log_likelihood_ratio = (
            math.log((1.0 - slip) / guess)
            if correct
            else math.log(slip / (1.0 - guess))
        )
        log_odds = math.log(prior / (1.0 - prior)) + reliability * log_likelihood_ratio
        if log_odds >= 0:
            posterior = 1.0 / (1.0 + math.exp(-log_odds))
        else:
            odds = math.exp(log_odds)
            posterior = odds / (1.0 + odds)
    return posterior + (1.0 - posterior) * transition


def update_sequence(observations: list[Mapping[str, Any]], config: Mapping[str, Any]) -> float:
    """Update only on caller-vetted assessment observations."""
    probability = float(config["initial_mastery"])
    for observation in observations:
        probability = update_probability(
            probability,
            bool(observation["correct"]),
            float(observation["reliability"]),
            config,
        )
    return probability
