"""Goal-conditioned expected information gain under an explicit binary model.

Entropy is over a modeled capability, not measured human mastery. Observation
updates precede any feedback/learning transition; this function records no event.
"""

from __future__ import annotations

from math import log2

from .common import (ResearchInputError, bounded_items, identifier, identifiers,
                     number, object_input, probability, provenance)


def binary_entropy(p):
    p = probability(p, "probability")
    return 0.0 if p in (0.0, 1.0) else -p * log2(p) - (1 - p) * log2(1 - p)


def observation_branches(prior, *, guess, slip, reliability=1.0):
    """A coherent emission channel: unreliable observations approach random noise.

    This is an explicit experimental observation model, not a reinterpretation of
    the existing log-likelihood-weighted soft-BKT baseline or fitted parameters.
    """
    prior = probability(prior, "prior")
    guess, slip = probability(guess, "guess"), probability(slip, "slip")
    reliability = probability(reliability, "reliability")
    p_correct_known = reliability * (1 - slip) + (1 - reliability) * 0.5
    p_correct_unknown = reliability * guess + (1 - reliability) * 0.5
    p_correct = prior * p_correct_known + (1 - prior) * p_correct_unknown
    result = []
    for correct, mass, known_likelihood in ((True, p_correct, p_correct_known),
                                          (False, 1 - p_correct, 1 - p_correct_known)):
        # Impossible outcomes have no posterior contribution.
        posterior = prior * known_likelihood / mass if mass else prior
        result.append(dict(correct=correct, probability=mass, posterior=posterior))
    return result


def rank_diagnostic_checks(context):
    ctx = object_input(context)
    priors = object_input(ctx.get("priors"))
    for key, value in priors.items():
        identifier(key, "capability_id")
        probability(value, "prior")
    targets = set(identifiers(ctx.get("target_capability_ids", []), "target_capability_ids"))
    budget = number(ctx.get("minutes_remaining", 0), "minutes_remaining")
    threshold = probability(ctx.get("decision_threshold", 0.8), "decision_threshold")
    candidates = bounded_items(ctx.get("checks", []), "checks")
    seen, ranked, rejected = set(), [], []
    for check in candidates:
        check_id = identifier(check.get("check_id"), "check_id")
        if check_id in seen:
            raise ResearchInputError("duplicate check_id")
        seen.add(check_id)
        skill = identifier(check.get("capability_id"), "capability_id")
        minutes = number(check.get("minutes"), "minutes")
        if minutes <= 0:
            raise ResearchInputError("check minutes must be positive")
        if skill not in targets or skill not in priors or minutes > budget:
            rejected.append(dict(check_id=check_id, reason="outside_target_missing_prior_or_budget"))
            continue
        prior = priors[skill]
        branches = observation_branches(prior, guess=check.get("guess"),
                                        slip=check.get("slip"), reliability=check.get("reliability", 1))
        information_gain = max(0.0, binary_entropy(prior) - sum(
            branch["probability"] * binary_entropy(branch["posterior"]) for branch in branches))
        decision_change = sum(branch["probability"] for branch in branches if
                              (branch["posterior"] >= threshold) != (prior >= threshold))
        relevance = probability(check.get("goal_relevance", 1), "goal_relevance")
        # The entropy term is exact for this assumed model. The combined ranking
        # and decision threshold are declared policy choices, not calibrated risk.
        score = relevance * (information_gain + 0.25 * decision_change) / minutes
        ranked.append(dict(check_id=check_id, capability_id=skill, minutes=minutes,
                           expected_information_gain_bits=information_gain,
                           modeled_decision_change_probability=decision_change,
                           observation_branches=branches, score=score))
    ranked.sort(key=lambda x: (-x["score"], x["minutes"], x["check_id"]))
    selected = ranked[0] if ranked and ranked[0]["score"] > 1e-12 else None
    return provenance("diagnosis-binary-eig-experiment-0.1.0",
                      status="proposal_ready" if selected else "needs_input", checks=ranked,
                      selected_check=selected, rejected=rejected,
                      probability_calibration="not_verified", feedback_transition_applied=False)
