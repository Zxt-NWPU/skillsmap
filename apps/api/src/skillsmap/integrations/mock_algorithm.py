"""Deterministic demo fixture provider, not member B's domain algorithms."""

import uuid
from skillsmap.core.errors import new_id, ApiFailure


def node(id, title, kind):
    return dict(
        node_id=id,
        title=title,
        description="演示结构，需由真实算法与用户打磨。",
        kind=kind,
        scope=dict(
            capability_id=None,
            coverage=[title],
            depth="unspecified",
            context="模拟演示",
        ),
        evidence_refs=[],
    )


def edge(source, target, relation):
    return dict(
        edge_id=new_id(),
        source_id=source,
        target_id=target,
        relation=relation,
        requirement="optional" if relation == "application" else "required",
        prerequisite_group=None,
        evidence_refs=[],
    )


class MockAlgorithmAdapter:
    method_version = "mock-fixture-v1"

    def propose(self, payload):
        goal = payload["goal"]
        graph = payload["graph"]
        kind = payload["kind"]
        operations = []
        if kind == "initial":
            labels = [
                "基础概念",
                "基础练习",
                "核心方法",
                "工具入门",
                "综合理解",
                goal["spec"]["title"],
                "项目应用",
                "继续深入",
                "跨领域应用",
            ]
            kinds = [
                "foundation",
                "foundation",
                "topic",
                "topic",
                "topic",
                "goal",
                "application",
                "application",
                "application",
            ]
            nodes = [
                node(
                    str(uuid.uuid5(uuid.UUID(goal["goal_id"]), str(i))), title, kinds[i]
                )
                for i, title in enumerate(labels)
            ]
            edges = [
                edge(nodes[a]["node_id"], nodes[b]["node_id"], r)
                for a, b, r in [
                    (0, 2, "prerequisite"),
                    (1, 3, "prerequisite"),
                    (2, 4, "prerequisite"),
                    (3, 4, "prerequisite"),
                    (4, 5, "prerequisite"),
                    (5, 6, "application"),
                    (5, 7, "application"),
                    (5, 8, "application"),
                ]
            ]
            for i, label in enumerate(["概念与术语", "示例与实践", "自查与复习"]):
                child = node(
                    str(uuid.uuid5(uuid.UUID(goal["goal_id"]), "detail-" + str(i))),
                    label,
                    "detail",
                )
                edges.append(edge(nodes[5]["node_id"], child["node_id"], "composition"))
                nodes.append(child)
            operations = [{"op": "add_node", "value": n} for n in nodes] + [
                {"op": "add_edge", "value": e} for e in edges
            ]
        elif kind in ("expand", "manual"):
            parent = payload["node_id"]
            if not graph or parent not in [n["node_id"] for n in graph["nodes"]]:
                raise ApiFailure("NOT_FOUND", "找不到要细分的节点", 404)
            labels = (
                ["局部概念", "具体例子", "练习检验"]
                if kind == "expand"
                else [payload["instruction"][:200]]
            )
            for label in labels:
                item = node(new_id(), label, "detail")
                operations.extend(
                    [
                        {"op": "add_node", "value": item},
                        {
                            "op": "add_edge",
                            "value": edge(parent, item["node_id"], "composition"),
                        },
                    ]
                )
        elif kind == "rollback":
            target = payload["target_graph"]
            old_nodes = {n["node_id"]: n for n in graph["nodes"]}
            new_nodes = {n["node_id"]: n for n in target["nodes"]}
            operations = [
                {"op": "remove_edge", "edge_id": e["edge_id"]} for e in graph["edges"]
            ]
            operations += [
                {"op": "remove_node", "node_id": id}
                for id in old_nodes.keys() - new_nodes.keys()
            ]
            operations += [
                {"op": "update_node" if id in old_nodes else "add_node", "value": n}
                for id, n in new_nodes.items()
            ]
            operations += [{"op": "add_edge", "value": e} for e in target["edges"]]
        else:
            raise ApiFailure("VALIDATION_FAILED", "当前阶段尚未实现此修订方式")
        removed = [op["node_id"] for op in operations if op["op"] == "remove_node"]
        return dict(
            goal_id=goal["goal_id"],
            base_goal_version=goal["goal_version"],
            base_graph_version=graph["graph_version"] if graph else 0,
            kind=kind,
            operations=operations,
            sources=[],
            source_versions=[],
            node_mappings=[],
            reason="用户请求的模拟候选，接受后才保存正式图",
            validation=dict(
                structural="passed",
                semantic="passed",
                issues=["仅演示结构；不是领域正确性评价"],
            ),
            content_status="mock",
            warnings=["演示算法；尚未连接成员B算法及核验来源"],
            orphaned_node_ids=removed,
            method_version=self.method_version,
        )
