"""Map authorized business snapshots to member B's proposal-only modules."""

from copy import deepcopy
import sys

from skillsmap.core.config import ROOT
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure, new_id


def _modules():
    # Both applications live in this monorepo; do not require shell-specific PYTHONPATH.
    source = str(ROOT / "algorithms/src")
    if source not in sys.path:
        sys.path.insert(0, source)
    from skillsmap_algorithms.graph_generation import api as generation
    from skillsmap_algorithms.graph_evolution import api as evolution
    from skillsmap_algorithms.goal_understanding import api as clarification

    return generation, evolution, clarification


class MemberBAlgorithmAdapter:
    """Providers/materials/reviews are server dependencies, never browser fields.

    Default execution has no network/model calls. No provider means an explicit
    source-missing initial skeleton or an unavailable expansion, not a mock tree.
    """

    def __init__(self, *, generation_provider=None, revision_provider=None,
                 clarification_provider=None, materials_resolver=None, review_resolver=None, execution_guard=None):
        self.generation, self.evolution, self.clarification = _modules()
        self.generation_provider = generation_provider
        self.revision_provider = revision_provider
        self.clarification_provider = clarification_provider
        self.materials_resolver = materials_resolver
        self.review_resolver = review_resolver
        self.execution_guard = execution_guard
        self.result_is_skeleton = False
        self.result_failure = None

    def clarify(self, payload):
        result = self.clarification.clarify_goal(deepcopy(payload), provider=self.clarification_provider)
        validate(result, "Clarification")
        return result

    def propose(self, payload):
        self.result_is_skeleton = False
        self.result_failure = None
        if self.execution_guard and payload["kind"] in ("initial", "expand"):
            with self.execution_guard():
                return self._propose(payload)
        return self._propose(payload)

    def _propose(self, payload):
        snapshot = deepcopy(payload)
        goal, graph, kind = snapshot["goal"], snapshot["graph"], snapshot["kind"]
        context = dict(
            goal=goal, graph=graph, kind=kind,
            base_goal_version=goal["goal_version"],
            base_graph_version=graph["graph_version"] if graph else 0,
            node_id=snapshot.get("node_id"), focus_node_id=snapshot.get("node_id"),
            instruction=snapshot.get("instruction", ""),
        )
        # Ignore any untrusted materials/reviewed_claims embedded in a payload.
        materials = self.materials_resolver(deepcopy(snapshot)) if self.materials_resolver else []
        reviews = self.review_resolver(deepcopy(snapshot)) if self.review_resolver else []
        try:
            if kind == "initial":
                candidate = self.generation.generate_candidate(
                    {**context, "task": "generate"}, provider=self.generation_provider,
                    materials=materials, reviewed_claims=reviews,
                )
            elif kind in ("expand", "manual", "rollback"):
                context.update(materials=materials, reviewed_claims=reviews)
                provider = self.revision_provider if kind == "expand" else None
                if kind == "manual":
                    context["proposal"] = self._manual(snapshot)
                elif kind == "rollback":
                    context["proposal"] = self._rollback(snapshot)
                candidate = self.evolution.propose_revision(context, provider=provider)
            else:
                raise ApiFailure("VALIDATION_FAILED", "当前阶段不支持此算法修订方式")
        except (self.generation.CandidateUnavailable, self.evolution.CandidateUnavailable) as error:
            wrapped = self.generation_provider if kind == "initial" else self.revision_provider
            failure = getattr(wrapped, "last_failure", None) if kind in ("initial", "expand") else None
            if failure:
                raise failure from None
            raise ApiFailure(
                "SOURCE_INSUFFICIENT", "缺少可用资料或修订候选，请保留当前地图并补充资料后重试",
                422, True,
            ) from error
        validate(candidate, "PatchCandidate")
        if kind == "initial" and (
            self.generation_provider is None
            or getattr(self.generation_provider, "last_failure", None) is not None
        ):
            self.result_is_skeleton = True
            self.result_failure = getattr(self.generation_provider, "last_failure", None) or ApiFailure(
                "SOURCE_INSUFFICIENT", "尚未配置生成模型，只保留目标骨架；请配置模型并补充资料", 422,
            )
        # Initial generation already performs its own checks. Its explicit
        # target-only fallback is incomplete/pending, not a failed full tree.
        # Local revision must also pass hard identity/boundary baseline checks.
        if kind != "initial":
            candidate["validation"] = self.evolution.validate_revision(graph, candidate, goal)
        if candidate["validation"]["semantic"] == "pending":
            candidate["warnings"] = list(dict.fromkeys([
                *candidate["warnings"], "候选尚待来源与语义复核，只可预览或否决",
            ]))
        validate(candidate, "PatchCandidate")
        return candidate

    @staticmethod
    def _manual(snapshot):
        graph, parent = snapshot["graph"], snapshot.get("node_id")
        title = snapshot.get("instruction", "").strip()[:200]
        if not title or not graph or parent not in {n["node_id"] for n in graph["nodes"]}:
            raise ApiFailure("VALIDATION_FAILED", "请指定节点和补充内容")
        item = dict(
            node_id=new_id(), title=title, description="用户补充，尚待复核", kind="detail",
            scope=dict(capability_id=None, coverage=[title], depth="unspecified", context="用户补充"),
            evidence_refs=[],
        )
        relation = dict(
            edge_id=new_id(), source_id=parent, target_id=item["node_id"],
            relation="composition", requirement="required", prerequisite_group=None, evidence_refs=[],
        )
        return dict(operations=[{"op": "add_node", "value": item}, {"op": "add_edge", "value": relation}],
                    reason="用户明确提出的补充，未核验内容不会自动通过")

    @staticmethod
    def _rollback(snapshot):
        graph, target = snapshot["graph"], snapshot.get("target_graph")
        if not graph or not target or target["goal_id"] != snapshot["goal"]["goal_id"]:
            raise ApiFailure("VALIDATION_FAILED", "找不到同目标的回退快照")
        old = {n["node_id"]: n for n in graph["nodes"]}
        new = {n["node_id"]: n for n in target["nodes"]}
        operations = [{"op": "remove_edge", "edge_id": e["edge_id"]} for e in graph["edges"]]
        operations += [{"op": "remove_node", "node_id": key} for key in sorted(old.keys() - new.keys())]
        operations += [{"op": "update_node" if key in old else "add_node", "value": value}
                       for key, value in new.items()]
        operations += [{"op": "add_edge", "value": e} for e in target["edges"]]
        return dict(operations=operations, reason="回退至用户指定历史结构，重新校验当前目标边界",
                    source_versions=[{key: target[key] for key in ("goal_id", "goal_version", "graph_version")}])
