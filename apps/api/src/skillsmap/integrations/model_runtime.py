"""Operator-configured model dependencies. Never accept credentials/reviews from requests."""

from copy import deepcopy
import json
import os
from pathlib import Path

from skillsmap.core.config import ROOT, local_environment
from skillsmap.core.errors import ApiFailure
from skillsmap.core.contracts import validate
from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter


class ContractJSONProvider:
    """Supply actual output shapes, rather than expecting the model to know our contracts."""

    def __init__(self, provider, *, cancelled=None):
        self.provider = provider
        self.method_version = provider.method_version
        self.successful_drafts = 0
        self.last_failure = None
        self.cancelled = cancelled
        definitions = json.loads((ROOT / "packages/contracts/schemas/skillsmap.schema.json").read_text(encoding="utf-8"))["$defs"]
        def inline(value):
            if isinstance(value, dict):
                if "$ref" in value:
                    return inline(definitions[value["$ref"].split("/")[-1]])
                return {key: inline(item) for key, item in value.items()}
            if isinstance(value, list):
                return [inline(item) for item in value]
            return value
        self.shapes = {key: inline(definitions[key]) for key in ("SkillNode", "SkillEdge")}
        self.revision_shapes = {key: inline(definitions[key]) for key in ("PatchOperation", "SourceRef", "NodeMapping")}
        self.revision_shapes["SourceVersion"] = inline(definitions["PatchCandidate"]["properties"]["source_versions"]["items"])

    def generation_schema(self, materials):
        # Large contract maxima expand Ollama's decoding grammar dramatically.
        # Use a small structural projection for decoding, then validate the full contract.
        def decoder_shape(value):
            if isinstance(value, dict):
                return {key: min(item, 8) if key == "maxItems" else decoder_shape(item)
                        for key, item in value.items() if key not in ("minLength", "maxLength", "allOf", "format")}
            if isinstance(value, list):
                return [decoder_shape(item) for item in value]
            return value
        properties = {
            "nodes": {"type": "array", "minItems": 1, "maxItems": 3, "items": decoder_shape(self.shapes["SkillNode"])},
            "edges": {"type": "array", "maxItems": 3, "items": decoder_shape(self.shapes["SkillEdge"])},
            "sources": {"const": [item["source_ref"] for item in materials]},
            "reason": {"type": "string"},
            "warnings": {"type": "array", "maxItems": 3, "items": {"type": "string"}},
            "claim_checks": {"const": []}, "is_test_fixture": {"const": False},
        }
        return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}

    def generate(self, request):
        return self._observe(lambda: self._generate(request))

    def _observe(self, action):
        """Retain a safe failure even when B returns an initial fallback."""
        self.last_failure = None
        try:
            return action()
        except ApiFailure as error:
            self.last_failure = error
            raise
        except Exception as error:
            from skillsmap_algorithms.graph_generation.provider import ModelOutputError
            self.last_failure = (
                ApiFailure("INVALID_GRAPH", "模型候选格式不符合要求，请修改目标或补充资料", 422)
                if isinstance(error, ModelOutputError)
                else ApiFailure("JOB_FAILED", "模型服务未能生成候选，请稍后重试", 503, True)
            )
            # Never retain/return arbitrary provider exception text or raw drafts.
            raise

    def _generate(self, request):
        from skillsmap_algorithms.graph_generation.provider import ModelOutputError
        context = {**deepcopy(request), "output_shapes": self.shapes,
                   "size_guidance": "At most 3 nodes and 3 edges. Include a goal node. Every scope MUST include capability_id (null when unknown), coverage, depth, context. Every edge MUST reference IDs actually present in nodes or current_graph. Sources and references must be empty when no materials are supplied.",
                   "output_example_structure": {"nodes": [{"node_id": "example-goal", "title": "replace with the actual goal", "description": "replace with description", "kind": "goal", "scope": {"capability_id": None, "coverage": ["replace with included topic"], "depth": "basic", "context": "replace with context"}, "evidence_refs": []}], "edges": [], "sources": [], "reason": "replace with reason", "warnings": [], "claim_checks": [], "is_test_fixture": False}}
        for attempt in range(2):
            if self.cancelled and self.cancelled.is_set():
                from skillsmap.integrations.ai_provider import AIRequestCancelled
                raise AIRequestCancelled()
            value = self.provider.generate(context)
            problems = self.shape_problems(value, request)
            if not problems:
                self.successful_drafts += 1
                return value
            if attempt == 0:
                context = {**context, "previous_draft": value, "correction_required": problems,
                           "repair_instruction": "Return a complete replacement JSON draft. Fix only these structural errors; do not invent sources or independent review."}
        raise ModelOutputError("Candidate shape invalid after bounded repair")

    @staticmethod
    def shape_problems(value, request):
        if not isinstance(value, dict) or not isinstance(value.get("nodes"), list) or not isinstance(value.get("edges"), list):
            return ["nodes and edges must be arrays"]
        problems = []
        allowed = {"nodes", "edges", "sources", "reason", "warnings", "claim_checks", "is_test_fixture"}
        if set(value) - allowed:
            problems.append("Return only nodes, edges, sources, reason, warnings, claim_checks, is_test_fixture")
        if not value["nodes"]:
            problems.append("Return at least one non-empty goal node")
        if not isinstance(value.get("warnings", []), list) or any(not isinstance(warning, str) or not warning for warning in value.get("warnings", [])):
            problems.append("warnings must be an array of non-empty strings, never objects")
        if "reason" in value and not isinstance(value["reason"], str):
            problems.append("reason must be a string")
        if value.get("is_test_fixture", False) is not False:
            problems.append("is_test_fixture must be false for a real model draft")
        for field, definition in (("nodes", "SkillNode"), ("edges", "SkillEdge")):
            for i, item in enumerate(value[field]):
                try:
                    validate(item, definition)
                except ApiFailure as error:
                    cause = error.__cause__
                    problems.append(f"{field}[{i}] {getattr(cause, 'message', 'must match output_shapes.' + definition)}")
        ids = [n.get("node_id") for n in value["nodes"] if isinstance(n, dict) and isinstance(n.get("node_id"), str)]
        if len(ids) != len(set(ids)):
            problems.append("node_id values must be unique")
        existing = (request.get("current_graph") or {}).get("nodes", [])
        known = set(ids) | {n["node_id"] for n in existing}
        if any(not isinstance(e, dict) or not isinstance(e.get("source_id"), str) or not isinstance(e.get("target_id"), str) or e["source_id"] not in known or e["target_id"] not in known for e in value["edges"]):
            problems.append("All source_id and target_id values must exist in returned nodes or current_graph; prerequisite points from prior knowledge to later knowledge")
        provided = {item["source_ref"]["source_id"]: item["source_ref"] for item in request.get("materials", [])}
        sources = value.get("sources", [])
        if not isinstance(sources, list) or any(not isinstance(source, dict) or not isinstance(source.get("source_id"), str) or source != provided.get(source["source_id"]) for source in sources):
            problems.append("sources must exactly match supplied source_ref objects, or be empty when there are no materials")
        if not problems:
            from skillsmap_algorithms.graph_generation.api import CandidateUnavailable, _validate_model_claim_checks
            try:
                _validate_model_claim_checks(value.get("claim_checks"), value["nodes"], value["edges"], set(provided))
            except CandidateUnavailable:
                problems.append("claim_checks must be empty or reference node:<node_id>/edge:<edge_id> and supplied sources only; use [] when uncertain")
        return problems

    def propose(self, request):
        return self._observe(lambda: self._propose(request))

    def _propose(self, request):
        from skillsmap_algorithms.graph_generation.provider import ModelOutputError

        context = {
            **deepcopy(request),
            "output_shapes": {**self.shapes, **self.revision_shapes},
            "size_guidance": (
                "Return a non-empty operations array, not a nodes/edges generation result. "
                "Every operation must match PatchOperation exactly. Never use update_edge or set_mastery. "
                "Use existing current_graph node IDs unchanged. Copy SourceRef and source_versions "
                "exactly from the input; use [] when there are no supplied values. "
                "warnings must be strings. claim_checks may be []. Return only operations, "
                "sources, source_versions, node_mappings, reason, warnings, claim_checks, is_test_fixture. "
                "Do not claim independent review or transfer learning progress."
            ),
        }
        for attempt in range(2):
            if self.cancelled and self.cancelled.is_set():
                from skillsmap.integrations.ai_provider import AIRequestCancelled
                raise AIRequestCancelled()
            value = self.provider.propose(context)
            problems = self.revision_shape_problems(value, request)
            if not problems:
                self.successful_drafts += 1
                return value
            if attempt == 0:
                context["correction_required"] = problems
                context["invalid_draft"] = value
        raise ModelOutputError("Revision draft did not satisfy the shared operations contract after one correction")

    @staticmethod
    def revision_shape_problems(value, request):
        """Validate against B's real revision rules without writing or inventing fields."""
        from skillsmap_algorithms.graph_evolution.api import CandidateUnavailable, propose_revision_with_report
        from skillsmap_algorithms.graph_generation.provider import redact_secrets

        if not isinstance(value, dict):
            return ["Return exactly one JSON object describing a revision proposal."]
        if value.get("is_test_fixture", False) is not False:
            return ["is_test_fixture must be false for a live model draft."]
        proposals = value.get("candidates", [value])
        if not isinstance(proposals, list) or not proposals or len(proposals) > 8:
            return ["Return one to eight non-empty revision proposals."]
        for proposal in proposals:
            if not isinstance(proposal, dict) or proposal.get("is_test_fixture", False) is not False:
                return ["Every revision proposal must be an object with is_test_fixture false."]
        context = {**deepcopy(request), "graph": deepcopy(request.get("current_graph"))}
        try:
            candidate, _ = propose_revision_with_report(context, provider=lambda _: deepcopy(value))
        except CandidateUnavailable as error:
            # The message is returned only to the same model for a bounded
            # correction; public errors remain fixed and never include drafts.
            return [str(redact_secrets(str(error)))[:2000]]
        except (ValueError, TypeError, KeyError):
            return ["Revision fields must match output_shapes and the current goal/base graph."]
        if any(candidate["validation"][key] == "failed" for key in ("structural", "semantic")):
            return [str(redact_secrets(issue))[:500] for issue in candidate["validation"]["issues"][:8]] or ["Revision violates the current graph or goal boundary."]
        return []

    def clarify(self, request):
        return self.provider.clarify(deepcopy(request))

    def propose_fields(self, request):
        """Forward the narrow goal protocol without graph-candidate repair."""
        return self.provider.propose_fields(deepcopy(request))


