"""Read-only learning workspace assembled from the current authorized snapshot."""
from sqlalchemy import select

from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.models.entities import AgentConversation
from skillsmap.repositories.database import owned_goal
from skillsmap.services.graph_service import current_graph


def _rule_learning_context(s, owner, goal_id, node_id=None, settings=None):
    goal = owned_goal(s, owner, goal_id)
    graph = current_graph(s, goal)
    if not graph:
        raise ApiFailure("NOT_FOUND", "目标还没有正式地图", 404)
    node = next((n for n in graph["nodes"] if n["node_id"] == node_id), None) if node_id else None
    if node_id and node is None:
        raise ApiFailure("NOT_FOUND", "找不到节点", 404)
    from skillsmap.services.learning_algorithm_context import algorithm_context
    context = algorithm_context(s, owner, goal, graph, settings, node_id=node_id)
    result = dict(goal_id=goal_id, goal_version=goal.goal_version, graph_version=goal.graph_version,
        **{k: context[k] for k in ("history_cutoff", "event_count", "ledger", "plan", "resources", "unmapped_events")},
        node_titles={n["node_id"]: n["title"] for n in graph["nodes"]},
        warnings=context["warnings"], decision_basis_id=context["decision_basis_id"],
        working_patch_id=None, agent_plan=None, agent_plan_stale=False,
        agent_plan_stale_reasons=[], agent_practices=[], agent_abilities=[])
    from skillsmap.services.learner_position import read
    result["learner_state"] = read(s, owner, goal, graph)
    validate(result, "LearningWorkspace")
    return result


def learning_context(s, owner, goal_id, node_id=None, settings=None):
    """Recompute locally on every read; never invokes a model or search provider."""
    from skillsmap.services.agent_workspace import (
        ability_observations, plan_staleness_reasons, saved_artifacts, working_graph,
    )
    goal = owned_goal(s, owner, goal_id)
    graph, patch_id = working_graph(s, owner, goal)
    if node_id and not any(n["node_id"] == node_id for n in (graph or {}).get("nodes", [])):
        raise ApiFailure("NOT_FOUND", "找不到节点", 404)
    from skillsmap.services.agent_resources import node_resources
    threads = list(s.scalars(select(AgentConversation).where(AgentConversation.owner_id == owner, AgentConversation.goal_id == goal_id)))
    links = node_resources(threads, graph, node_id, goal)
    artifacts = saved_artifacts(s, owner, goal_id)
    plan = artifacts["learning_plan"]
    from skillsmap.services.learning_algorithm_context import algorithm_context
    context = algorithm_context(s, owner, goal, graph, settings,
                               working_patch_id=patch_id, node_id=node_id)
    stale_reasons = plan_staleness_reasons(plan, artifacts.get("learning_plan_basis"),
        context, goal, patch_id)
    stale = bool(plan and stale_reasons)
    result = dict(goal_id=goal_id, goal_version=goal.goal_version, graph_version=goal.graph_version,
        working_patch_id=patch_id,
        **{k: context[k] for k in ("history_cutoff", "event_count", "ledger", "plan", "resources", "unmapped_events")},
        node_titles={n["node_id"]: n["title"] for n in (graph or {}).get("nodes", [])},
        decision_basis_id=context["decision_basis_id"],
        warnings=context["warnings"] + ["AI学习安排与能力证据分别保留。"],
        node_resources=links, agent_plan=plan, agent_plan_stale=stale,
        agent_plan_stale_reasons=stale_reasons,
        agent_practices=artifacts["practices"],
        agent_abilities=ability_observations(s, owner))
    from skillsmap.services.practice_review import current_reviews
    result["review_plan"] = current_reviews(threads, goal, graph, patch_id, context['history_cutoff'])
    from skillsmap.services.learner_position import read
    result["learner_state"] = read(s, owner, goal, graph)
    validate(result, "LearningWorkspace")
    return result
