"""Map authorized business snapshots to member B's proposal-only modules."""

from collections.abc import Mapping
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
                 clarification_provider=None, materials_resolver=None, review_resolver=None,
                 candidate_review_context_resolver=None, execution_guard=None):
        self.generation, self.evolution, self.clarification = _modules()
        self.generation_provider = generation_provider
        self.revision_provider = revision_provider
        self.clarification_provider = clarification_provider
        self.materials_resolver = materials_resolver
        self.review_resolver = review_resolver
        self.candidate_review_context_resolver = candidate_review_context_resolver
        self.execution_guard = execution_guard
        self.result_is_skeleton = False
        self.result_failure = None

    def clarify(self, payload):
        result = self.clarification.clarify_goal(deepcopy(payload), provider=self.clarification_provider)
        validate(result, "Clarification")
        return result

    def propose_goal_fields(self, payload):
        """Adapt the version-bound multi-turn algorithm without saving a draft.

        The caller supplies only raw user turns/current text, the accepted draft,
        and persisted field provenance. No goal creation or user confirmation is
        performed here.
        """
        validate(payload, "GoalFieldProposalRequest")
        snapshot = deepcopy(payload)
        base_version = snapshot["base_conversation_version"]
        conversation_version = snapshot.get("conversation_version", base_version)
        if conversation_version != base_version:
            raise ApiFailure(
                "VERSION_CONFLICT", "会话已更新；请基于最新版本重新生成字段提案。", 409, True
            )

        try:
            result = self.clarification.propose_goal_fields(
                snapshot, provider=self.clarification_provider
            )
        except (TypeError, ValueError) as error:
            if "stale base_conversation_version" in str(error):
                raise ApiFailure(
                    "VERSION_CONFLICT", "会话已更新；请基于最新版本重新生成字段提案。", 409, True
                ) from None
            raise ApiFailure("VALIDATION_FAILED", "字段提案输入未通过校验。") from None

        validate(result, "GoalFieldProposalResult")
        self._validate_field_proposal_binding(snapshot, result)
        return result

    @staticmethod
    def _validate_field_proposal_binding(request, result):
        messages = [turn["message"] for turn in request["turns"]]
        messages.append(request["current_message"])
        base_version = request["base_conversation_version"]
        for proposal in result["clarification"].get("field_proposals", []):
            if proposal["base_conversation_version"] != base_version:
                raise ApiFailure("VALIDATION_FAILED", "字段提案绑定了错误的会话版本。")
            if proposal["status"] != "explicit":
                continue
            evidence = proposal.get("evidence", [])
            if not evidence:
                raise ApiFailure("VALIDATION_FAILED", "明确字段提案缺少原句依据。")
            for source in evidence:
                index, start, end = source["turn_index"], source["start"], source["end"]
                if index >= len(messages) or source["quote"] != messages[index][start:end]:
                    raise ApiFailure("VALIDATION_FAILED", "字段提案原句位置与用户输入不一致。")

    def review_candidate(self, payload):
        """Review one already-generated candidate using server-resolved context.

        Candidate, reviewer identity, source bodies and signing material stay a
        single bound pair; browser-supplied review metadata is never consumed.
        """
        if not isinstance(payload, Mapping) or set(payload) != {"candidate"}:
            raise ApiFailure("VALIDATION_FAILED", "复核请求只能包含原候选快照。")
        candidate = deepcopy(payload["candidate"])
        validate(candidate, "PatchCandidate")
        context = self._candidate_review_context(candidate)
        report = self.evolution.review_candidate(
            candidate,
            goal=context["goal"],
            base_graph=context["base_graph"],
            materials=context["materials"],
            reviewer=context.get("reviewer"),
            trusted_reviewer=context.get("trusted_reviewer"),
            generation_identity=context.get("generation_identity"),
            attestation_key=context.get("attestation_key"),
        )
        result = {"candidate": candidate, "review": report}
        validate(result, "GraphCandidateReviewResult")
        return result

    def candidate_review_binding_is_current(self, result):
        """Return true only when the report is bound to current snapshots.

        This check is not a publication operation or publication authorization;
        the business owner must perform its own authorized transaction.
        """
        validate(result, "GraphCandidateReviewResult")
        candidate = deepcopy(result["candidate"])
        context = self._candidate_review_context(candidate)
        current_goal_version = context["goal"].get("goal_version", context["goal"].get("base_goal_version"))
        current_graph_version = (context["base_graph"] or {}).get("graph_version", 0)
        if (
            candidate.get("goal_id") != context["goal"].get("goal_id")
            or candidate.get("base_goal_version") != current_goal_version
            or candidate.get("base_graph_version") != current_graph_version
        ):
            return False
        binding = self.evolution.validate_review_binding(
            result["review"], candidate,
            goal=context["goal"],
            base_graph=context["base_graph"],
            materials=context["materials"],
            trusted_reviewer=context.get("trusted_reviewer"),
            generation_identity=context.get("generation_identity"),
            attestation_key=context.get("attestation_key"),
        )
        # A current but pending/failed review may still be correctly bound.
        # This reports only binding freshness, never review success or release.
        return not binding.get("issues")

    def _candidate_review_context(self, candidate):
        if self.candidate_review_context_resolver is None:
            raise ApiFailure("SOURCE_INSUFFICIENT", "缺少服务端复核上下文；候选保持未复核。", 503, True)
        context = self.candidate_review_context_resolver({"candidate": deepcopy(candidate)})
        allowed = {
            "goal", "base_graph", "materials", "reviewer", "trusted_reviewer",
            "generation_identity", "attestation_key",
        }
        if not isinstance(context, Mapping) or set(context) - allowed:
            raise ApiFailure("VALIDATION_FAILED", "服务端复核上下文无效。")
        if not isinstance(context.get("goal"), Mapping) or not isinstance(context.get("materials"), list):
            raise ApiFailure("SOURCE_INSUFFICIENT", "服务端目标或来源快照不可用；候选保持未复核。", 422, True)
        if context.get("base_graph") is not None and not isinstance(context.get("base_graph"), Mapping):
            raise ApiFailure("SOURCE_INSUFFICIENT", "服务端图快照无效；候选保持未复核。", 422, True)
        normalized = dict(context)
        normalized.setdefault("base_graph", None)
        return normalized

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
