"""Two-step receding-horizon planning with bounded explicit outcome branches.

Supported sets inside rollout are hypothetical model states, never trusted
learner evidence. Host authorization and public graph validation remain separate.
"""

from __future__ import annotations

from math import isclose

from .common import (ResearchInputError, bounded_items, identifier, identifiers,
                     number, object_input, probability, provenance)


def _action(raw, universe):
    action_id = identifier(raw.get("action_id"), "action_id")
    needs = set(identifiers(raw.get("requires_all", []), "requires_all"))
    groups = raw.get("requires_any", [])
    if not isinstance(groups, list) or len(groups) > 32:
        raise ResearchInputError("requires_any must be bounded OR groups")
    any_groups = [set(identifiers(group, "requires_any group")) for group in groups]
    if any(not group for group in any_groups):
        raise ResearchInputError("empty OR prerequisite group")
    if not needs.union(*any_groups).issubset(universe):
        raise ResearchInputError("prerequisite IDs outside declared universe")
    outcomes = bounded_items(raw.get("outcomes", []), "outcomes", limit=4)
    if not outcomes:
        raise ResearchInputError("explicit outcome model required")
    branches = []
    outcome_ids = set()
    for outcome in outcomes:
        outcome_id = identifier(outcome.get("outcome_id"), "outcome_id")
        additions = set(identifiers(outcome.get("adds", []), "adds"))
        if outcome_id in outcome_ids or not additions.issubset(universe):
            raise ResearchInputError("duplicate outcome or undeclared capability")
        outcome_ids.add(outcome_id)
        branches.append(dict(outcome_id=outcome_id, adds=additions,
                             probability=probability(outcome.get("probability"), "outcome probability")))
    if not isclose(sum(x["probability"] for x in branches), 1.0, abs_tol=1e-9):
        raise ResearchInputError("outcome probabilities must sum to one")
    return dict(action_id=action_id, needs=needs, any_groups=any_groups, outcomes=branches,
                minutes=number(raw.get("minutes"), "minutes"),
                calls=number(raw.get("model_calls", 0), "model_calls"),
                nodes=number(raw.get("new_nodes", 0), "new_nodes"),
                risk=probability(raw.get("risk_proxy", 0), "risk_proxy"))


def _feasible(action, state, remaining, risk_limit):
    return (action["needs"].issubset(state) and all(group & state for group in action["any_groups"])
            and action["risk"] <= risk_limit
            and all(action[key] <= remaining[key] for key in ("minutes", "calls", "nodes")))


def plan_two_steps(context, *, horizon=2):
    ctx = object_input(context)
    if type(horizon) is not int or horizon not in (1, 2):
        raise ResearchInputError("supported horizons are one and two")
    universe = set(identifiers(ctx.get("capability_ids", []), "capability_ids"))
    targets = set(identifiers(ctx.get("target_ids", []), "target_ids"))
    state = set(identifiers(ctx.get("supported_ids", []), "supported_ids"))
    if not targets or not (targets | state).issubset(universe):
        raise ResearchInputError("nonempty targets and state must use declared IDs")
    budgets = object_input(ctx.get("budgets"))
    remaining = {key: number(budgets.get(key, 0), key) for key in ("minutes", "calls", "nodes")}
    width = ctx.get("beam_width", 12)
    if type(width) is not int or not 1 <= width <= 16:
        raise ResearchInputError("beam_width must be between 1 and 16")
    penalty = number(ctx.get("cost_penalty", 0.02), "cost_penalty")
    risk_penalty = number(ctx.get("risk_penalty", 0.1), "risk_penalty")
    risk_limit = probability(ctx.get("risk_limit", 1), "risk_limit")
    actions = [_action(x, universe) for x in bounded_items(ctx.get("actions", []), "actions")]
    if len({x["action_id"] for x in actions}) != len(actions):
        raise ResearchInputError("duplicate action_id")
    evaluated = 0

    def immediate(action, old_state):
        progress = sum(x["probability"] * len((x["adds"] - old_state) & targets)
                       for x in action["outcomes"]) / len(targets)
        return progress - penalty * action["minutes"] - risk_penalty * action["risk"]

    def shortlist(current, available, excluded):
        eligible = [x for x in actions if x["action_id"] not in excluded and _feasible(x, current, available, risk_limit)]
        eligible.sort(key=lambda x: (-immediate(x, current), x["action_id"]))
        return eligible[:width], len(eligible) > width

    first, truncated = shortlist(state, remaining, set())
    ranked = []
    for action in first:
        future_budget = {key: remaining[key] - action[key] for key in remaining}
        expected_future = 0.0
        branch_choices = []
        for outcome in action["outcomes"] if horizon == 2 else []:
            if outcome["probability"] == 0:
                continue
            future_state = state | outcome["adds"]
            options, clipped = shortlist(future_state, future_budget, {action["action_id"]})
            truncated = truncated or clipped
            evaluated += len(options)
            # Stopping is always a zero-cost feasible alternative.
            best = max(options, key=lambda x: (immediate(x, future_state), x["action_id"]), default=None)
            value = max(0.0, immediate(best, future_state)) if best else 0.0
            expected_future += outcome["probability"] * value
            branch_choices.append(dict(outcome_id=outcome["outcome_id"], probability=outcome["probability"],
                                       next_action_id=best["action_id"] if best and value > 0 else None,
                                       utility=value, remaining_budgets=future_budget.copy()))
        total = immediate(action, state) + expected_future
        ranked.append(dict(action_id=action["action_id"], expected_utility_proxy=total,
                           first_step_utility=immediate(action, state), branches=branch_choices))
    ranked.sort(key=lambda x: (-x["expected_utility_proxy"], x["action_id"]))
    chosen = ranked[0] if ranked and ranked[0]["expected_utility_proxy"] > 0 else None
    method = "bounded-two-step-rule-mpc-0.1.0" if horizon == 2 else "same-model-one-step-greedy-0.1.0"
    return provenance(method, status="proposal_ready" if chosen else "blocked",
                      selected_action=chosen, candidates=ranked, horizon=horizon, beam_width=width,
                      search_truncated=truncated, evaluated_second_step_actions=evaluated,
                      execute_first_step_only=True, transition_model="caller_declared_uncalibrated",
                      hypothetical_states_only=True, optimality_claim=False)


def plan_one_step(context):
    """Research comparator sharing candidate pool, transition model and constraints."""
    return plan_two_steps(context, horizon=1)
