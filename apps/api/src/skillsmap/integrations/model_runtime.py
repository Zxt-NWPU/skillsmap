from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter
"""Operator-configured model dependencies. Never accept credentials/reviews from requests."""

from copy import deepcopy
import json
from pathlib import Path

from skillsmap.core.config import ROOT, local_environment
from skillsmap.core.errors import ApiFailure
from skillsmap.core.contracts import validate


class ContractJSONProvider:
    """Supply actual output shapes, rather than expecting the model to know our contracts."""

    def __init__(self, provider, *, cancelled=None, call_guard=None, max_attempts=2):
        from skillsmap.integrations.member_b_algorithm import _modules
        _modules()
        self.provider = provider
        self.method_version = getattr(provider,'method_version','unversioned-local-provider')
        self.successful_drafts = 0
        self.last_failure = None
        self.cancelled = cancelled
        self.call_guard=call_guard
        self.max_attempts = max_attempts
        from skillsmap.integrations.execution_trace import ExecutionTrace
        self.trace = ExecutionTrace(max_attempts)
        if getattr(type(provider),"requires_self_review",False):provider.reasoning_observer=self.trace.reasoning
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
            if self.call_guard:self.call_guard()
            return action()
        except ApiFailure as error:
            self.last_failure = error
            raise
        except Exception as error:
            from skillsmap.integrations.ai_provider import AIRequestCancelled
            if isinstance(error, AIRequestCancelled):
                raise
            from skillsmap_algorithms.graph_generation.provider import ModelOutputError
            self.last_failure = (
                ApiFailure("INVALID_GRAPH", "候选经检查与修正仍未通过，请查看检查结果；当前地图保留", 422,
                           stage="text", reason="invalid_output")
                if isinstance(error, ModelOutputError)
                else ApiFailure("JOB_FAILED", "模型服务未能生成候选，请稍后重试", 503, True)
            )
            # Never retain/return arbitrary provider exception text or raw drafts.
            raise

    def _generate(self, request):
        if getattr(type(self.provider),'incremental_output',False) and getattr(self.provider,'incremental_output',False) is True and request.get('goal',{}).get('goal_id'):
            from .incremental_graph import generate_commands
            return generate_commands(self,request,True)
        from skillsmap_algorithms.graph_generation.provider import ModelOutputError
        context = {**deepcopy(request), "output_shapes": self.shapes,
                   "size_guidance": ("Use up to 12 nodes and 18 edges in the first map, enough to cover every included topic; keep descriptions concise. Further detail is added by later expansion. " if self.max_attempts > 2 else "At most 3 nodes and 3 edges. ") + "Include a goal node whose title EXACTLY matches goal.spec.title. Every scope MUST include capability_id (null when unknown), coverage, depth, context. Cover included_topics explicitly, avoid excluded_topics in node content. Every edge MUST reference IDs actually present in nodes or current_graph. Sources and references must be empty when no materials are supplied.",
                   "output_example_structure": {"nodes": [{"node_id": "example-goal", "title": "replace with the actual goal", "description": "replace with description", "kind": "goal", "scope": {"capability_id": None, "coverage": ["replace with included topic"], "depth": "basic", "context": "replace with context"}, "evidence_refs": []}], "edges": [], "sources": [], "reason": "replace with reason", "warnings": [], "claim_checks": [], "is_test_fixture": False}}
        needs_review = getattr(type(self.provider), 'requires_self_review', False)
        if getattr(type(self.provider), 'source_id_output', False):
            context['source_catalog'] = self.source_catalog(request)
            context['size_guidance'] += ' Return source_ids as an array of selected source_id strings instead of copying SourceRef metadata into sources. The server resolves these IDs from source_catalog. Never invent an ID.'
            context['output_example_structure'].pop('sources', None)
            context['output_example_structure']['source_ids'] = []
            context['size_guidance'] = '首版优先不超过12个节点、18条关系，保持简洁。只输出完整nodes、edges、source_ids、reason、warnings、claim_checks、is_test_fixture，遵守output_schema。目标title必须精确匹配goal.spec.title，覆盖included_topics并避开excluded_topics。'
            context['output_schema'] = self.cloud_output_schema(request)
            context['coverage_requirements'] = deepcopy((request.get('goal') or {}).get('spec',{}).get('boundary',{}).get('included_topics',[]))
        reviewed = False
        for attempt in range(self.max_attempts):
            if self.cancelled and self.cancelled.is_set():
                from skillsmap.integrations.ai_provider import AIRequestCancelled
                raise AIRequestCancelled()
            stage = "review" if reviewed else "generation"
            self.trace.record(stage, attempt + 1, "running")
            try:
                value = self.provider.generate(context)
            except ApiFailure as error:
                # Only repair completed malformed output; never retry transport,
                # authorization, rate limits, timeout or exhausted token output.
                if not getattr(error, "repairable_output", False):
                    self.trace.record(stage, attempt + 1, "failed", ["provider"])
                    raise
                value = None
            value, source_problems = self.materialize_sources(value, request)
            problems = source_problems or self.shape_problems(value, request)
            if not problems:
                problems = self.generation_problems(value, request)
            from skillsmap.integrations.execution_trace import check_codes
            self.trace.record(stage, attempt + 1, "failed" if problems else "passed", check_codes(problems))
            if not problems:
                if needs_review and not reviewed:
                    reviewed=True
                    context={**context,'self_review':True,'previous_draft':self.model_draft(value, request)}
                    continue
                self.successful_drafts += 1
                return value
            if attempt + 1 < self.max_attempts:
                context = {**context, "previous_draft": value, "correction_required": problems,
                           "repair_instruction": "Return a complete replacement JSON draft. Fix the supplied contract AND goal/graph constraints. Keep correct nodes unchanged. Do not merely change validation labels, invent sources, independent review or user learning facts."}
        raise ModelOutputError("Candidate shape invalid after bounded repair")

    @staticmethod
    def generation_problems(value, request):
        """Run the same B checks before returning, with no network or business writes."""
        from skillsmap_algorithms.graph_generation.api import CandidateUnavailable, generate_candidate
        from skillsmap_algorithms.graph_generation.provider import redact_secrets
        goal = request.get("goal") or {}
        # Shape-only compatibility callers lack a business snapshot; actual B
        # generation always supplies both IDs and a confirmed GoalInput.
        if not goal.get("goal_id") or not goal.get("goal_version"):
            return []
        title = goal.get("spec", {}).get("title", "").strip().casefold()
        if not any(n.get("kind") == "goal" and str(n.get("title", "")).strip().casefold() == title
                   for n in value.get("nodes", []) if isinstance(n, dict)):
            return ["goal 节点的目标标题必须明确匹配 goal.spec.title；请修正模型输出后再规范化。"]
        try:
            candidate = generate_candidate(
                {**deepcopy(request), "graph": deepcopy(request.get("current_graph"))},
                provider=lambda _: deepcopy(value), materials=deepcopy(request.get("materials", [])))
        except CandidateUnavailable as error:
            return [str(redact_secrets(str(error)))[:2000]]
        except (ValueError, TypeError, KeyError):
            return ["Candidate must match the confirmed goal, graph snapshot and shared contract."]
        if any(candidate["validation"][key] == "failed" for key in ("structural", "semantic")):
            return ContractJSONProvider.hard_problems(candidate, None, goal)
        # pending independent review is not a generation error or publish permission.
        return []

    @staticmethod
    def hard_problems(candidate, base, goal):
        from skillsmap_algorithms.graph_evolution.api import _apply_candidate, _semantic_checks
        from skillsmap_algorithms.graph_generation.provider import redact_secrets
        issues = candidate["validation"]["issues"]
        if candidate["validation"]["structural"] != "failed":
            graph, removed = _apply_candidate(base, candidate)
            hard, _pending = _semantic_checks(base, graph, candidate, goal, removed)
            issues = hard or ["Candidate violates graph constraints."]
        return [str(redact_secrets(issue))[:500] for issue in issues[:12]] or ["Candidate violates goal or graph constraints."]

    @staticmethod
    def source_catalog(request):
        return {**{s['source_id']: deepcopy(s) for s in (request.get('current_graph') or {}).get('sources', [])},
                **{m['source_ref']['source_id']: deepcopy(m['source_ref']) for m in request.get('materials', [])}}

    @staticmethod
    def materialize_sources(value, request):
        """Compile explicit model-selected IDs, never infer or repair fabricated sources."""
        if isinstance(value, dict) and isinstance(value.get('sources'), list) and value['sources'] and all(isinstance(item, str) for item in value['sources']):
            # Some JSON models put the selected IDs under the legacy key.
            # Resolve only explicitly named, unique catalog IDs; conflicting
            # metadata and mixed string/object lists are still rejected.
            if 'source_ids' in value and value['source_ids'] != value['sources']:
                return value, ['sources IDs conflict with source_ids; choose one exact catalog selection.']
            value = {**deepcopy(value), 'source_ids': list(value['sources'])}
            value.pop('sources')
        if not isinstance(value, dict) or 'source_ids' not in value:
            return value, []
        catalog = ContractJSONProvider.source_catalog(request)
        ids = value['source_ids']
        if not isinstance(ids, list) or any(not isinstance(id, str) for id in ids):
            return value, ['source_ids must be an array of source_catalog IDs.']
        unknown = [id for id in ids if id not in catalog]
        if unknown or len(ids) != len(set(ids)):
            return value, ['source_ids must be unique and selected only from source_catalog; allowed IDs: ' + ', '.join(catalog)[:1500]]
        refs = [deepcopy(catalog[id]) for id in ids]
        if value.get('sources') and value['sources'] != refs:
            return value, ['Return source_ids only; conflicting sources metadata cannot override the supplied source_catalog.']
        resolved = deepcopy(value)
        resolved.pop('source_ids')
        resolved['sources'] = refs
        return resolved, []

    def cloud_output_schema(self, request):
        catalog=self.source_catalog(request)
        properties={'nodes':{'type':'array','minItems':1,'items':self.shapes['SkillNode']},
            'edges':{'type':'array','items':self.shapes['SkillEdge']},
            'source_ids':{'type':'array','uniqueItems':True,'items':{'type':'string',**({'enum':list(catalog)} if catalog else {})}},
            'reason':{'type':'string'},'warnings':{'type':'array','items':{'type':'string'}},
            'claim_checks':{'const':[]},'is_test_fixture':{'const':False}}
        if not catalog:properties['source_ids']['maxItems']=0
        return {'type':'object','properties':properties,'required':list(properties),'additionalProperties':False}

    def model_draft(self, value, request):
        """Keep review input in the same wire format, without guessing unknown sources."""
        result=deepcopy(value)
        if getattr(type(self.provider),'source_id_output',False) and isinstance(result,dict):
            refs=result.get('sources');catalog=self.source_catalog(request)
            if isinstance(refs,list) and all(isinstance(r,dict) and r==catalog.get(r.get('source_id')) for r in refs):
                result.pop('sources');result['source_ids']=[r['source_id'] for r in refs]
        return result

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
        if request.get('current_graph'):
            provided = {**{item['source_id']:item for item in request['current_graph'].get('sources',[])},**provided}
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

    @staticmethod
    def compile_full_graph_mappings(value, request):
        """Represent explicitly unrelated replacements as unlinked nodes.

        'different' is an internal classifier result, not a public NodeMapping
        relation. An explicit different intent, or an unsupported related
        proposal, can only be demoted to no link after independently confirming
        different identities and an explicit no-transfer policy. Never promote
        equivalence/refinement or invent a relationship. Old evidence stays
        orphaned.
        """
        from skillsmap_algorithms.graph_evolution.api import classify_identity
        mappings = value.get('node_mappings', [])
        if not isinstance(mappings, list):
            return mappings, [], []  # public revision validation reports shape errors
        old = {node['node_id']: node for node in (request.get('current_graph') or {}).get('nodes', [])}
        new = {node['node_id']: node for node in value.get('nodes', [])}
        compiled, problems, warnings, seen = [], [], [], set()
        fields = {'old_goal_id', 'old_node_id', 'new_node_id', 'relation', 'transfer_policy'}
        for mapping in mappings:
            if not isinstance(mapping, dict):
                compiled.append(deepcopy(mapping))
                continue
            old_id, new_id = mapping.get('old_node_id'), mapping.get('new_node_id')
            unsupported_related = (mapping.get('relation') == 'related'
                and isinstance(old_id, str) and isinstance(new_id, str)
                and old_id in old and new_id in new
                and classify_identity(old[old_id], new[new_id]) == 'different')
            if mapping.get('relation') != 'different' and not unsupported_related:
                compiled.append(deepcopy(mapping))
                continue
            if (set(mapping) != fields or not isinstance(old_id, str) or not isinstance(new_id, str)
                    or mapping.get('old_goal_id') != request['current_graph']['goal_id']
                    or old_id not in old or old_id in new or new_id not in new or new_id in old
                    or mapping.get('transfer_policy') != 'no_automatic_transfer'
                    or (old_id, new_id) in seen
                    or classify_identity(old[old_id], new[new_id]) != 'different'):
                problems.append('Unlinked replacement must have a distinct removed/added node, independently different scope, and no_automatic_transfer.')
                continue
            seen.add((old_id, new_id))
            warnings.append('不同身份节点未建立范围映射；旧节点 ' + old_id + ' 的历史证据仍应保留，不自动迁移。')
        return compiled, problems, warnings

    def _propose(self, request):
        if getattr(type(self.provider),'incremental_output',False) and getattr(self.provider,'incremental_output',False) is True and request.get('goal',{}).get('goal_id'):
            from .incremental_graph import generate_commands
            return generate_commands(self,request)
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
        needs_review = getattr(type(self.provider), 'requires_self_review', False)
        reviewed = False
        # Cloud models describe the final graph; serialization alone produces
        # operations. The model still decides all nodes and relationships.
        full_graph = bool(getattr(type(self.provider), 'full_graph_revision', False))
        if full_graph:
            # Invalid local snapshots cannot be repaired by repeatedly asking
            # the model for a different answer. Fail before a paid request.
            try:
                validate(request.get('current_graph'), 'SkillGraph')
            except ApiFailure:
                raise ApiFailure('INVALID_GRAPH', '当前地图暂时无法继续更新，已有内容已保留。', 422,
                                 stage='admission', reason='invalid_output', retryable=False) from None
            context['size_guidance'] = ('Return nodes, edges, sources, source_versions, node_mappings, reason, warnings, claim_checks, is_test_fixture. '
                'Return the COMPLETE resulting graph, including unchanged nodes/edges with stable IDs. '
                'No operations or candidate envelope. Copy supplied SourceRef exactly. Keep goal coverage. '
                'When capability identity, coverage, depth or context changes, replace that node with a NEW ID '
                'and remove the old node and incident edges from the resulting graph; provide an explicit NodeMapping '
                'with no_automatic_transfer. Do not edit scope under the same ID or rename an unchanged node. '
                'Classify mapping identity using the supplied identity rules, not similarity of titles. '
                'Copy source_versions exactly from the input. Keep the goal node title exactly equal to goal.spec.title. '
                'Describe what IS included; do not repeat excluded topics in node descriptions or scope. '
                'Add a small number of useful branches; do not invent learning progress.')
            context['size_guidance'] += (' Keep each description below 300 characters, reason below 500 characters, '
                'and at most six short warning strings. Leave claim_checks empty; explain changes concisely. '
                'Do not reproduce source paragraphs or a long analysis inside JSON fields.')
            context['output_shapes'] = {**self.shapes, **self.revision_shapes}
            context['mapping_identity_rules'] = (
                'equivalent requires equal capability_id, coverage set, depth, context and compatible version markers; '
                'refines means the new coverage is a strict SUBSET of the old coverage with compatible depth/version. '
                'Adding coverage is not refines. related/different are checked using coverage AND context overlap. '
                'Keep context unchanged when the learning context is unchanged; do not add prose or a new summary there. '
                'All non-equivalent replacements must use no_automatic_transfer. '
                'different is NOT a public mapping relation: leave those nodes unlinked and retain old evidence as orphaned. '
                'A model may explicitly describe an internal different/no_automatic_transfer intent; the server only '
                'compiles it to no link after checking both removed/added identities independently.')
            if getattr(type(self.provider), 'source_id_output', False):
                context['source_catalog'] = self.source_catalog(request)
                context['size_guidance'] = '只输出完整nodes、edges、source_ids、reason、warnings、claim_checks、is_test_fixture，遵守output_schema。保留已有节点与关系的稳定ID，保持目标覆盖，按需增加少量分支。不要输出sources或operations，不能猜测用户学习状态。'
                context['output_schema'] = self.cloud_output_schema(request)
                context['coverage_requirements'] = deepcopy((request.get('goal') or {}).get('spec',{}).get('boundary',{}).get('included_topics',[]))
        for attempt in range(self.max_attempts):
            if self.cancelled and self.cancelled.is_set():
                from skillsmap.integrations.ai_provider import AIRequestCancelled
                raise AIRequestCancelled()
            stage = "review" if reviewed else "generation"
            self.trace.record(stage, attempt + 1, "running")
            try:
                value = self.provider.propose(context)
            except ApiFailure as error:
                if not getattr(error, "repairable_output", False):
                    self.trace.record(stage, attempt + 1, "failed", ["provider"])
                    raise
                value = None
            raw_value = deepcopy(value)
            value, source_problems = self.materialize_sources(value, request)
            if full_graph and isinstance(value, dict) and 'nodes' in value:
                # Metadata belongs to the revision protocol, not generation's
                # nodes/edges shape. Never discard a model's explicit mapping.
                graph_value = {key: item for key, item in value.items()
                               if key not in {'node_mappings', 'source_versions'}}
                problems = source_problems or self.shape_problems(graph_value, request)
                if value.get('source_versions', request.get('source_versions', [])) != request.get('source_versions', []):
                    problems.append('source_versions must exactly match the supplied snapshot versions')
                if not problems:
                    from skillsmap.services.agent_workspace import graph_diff
                    mappings, mapping_problems, mapping_warnings = self.compile_full_graph_mappings(value, request)
                    value = dict(operations=graph_diff(request.get('current_graph'), value),
                        sources=[source for source in value.get('sources', []) if source['source_id'] in {m['source_ref']['source_id'] for m in request.get('materials',[])}], source_versions=deepcopy(request.get('source_versions', [])),
                        node_mappings=mappings, reason=value.get('reason','按对话完善地图'), warnings=[*value.get('warnings',[]), *mapping_warnings],
                        claim_checks=[], is_test_fixture=False)
                    problems = mapping_problems or self.revision_shape_problems(value, request)
            else:
                problems = self.revision_shape_problems(value, request)
            from skillsmap.integrations.execution_trace import check_codes
            self.trace.record(stage, attempt + 1, "failed" if problems else "passed", check_codes(problems))
            if not problems:
                if needs_review and not reviewed:
                    reviewed=True
                    context={**context,'self_review':True,'previous_draft':self.model_draft(raw_value, request)}
                    continue
                self.successful_drafts += 1
                return value
            if attempt + 1 < self.max_attempts:
                context["correction_required"] = problems
                context["invalid_draft"] = raw_value
        raise ModelOutputError("Revision draft did not satisfy graph constraints after bounded corrections")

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
        allowed = {'operations','sources','source_versions','node_mappings','reason','warnings','claim_checks','is_test_fixture'}
        problems=[]
        for proposal in proposals:
            if set(proposal)-allowed:problems.append('Remove unknown fields: '+', '.join(sorted(set(proposal)-allowed)))
            if not isinstance(proposal.get('operations'),list) or not proposal['operations']:problems.append('operations must be a non-empty array')
            else:
                for i, operation in enumerate(proposal['operations']):
                    try:validate(operation,'PatchOperation')
                    except ApiFailure as error:
                        cause=error.__cause__
                        path='.'.join(str(x) for x in getattr(cause,'absolute_path',[]))
                        problems.append(f"operations[{i}].{path}: {getattr(cause,'message','must match PatchOperation')}")
        if problems:return problems[:12]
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
            return ContractJSONProvider.hard_problems(candidate, request.get("current_graph"), request["goal"])
        return []

    def clarify(self, request):
        if self.call_guard:self.call_guard()
        return self.provider.clarify(deepcopy(request))

    def propose_fields(self, request):
        """Forward the narrow goal protocol without graph-candidate repair."""
        if self.call_guard:self.call_guard()
        return self.provider.propose_fields(deepcopy(request))


def model_call_guard(provider,env):
    """The generic compatibility adapter cannot bypass DeepSeek permission."""
    from urllib.parse import urlsplit
    config=getattr(provider,"config",None)
    host=urlsplit(getattr(config,"endpoint","")).hostname or ""
    is_deepseek=host.casefold().endswith("deepseek.com") or getattr(config,"model","").casefold().startswith("deepseek")
    def guard():
        if is_deepseek and env.get("SKILLSMAP_DEEPSEEK_ALLOW_CALLS","false").lower()!="true":
            raise ApiFailure("JOB_FAILED","DeepSeek调用未获允许",403,stage="admission",reason="not_configured")
    return guard


def create_model_adapter(*, cancelled=None):
    # Creates a new call budget for each operation, not a process-wide mutable singleton.
    MemberBAlgorithmAdapter()  # Register the monorepo algorithm package path.
    from skillsmap.integrations.legacy_model_provider import ModelProviderError, provider_from_environment

    try:
        env = local_environment()
        provider = provider_from_environment(env)
        if provider is None:
            raise ValueError("Model is disabled")
        wrapped = ContractJSONProvider(provider, cancelled=cancelled,call_guard=model_call_guard(provider,env))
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
