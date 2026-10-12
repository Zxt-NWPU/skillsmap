"""Legacy advice projection backed by the same authorized snapshot as the workspace."""
from skillsmap.core.contracts import validate
from skillsmap.core.errors import timestamp
from skillsmap.repositories.database import owned_goal
from skillsmap.services.graph_service import current_graph


def advice(s, owner, goal_id, settings=None):
    goal = owned_goal(s, owner, goal_id)
    graph = current_graph(s, goal)
    from skillsmap.services.learning_algorithm_context import algorithm_context
    context = algorithm_context(s, owner, goal, graph, settings, rank_all_resources=bool(graph))
    value = dict(goal_id=goal.id, goal_version=goal.goal_version, graph_version=goal.graph_version,
        history_cutoff=context.get("history_cutoff", timestamp()),
        decision_basis_id=context["decision_basis_id"],
        summary="尚无正式地图，请先生成并审阅候选。", states=[], actions=[], resources=[],
        unmapped_event_ids=[], warnings=[])
    if graph:
        ledger = context["ledger"]
        origins = context.get("origins", {})
        value["states"] = [dict(node_id=item["node_id"], status=item["evidence_status"],
            event_refs=list(dict.fromkeys(origins.get(ref, ref) for ref in item.get("event_refs", []))))
            for item in ledger.get("current_graph_targets", [])]
        value["unmapped_event_ids"] = list(dict.fromkeys(
            origins.get(item.get("event_id"), item.get("event_id"))
            for item in context.get("unmapped_events", []) if item.get("event_id")))
        actions = context.get("plan", {}).get("actions", [])
        value["actions"] = [dict(action_id=item["action_id"], kind=item["kind"],
            node_id=item.get("target_node_id"), reason=item.get("reason", "")) for item in actions[:20]]
        source_index = {item["source_id"]: item for item in graph.get("sources", [])}
        resources = []
        for item in context.get("resources", []):
            resource = item.get("resource", {})
            source = source_index.get(resource.get("resource_id"), {})
            resources.append(dict(node_id=item.get("node_id") or item.get("target_node_id"),
                resource_id=resource.get("resource_id"), title=resource.get("title", source.get("title", "")),
                url=resource.get("url", source.get("url", "")),
                reason=item.get("reason") or "来自当前授权地图的资料匹配；不证明内容质量或学习收益。"))
        value["resources"] = [item for item in resources if item["node_id"] and item["resource_id"]][:3000]
        if value["actions"]:
            titles = {n["node_id"]: n["title"] for n in graph["nodes"]}
            first = value["actions"][0]
            value["summary"] = "下一步建议：" + titles.get(first["node_id"], first["kind"]) + "。" + first["reason"]
        else:
            value["summary"] = "当前没有可执行建议，请核对目标范围、先修条件和能力证据。"
        value["warnings"] = list(context.get("warnings", []))
        value["warnings"].extend(["学习自述与独立验证分开；未映射范围保留未知。",
                                  "资源排序是匹配建议，不证明课程质量或学习收益。"])
        if graph.get("goal_version") != goal.goal_version:
            value["warnings"].append("地图依据旧目标边界；请先修订地图。")
            value["actions"] = []
            value["summary"] = "目标边界已更新，请先重新审阅地图。"
    validate(value, "LearningAdvice")
    return value