def create_model_adapter(*, cancelled=None):
    # Creates a new call budget for each operation, not a process-wide mutable singleton.
    MemberBAlgorithmAdapter()  # Register the monorepo algorithm package path.
    from skillsmap_algorithms.graph_generation.provider import ModelProviderError, provider_from_environment

    try:
        env = local_environment()
        provider = provider_from_environment(env)
        if provider is None:
            raise ValueError("Model is disabled")
        wrapped = ContractJSONProvider(provider, cancelled=cancelled)
        path = env.get("SKILLSMAP_SOURCE_MATERIALS_FILE")
        materials = []
        if path:
            file = Path(path)
            if file.stat().st_size > 1_048_576:
                raise ValueError("Materials file exceeds limit")
            materials = json.loads(file.read_text(encoding="utf-8"))
            if not isinstance(materials, list) or len(materials) > 20:
                raise ValueError("Expected a bounded materials list")
            # Reuse B's source/privacy/schema validation; no URL fetch or user path input.
            from skillsmap_algorithms.graph_generation.api import _read_materials
            materials = _read_materials(materials)
        if env.get("SKILLSMAP_MODEL_JSON_SCHEMA", "false") == "true":
            provider = provider_from_environment(env, response_schemas={"generate": wrapped.generation_schema(materials)})
            wrapped.provider = provider
            wrapped.method_version = provider.method_version
        return MemberBAlgorithmAdapter(generation_provider=wrapped, revision_provider=wrapped,
                                       clarification_provider=wrapped,
                                       materials_resolver=lambda _: deepcopy(materials))
    except (ModelProviderError, ValueError, OSError, TypeError, KeyError):
        raise ApiFailure("JOB_FAILED", "模型或资料配置无效，请检查服务器配置", 503) from None
