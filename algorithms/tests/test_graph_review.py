import copy
import json
import unittest

from skillsmap_algorithms.graph_evolution.api import (
    export_review_package,
    generate_and_review_candidate,
    review_candidate,
    submit_review_decisions,
    validate_review_binding,
)
from skillsmap_algorithms.graph_evolution.review import _fingerprint, _parse_decisions


ATTESTATION_KEY = b"test-only-review-attestation-key-32-bytes-minimum"
SOURCE = {
    "source_id": "source-guide",
    "url": "https://example.test/form-guide",
    "title": "Form guide",
    "verification_status": "unverified",
    "checked_at": None,
}
MATERIAL_TEXT = (
    "HTML form fields include name and email. The form uses required input values. "
    "A submit button sends data to the server."
)
MATERIALS = [{"source_ref": SOURCE, "text": MATERIAL_TEXT}]


def goal():
    return {
        "goal_id": "goal-review-1",
        "goal_version": 4,
        "spec": {
            "title": "Build a member registration page",
            "domain": "web application",
            "purpose": "Collect member registration details",
            "current_level": "Basic HTML",
            "boundary": {
                "included_topics": ["HTML form fields"],
                "excluded_topics": ["online payment"],
                "target_depth": "application",
                "notes": "A member can submit a form.",
            },
            "explanation_preference": "examples",
        },
    }


def node(node_id, title, kind, scope, refs=None):
    return {
        "node_id": node_id,
        "title": title,
        "description": "How this part works",
        "kind": kind,
        "scope": {
            "capability_id": None,
            "coverage": scope,
            "depth": "basic" if kind != "goal" else "application",
            "context": "web form",
        },
        "evidence_refs": list(refs or []),
    }


def edge(edge_id, source_id, target_id, relation="composition", requirement="required", group=None):
    return {
        "edge_id": edge_id,
        "source_id": source_id,
        "target_id": target_id,
        "relation": relation,
        "requirement": requirement,
        "prerequisite_group": copy.deepcopy(group),
        "evidence_refs": [SOURCE["source_id"]],
    }


def candidate(*, base_goal_version=4, base_graph_version=0, extra_nodes=None, extra_edges=None):
    nodes = [
        node("n-goal", goal()["spec"]["title"], "goal", [goal()["spec"]["title"]]),
        node("n-form", "HTML forms", "topic", ["HTML form fields", "required input values"], [SOURCE["source_id"]]),
    ]
    nodes.extend(copy.deepcopy(extra_nodes or []))
    edges = [edge("e-goal-form", "n-goal", "n-form")]
    edges.extend(copy.deepcopy(extra_edges or []))
    return {
        "goal_id": goal()["goal_id"],
        "base_goal_version": base_goal_version,
        "base_graph_version": base_graph_version,
        "kind": "initial",
        "operations": ([{"op": "add_node", "value": item} for item in nodes]
                       + [{"op": "add_edge", "value": item} for item in edges]),
        "sources": [copy.deepcopy(SOURCE)],
        "source_versions": [],
        "node_mappings": [],
        "reason": "Candidate from explicit test material",
        "validation": {"structural": "passed", "semantic": "pending", "issues": []},
        "content_status": "sourced",
        "warnings": [],
        "orphaned_node_ids": [],
        "method_version": "test-generation-v1",
    }


def reviewer_identity(kind="simulated", *, provider_id=None, model=None, independent=True):
    result = {
        "reviewer_id": "reviewer-test-1",
        "kind": kind,
        "method_version": "review-fixture-v1",
        "identity_source": "server",
        "independent_from_generator": independent,
        "independence_basis": "test protocol identity only",
    }
    if provider_id is not None:
        result["provider_id"] = provider_id
    if model is not None:
        result["model"] = model
    return result


def make_decisions(request, *, override=None, reuse_title_for_scope=False):
    override = override or {}
    decisions = []
    for claim in request["claims"]:
        claim_id = claim["claim_id"]
        claim_type = claim["claim_type"]
        if claim_type in {"goal_boundary", "goal_node_alignment"}:
            citations = [{"kind": "goal_input", "path": "spec.title"}]
        elif claim_type == "node_title":
            start = MATERIAL_TEXT.index("HTML form fields")
            citations = [{"source_id": SOURCE["source_id"], "start": start, "end": start + len("HTML form fields")}]
        elif claim_type == "node_scope_and_depth":
            if reuse_title_for_scope:
                start = MATERIAL_TEXT.index("HTML form fields")
                end = start + len("HTML form fields")
            else:
                quote = "HTML form fields include name and email. The form uses required input values."
                start = MATERIAL_TEXT.index(quote)
                end = start + len(quote)
            citations = [{"source_id": SOURCE["source_id"], "start": start, "end": end}]
        elif claim_type in {"graph_relation", "all_any_prerequisite_group"}:
            quote = "A submit button sends data to the server."
            start = MATERIAL_TEXT.index(quote)
            citations = [{"source_id": SOURCE["source_id"], "start": start, "end": start + len(quote)}]
        elif claim_type == "candidate_relation_completeness":
            quote = "A submit button sends data to the server."
            start = MATERIAL_TEXT.index(quote)
            citations = [{"source_id": SOURCE["source_id"], "start": start, "end": start + len(quote)}]
        elif claim_type in {"node_removal_impact", "relation_removal_impact"}:
            citations = [{"kind": "base_graph", "path": claim["base_paths"][0]}]
        else:
            citations = []
        decision = override.get(claim_id, "supported")
        decisions.append({
            "claim_id": claim_id,
            "decision": decision,
            "reason": "Test protocol decision; no real expert review was performed.",
            "citations": citations if decision != "insufficient" else [],
        })
    return {"decisions": decisions}


class SimulatedReviewer:
    is_test_fixture = True
    method_version = "simulated-reviewer-fixture-v1"

    def __init__(self, *, override=None, output=None, reuse_title_for_scope=False, error=None):
        self.override = override or {}
        self.output = output
        self.reuse_title_for_scope = reuse_title_for_scope
        self.error = error
        self.calls = 0
        self.last_request = None

    def review(self, request):
        self.calls += 1
        self.last_request = request
        if self.error:
            raise self.error
        if self.output is not None:
            return self.output
        return make_decisions(
            request, override=self.override,
            reuse_title_for_scope=self.reuse_title_for_scope,
        )


def run_review(cand=None, *, materials=None, reviewer=None, identity=None, base_graph=None, generation_id=None):
    reviewer = reviewer or SimulatedReviewer()
    return review_candidate(
        cand or candidate(),
        goal=goal(),
        base_graph=base_graph,
        materials=copy.deepcopy(MATERIALS if materials is None else materials),
        reviewer=reviewer,
        trusted_reviewer=identity or reviewer_identity(),
        generation_identity=generation_id,
        attestation_key=ATTESTATION_KEY,
    )


class GraphReviewTests(unittest.TestCase):
    def test_malformed_signature_is_rejected_without_type_error(self):
        original = candidate()
        package = export_review_package(original, goal=goal(), base_graph=None,
                                        materials=MATERIALS, attestation_key=ATTESTATION_KEY)
        report = run_review(original)
        for signature in ("签名" * 32, "z" * 64, "a" * 63, None, ["invalid"]):
            with self.subTest(signature_type=type(signature).__name__):
                changed_package = copy.deepcopy(package)
                changed_package["integrity"]["signature"] = signature
                with self.assertRaises(ValueError):
                    submit_review_decisions(changed_package, {"decisions": []},
                        candidate=original, goal=goal(), base_graph=None,
                        materials=MATERIALS, server_trusted_reviewer=reviewer_identity("human"),
                        attestation_key=ATTESTATION_KEY)
                changed_report = copy.deepcopy(report)
                changed_report["integrity"]["signature"] = signature
                binding = validate_review_binding(changed_report, original, goal=goal(),
                    base_graph=None, materials=MATERIALS, trusted_reviewer=reviewer_identity(),
                    attestation_key=ATTESTATION_KEY)
                self.assertEqual(binding["status"], "failed")

    def test_export_package_exposes_review_items_and_exact_readable_material(self):
        original = candidate(
            extra_nodes=[
                node("n-prereq", "HTML basics", "topic", ["HTML basics"], [SOURCE["source_id"]]),
                node("n-prereq-2", "Form basics", "topic", ["Form basics"], [SOURCE["source_id"]]),
            ],
            extra_edges=[
                edge("e-prereq", "n-prereq", "n-form", "prerequisite", "required", {"group_id": "form-basics", "rule": "all"}),
                edge("e-prereq-2", "n-prereq-2", "n-form", "prerequisite", "required", {"group_id": "form-basics", "rule": "all"}),
            ],
        )
        before = copy.deepcopy(original)

        package = export_review_package(
            original, goal=goal(), base_graph=None, materials=copy.deepcopy(MATERIALS),
            generation_identity={"provider_id": "generator", "model": "model-a"},
            attestation_key=ATTESTATION_KEY,
        )

        self.assertEqual(package["status"], "ready")
        self.assertEqual(package["candidate"], original)
        self.assertEqual(original, before)
        self.assertEqual(package["materials"][0]["text"], MATERIAL_TEXT)
        self.assertEqual(package["integrity"]["algorithm"], "HMAC-SHA256")
        claims = {item["claim_id"]: item for item in package["claims"]}
        self.assertIn("scope", claims["node:n-form:scope"]["content"])
        self.assertEqual(claims["node:n-form:scope"]["content"]["scope"]["depth"], "basic")
        self.assertEqual(claims["edge:e-prereq"]["content"]["relation"], "prerequisite")
        self.assertEqual(claims["edge:e-prereq"]["content"]["requirement"], "required")
        self.assertEqual(claims["edge:e-prereq"]["content"]["prerequisite_group"]["rule"], "all")
        group = claims["prerequisite_group:form-basics"]
        self.assertEqual(group["content"]["rule"], "all")
        self.assertTrue(all(item["decision"] is None for item in package["decision_template"]))

    def test_human_decision_submission_returns_bound_report_without_changing_candidate(self):
        original = candidate()
        before = copy.deepcopy(original)
        generation_identity = {"provider_id": "generator", "model": "model-a"}
        package = export_review_package(
            original, goal=goal(), base_graph=None, materials=MATERIALS,
            generation_identity=generation_identity, attestation_key=ATTESTATION_KEY,
        )
        decisions = make_decisions({"claims": package["claims"]})
        # Synthetic protocol identity only: this test exercises the server's
        # human-decision path and is not evidence of real expert acceptance.
        synthetic_server_identity = reviewer_identity("human")

        result = submit_review_decisions(
            package, decisions, candidate=original, goal=goal(), base_graph=None,
            materials=MATERIALS, server_trusted_reviewer=synthetic_server_identity,
            generation_identity=generation_identity, attestation_key=ATTESTATION_KEY,
        )

        self.assertEqual(result["candidate"], original)
        self.assertEqual(original, before)
        self.assertEqual(original["validation"]["semantic"], "pending")
        self.assertEqual(result["review"]["status"], "passed")
        self.assertEqual(result["review"]["reviewer"]["independence_basis"], "test protocol identity only")
        verified = validate_review_binding(
            result["review"], original, goal=goal(), base_graph=None, materials=MATERIALS,
            trusted_reviewer=synthetic_server_identity, generation_identity=generation_identity,
            attestation_key=ATTESTATION_KEY,
        )
        self.assertTrue(verified["authorized_for_publication"])

    def test_contradicted_insufficient_and_omitted_human_decisions_map_to_failed_or_pending(self):
        original = candidate()
        package = export_review_package(
            original, goal=goal(), base_graph=None, materials=MATERIALS, attestation_key=ATTESTATION_KEY,
        )
        claim_id = "edge:e-goal-form"
        outputs = (
            ({claim_id: "contradicted"}, "failed"),
            ({claim_id: "insufficient"}, "pending"),
        )
        for overrides, expected_status in outputs:
            with self.subTest(expected_status=expected_status):
                result = submit_review_decisions(
                    package, make_decisions({"claims": package["claims"]}, override=overrides),
                    candidate=original, goal=goal(), base_graph=None, materials=MATERIALS,
                    server_trusted_reviewer=reviewer_identity("human"), attestation_key=ATTESTATION_KEY,
                )
                self.assertEqual(result["review"]["status"], expected_status)

        all_decisions = make_decisions({"claims": package["claims"]})["decisions"]
        omitted_id = package["claims"][-1]["claim_id"]
        incomplete = [item for item in all_decisions if item["claim_id"] != omitted_id]
        result = submit_review_decisions(
            package, {"decisions": incomplete}, candidate=original, goal=goal(), base_graph=None,
            materials=MATERIALS, server_trusted_reviewer=reviewer_identity("human"), attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(result["review"]["status"], "pending")
        self.assertTrue(any(item["claim_id"] == omitted_id and item["status"] == "pending" for item in result["review"]["checks"]))

    def test_package_and_current_snapshot_changes_cannot_reuse_decisions(self):
        original = candidate(base_graph_version=2)
        base = {
            "goal_id": goal()["goal_id"], "goal_version": goal()["goal_version"], "graph_version": 2,
            "nodes": [node("n-existing", "Existing node", "topic", ["existing topic"])],
            "edges": [], "sources": [], "content_status": "mock", "warnings": [],
        }
        generation_identity = {"provider_id": "generator", "model": "model-a"}
        package = export_review_package(
            original, goal=goal(), base_graph=base, materials=MATERIALS,
            generation_identity=generation_identity, attestation_key=ATTESTATION_KEY,
        )
        decisions = make_decisions({"claims": package["claims"]})
        context = {
            "goal": goal(), "base_graph": base, "materials": MATERIALS,
            "server_trusted_reviewer": reviewer_identity("human"),
            "generation_identity": generation_identity, "attestation_key": ATTESTATION_KEY,
        }

        changed_candidate = copy.deepcopy(original)
        changed_candidate["operations"][1]["value"]["description"] += " changed"
        changed_goal = goal()
        changed_goal["goal_version"] += 1
        changed_graph = copy.deepcopy(base)
        changed_graph["graph_version"] += 1
        changed_materials = [{"source_ref": SOURCE, "text": MATERIAL_TEXT + " changed"}]
        for candidate_value, goal_value, graph_value, materials_value in (
            (changed_candidate, goal(), base, MATERIALS),
            (original, changed_goal, base, MATERIALS),
            (original, goal(), changed_graph, MATERIALS),
            (original, goal(), base, changed_materials),
        ):
            with self.subTest(snapshot="changed"):
                with self.assertRaisesRegex(ValueError, "不一致"):
                    submit_review_decisions(
                        package, decisions, candidate=candidate_value, goal=goal_value,
                        base_graph=graph_value, materials=materials_value,
                        server_trusted_reviewer=context["server_trusted_reviewer"],
                        generation_identity=generation_identity, attestation_key=ATTESTATION_KEY,
                    )

        tampered_package = copy.deepcopy(package)
        tampered_package["claims"][0]["content"]["purpose"] = "changed"
        with self.assertRaisesRegex(ValueError, "签名|篡改"):
            submit_review_decisions(
                tampered_package, decisions, candidate=original, goal=goal(), base_graph=base,
                materials=MATERIALS, server_trusted_reviewer=context["server_trusted_reviewer"],
                generation_identity=generation_identity, attestation_key=ATTESTATION_KEY,
            )

        missing_signature = copy.deepcopy(package)
        missing_signature["integrity"] = {"algorithm": "none", "signature": None}
        with self.assertRaisesRegex(ValueError, "签名"):
            submit_review_decisions(
                missing_signature, decisions, candidate=original, goal=goal(), base_graph=base,
                materials=MATERIALS, server_trusted_reviewer=context["server_trusted_reviewer"],
                generation_identity=generation_identity, attestation_key=ATTESTATION_KEY,
            )

    def test_spoofed_identity_bad_citation_and_simulated_rule_decisions_never_authorize(self):
        original = candidate()
        package = export_review_package(
            original, goal=goal(), base_graph=None, materials=MATERIALS, attestation_key=ATTESTATION_KEY,
        )
        supported = make_decisions({"claims": package["claims"]})
        browser_identity = reviewer_identity("human")
        browser_identity["identity_source"] = "browser"
        result = submit_review_decisions(
            package, supported, candidate=original, goal=goal(), base_graph=None, materials=MATERIALS,
            server_trusted_reviewer=browser_identity, attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(result["review"]["status"], "pending")
        self.assertFalse(validate_review_binding(
            result["review"], original, goal=goal(), base_graph=None, materials=MATERIALS,
            trusted_reviewer=browser_identity, attestation_key=ATTESTATION_KEY,
        )["authorized_for_publication"])

        invalid_citation = copy.deepcopy(supported)
        cited = next(item for item in invalid_citation["decisions"] if item["claim_id"] == "node:n-form:title")
        cited["citations"] = [{"source_id": "not-provided", "start": 0, "end": 5}]
        result = submit_review_decisions(
            package, invalid_citation, candidate=original, goal=goal(), base_graph=None, materials=MATERIALS,
            server_trusted_reviewer=reviewer_identity("human"), attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(result["review"]["status"], "pending")

        for kind in ("simulated", "rule"):
            result = submit_review_decisions(
                package, supported, candidate=original, goal=goal(), base_graph=None, materials=MATERIALS,
                server_trusted_reviewer=reviewer_identity(kind), attestation_key=ATTESTATION_KEY,
            )
            self.assertEqual(result["review"]["status"], "pending")
            self.assertFalse(validate_review_binding(
                result["review"], original, goal=goal(), base_graph=None, materials=MATERIALS,
                trusted_reviewer=reviewer_identity(kind), attestation_key=ATTESTATION_KEY,
            )["authorized_for_publication"])

        self.assertEqual(original["validation"]["semantic"], "pending")

    def test_source_citations_are_bound_per_claim_and_mock_review_stays_pending(self):
        reviewer = SimulatedReviewer()
        report = run_review(reviewer=reviewer)
        self.assertEqual(report["status"], "pending")
        self.assertEqual(reviewer.calls, 1)
        checks = {item["claim_id"]: item for item in report["checks"]}
        self.assertEqual(checks["node:n-form:title"]["status"], "pending")
        self.assertEqual(checks["node:n-form:scope"]["status"], "pending")
        self.assertTrue(checks["node:n-form:scope"]["evidence"])
        self.assertIn("模拟复核", checks["node:n-form:scope"]["reason"])

    def test_explicit_counterevidence_fails_candidate_without_publishing_it(self):
        reviewer = SimulatedReviewer(override={"edge:e-goal-form": "contradicted"})
        report = run_review(reviewer=reviewer)
        self.assertEqual(report["status"], "failed")
        check = next(item for item in report["checks"] if item["claim_id"] == "edge:e-goal-form")
        self.assertEqual(check["status"], "failed")
        self.assertTrue(check["evidence"])

    def test_insufficient_material_or_unreadable_body_stays_pending(self):
        reviewer = SimulatedReviewer(override={"node:n-form:scope": "insufficient"})
        report = run_review(reviewer=reviewer)
        self.assertEqual(report["status"], "pending")
        scope = next(item for item in report["checks"] if item["claim_id"] == "node:n-form:scope")
        self.assertEqual(scope["status"], "pending")

        unreadable = [{"source_ref": SOURCE, "text": "   ", "read_status": "unreadable"}]
        reviewer = SimulatedReviewer()
        report = run_review(materials=unreadable, reviewer=reviewer)
        self.assertEqual(report["status"], "pending")
        self.assertEqual(reviewer.calls, 0)
        self.assertIn("正文不可读", report["reason"])

    def test_source_conflict_is_pending(self):
        conflict = [
            *MATERIALS,
            {"source_ref": SOURCE, "text": "A conflicting body with a different claim."},
        ]
        reviewer = SimulatedReviewer()
        report = run_review(materials=conflict, reviewer=reviewer)
        self.assertEqual(report["status"], "pending")
        self.assertIn("冲突", report["reason"])
        self.assertEqual(reviewer.calls, 0)

        summary_only = [{"source_ref": SOURCE, "text": "short abstract", "read_status": "summary_only"}]
        report = run_review(materials=summary_only, reviewer=SimulatedReviewer())
        self.assertEqual(report["status"], "pending")
        self.assertIn("摘要不足", report["reason"])

    def test_private_material_is_not_forwarded_to_reviewer(self):
        private = [{
            "source_ref": {**SOURCE, "source_kind": "private_wiki"},
            "text": "private wiki contents",
        }]
        reviewer = SimulatedReviewer()
        report = run_review(materials=private, reviewer=reviewer)
        self.assertEqual(report["status"], "pending")
        self.assertEqual(reviewer.calls, 0)
        self.assertIn("私有资料", report["reason"])

    def test_stale_goal_and_base_graph_versions_fail_before_reviewer_call(self):
        stale_goal = candidate(base_goal_version=3)
        reviewer = SimulatedReviewer()
        report = run_review(stale_goal, reviewer=reviewer)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(reviewer.calls, 0)

        base = {
            "goal_id": goal()["goal_id"], "goal_version": 4, "graph_version": 2,
            "nodes": [], "edges": [], "sources": [], "content_status": "mock", "warnings": [],
        }
        stale_candidate = candidate(base_graph_version=1)
        report = run_review(stale_candidate, base_graph=base, reviewer=reviewer)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(reviewer.calls, 0)

    def test_same_id_changed_content_and_changed_source_body_invalidate_old_review(self):
        reviewer = SimulatedReviewer()
        original = candidate()
        generated_by = {"provider_id": "provider-gen", "model": "generation-model"}
        report = run_review(original, reviewer=reviewer, generation_id=generated_by)
        self.assertEqual(report["status"], "pending")
        result = validate_review_binding(
            report, original, goal=goal(), base_graph=None, materials=MATERIALS,
            trusted_reviewer=reviewer_identity(), generation_identity=generated_by,
            attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(result["status"], "pending")
        self.assertFalse(result["authorized_for_publication"])

        changed = copy.deepcopy(original)
        topic = next(op["value"] for op in changed["operations"] if op["op"] == "add_node" and op["value"]["node_id"] == "n-form")
        topic["scope"]["coverage"].append("new unrelated scope")
        result = validate_review_binding(
            report, changed, goal=goal(), base_graph=None, materials=MATERIALS,
            trusted_reviewer=reviewer_identity(), generation_identity=generated_by,
            attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(result["status"], "failed")
        self.assertTrue(any("候选内容" in item for item in result["issues"]))

        changed_materials = [{"source_ref": SOURCE, "text": MATERIAL_TEXT + " Changed body."}]
        result = validate_review_binding(
            report, original, goal=goal(), base_graph=None, materials=changed_materials,
            trusted_reviewer=reviewer_identity(), generation_identity=generated_by,
            attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(result["status"], "failed")
        self.assertTrue(any("来源材料快照" in item for item in result["issues"]))

        replaced_source = {**SOURCE, "source_id": "replacement-source", "url": "https://example.test/replacement"}
        result = validate_review_binding(
            report, original, goal=goal(), base_graph=None,
            materials=[{"source_ref": replaced_source, "text": MATERIAL_TEXT}],
            trusted_reviewer=reviewer_identity(), generation_identity=generated_by,
            attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(result["status"], "failed")

        changed_goal = goal()
        changed_goal["spec"]["purpose"] = "different target with same version"
        result = validate_review_binding(
            report, original, goal=changed_goal, base_graph=None, materials=MATERIALS,
            trusted_reviewer=reviewer_identity(), generation_identity=generated_by,
            attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(result["status"], "failed")

        changed_goal_version = goal()
        changed_goal_version["goal_version"] += 1
        result = validate_review_binding(
            report, original, goal=changed_goal_version, base_graph=None, materials=MATERIALS,
            trusted_reviewer=reviewer_identity(), generation_identity=generated_by,
            attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(result["status"], "failed")

        changed_graph = {
            "goal_id": goal()["goal_id"], "goal_version": goal()["goal_version"],
            "graph_version": 7, "nodes": [], "edges": [], "sources": [],
            "content_status": "mock", "warnings": [],
        }
        result = validate_review_binding(
            report, original, goal=goal(), base_graph=changed_graph, materials=MATERIALS,
            trusted_reviewer=reviewer_identity(), generation_identity=generated_by,
            attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(result["status"], "failed")

        changed_generator = {"provider_id": "provider-gen", "model": "different-generation-model"}
        result = validate_review_binding(
            report, original, goal=goal(), base_graph=None, materials=MATERIALS,
            trusted_reviewer=reviewer_identity(), generation_identity=changed_generator,
            attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(result["status"], "failed")

    def test_self_reported_pass_and_unknown_fields_are_not_review_proofs(self):
        reviewer = SimulatedReviewer(output=json.dumps({
            "status": "passed", "reviewed_by": "browser-user", "decisions": []
        }))
        report = run_review(reviewer=reviewer)
        self.assertEqual(report["status"], "pending")
        self.assertEqual(reviewer.calls, 1)

        reviewer = SimulatedReviewer()
        def unknown_source(request):
            reviewer.calls += 1
            reviewer.last_request = request
            output = make_decisions(request)
            first = next(item for item in output["decisions"] if item["claim_id"] == "node:n-form:title")
            first["citations"] = [{"source_id": "not-provided", "start": 0, "end": 5}]
            return output

        reviewer.review = unknown_source
        report = run_review(reviewer=reviewer)
        self.assertEqual(report["status"], "pending")
        self.assertEqual(reviewer.calls, 1)
        self.assertTrue(all(item["status"] == "pending" for item in report["checks"]))

        reviewer = SimulatedReviewer(output={"decisions": [], "reviewed_by": "reviewer-1"})
        report = run_review(reviewer=reviewer)
        self.assertEqual(report["status"], "pending")
        self.assertEqual(reviewer.calls, 1)

    def test_title_locator_cannot_be_reused_as_full_scope_evidence(self):
        reviewer = SimulatedReviewer(reuse_title_for_scope=True)
        report = run_review(reviewer=reviewer)
        self.assertEqual(report["status"], "pending")
        scope = next(item for item in report["checks"] if item["claim_id"] == "node:n-form:scope")
        self.assertEqual(scope["status"], "pending")
        self.assertIn("范围/深度", scope["reason"])

    def test_url_or_access_metadata_in_body_is_not_a_content_citation(self):
        for metadata_text in (SOURCE["title"], SOURCE["url"], SOURCE["verification_status"]):
            with self.subTest(metadata_text=metadata_text):
                materials = [{"source_ref": SOURCE, "text": metadata_text}]

                def cite_metadata_as_evidence(request):
                    output = make_decisions(request)
                    for decision in output["decisions"]:
                        for citation in decision["citations"]:
                            if citation.get("source_id"):
                                citation["start"] = 0
                                citation["end"] = len(metadata_text)
                    return output

                report = review_candidate(
                    candidate(), goal=goal(), base_graph=None, materials=materials,
                    reviewer=cite_metadata_as_evidence, trusted_reviewer=reviewer_identity("human"),
                    attestation_key=ATTESTATION_KEY,
                )

                self.assertEqual(report["status"], "pending")
                self.assertTrue(all(item["status"] == "pending" for item in report["checks"]))

    def test_unique_exact_quote_locator_becomes_server_resolved_offsets(self):
        claim = {"claim_id": "edge:e1", "claim_type": "graph_relation",
                 "source_refs": [SOURCE["source_id"]], "goal_paths": []}
        body = MATERIALS[0]["text"]
        quote = "A submit button sends data to the server."
        result = _parse_decisions(
            {"decisions": [{"claim_id": "edge:e1", "decision": "supported",
                            "reason": "正文直接描述此行为。",
                            "citations": [{"source_id": SOURCE["source_id"], "quote": quote}]}]},
            [claim], MATERIALS,
        )
        evidence = result["edge:e1"]["evidence"][0]
        self.assertEqual(evidence["start"], body.index(quote))
        self.assertEqual(evidence["end"], body.index(quote) + len(quote))
        self.assertEqual(body[evidence["start"]:evidence["end"]], quote)

    def test_quote_locator_must_match_exactly_once_and_offset_quote_must_match(self):
        claim = {"claim_id": "edge:e1", "claim_type": "graph_relation",
                 "source_refs": [SOURCE["source_id"]], "goal_paths": []}
        repeated = [{"source_ref": SOURCE, "text": "Same phrase. Same phrase."}]
        output = {"decisions": [{"claim_id": "edge:e1", "decision": "supported",
                                 "reason": "ambiguous", "citations": [
                                     {"source_id": SOURCE["source_id"], "quote": "Same phrase."}
                                 ]}]}
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            _parse_decisions(output, [claim], repeated)
        output["decisions"][0]["citations"] = [{"source_id": SOURCE["source_id"], "start": 0,
                                                 "end": len("Same phrase."), "quote": "Wrong."}]
        with self.assertRaisesRegex(ValueError, "does not match"):
            _parse_decisions(output, [claim], repeated)

    def test_prerequisite_all_any_groups_are_individual_review_claims(self):
        for rule in ("all", "any"):
            group = {"group_id": "g-prereq", "rule": rule}
            extra_nodes = [
                node("n-prereq-a", "HTML basics", "topic", ["HTML basics"], [SOURCE["source_id"]]),
                node("n-prereq-b", "Form basics", "topic", ["Form basics"], [SOURCE["source_id"]]),
            ]
            extra_edges = [
                edge("e-a-form", "n-prereq-a", "n-form", "prerequisite", "required", group),
                edge("e-b-form", "n-prereq-b", "n-form", "prerequisite", "required", group),
            ]
            reviewer = SimulatedReviewer()
            report = run_review(candidate(extra_nodes=extra_nodes, extra_edges=extra_edges), reviewer=reviewer)
            group_claim = next(claim for claim in reviewer.last_request["claims"] if claim["claim_type"] == "all_any_prerequisite_group")
            self.assertEqual(group_claim["claim_id"], "prerequisite_group:g-prereq")
            self.assertEqual(group_claim["content"]["rule"], rule)
            self.assertEqual(len(group_claim["content"]["edges"]), 2)
            self.assertEqual(report["status"], "pending")

    def test_optional_application_requirement_is_visible_as_a_review_claim(self):
        application_node = node(
            "n-application", "Publish a form", "application", ["Publish a form"], [SOURCE["source_id"]]
        )
        application_edge = edge(
            "e-application", "n-goal", "n-application", "application", "optional"
        )
        reviewer = SimulatedReviewer()
        report = run_review(
            candidate(extra_nodes=[application_node], extra_edges=[application_edge]),
            reviewer=reviewer,
        )
        relation = next(
            item for item in reviewer.last_request["claims"]
            if item["claim_id"] == "edge:e-application"
        )
        self.assertEqual(relation["content"]["relation"], "application")
        self.assertEqual(relation["content"]["requirement"], "optional")
        self.assertEqual(report["status"], "pending")

    def test_review_includes_candidate_wide_missing_prerequisite_and_boundary_claim(self):
        package = export_review_package(
            candidate(
                extra_nodes=[node("n-script", "Script", "topic", ["JavaScript"], [SOURCE["source_id"]])],
                extra_edges=[edge("e-script", "n-script", "n-form", "prerequisite", "optional",
                                  {"group_id": "script-alternatives", "rule": "any"})],
            ),
            goal=goal(), base_graph=None, materials=MATERIALS,
            generation_identity={"provider_id": "generator", "model": "model-a"},
            attestation_key=ATTESTATION_KEY,
        )
        completeness = next(item for item in package["claims"]
                            if item["claim_type"] == "candidate_relation_completeness")
        self.assertEqual(completeness["claim_id"], "candidate:relation_and_boundary_completeness")
        self.assertIn("e-script", completeness["content"]["changed_edge_ids"])
        self.assertIn("e-script", {edge["edge_id"] for edge in completeness["content"]["affected_relations"]})
        self.assertEqual(completeness["content"]["excluded_topics"], ["online payment"])
        self.assertEqual(completeness["source_refs"], [SOURCE["source_id"]])
        self.assertEqual(completeness["goal_paths"], [
            "spec.boundary.included_topics", "spec.boundary.excluded_topics", "spec.boundary.target_depth"
        ])

    def test_timeout_and_invalid_json_preserve_candidate_as_pending(self):
        for reviewer in (
            SimulatedReviewer(error=TimeoutError("private error")),
            SimulatedReviewer(output="{invalid json"),
        ):
            with self.subTest(reviewer=type(reviewer).__name__):
                report = run_review(reviewer=reviewer)
                self.assertEqual(report["status"], "pending")
                self.assertTrue(report["checks"])

    def test_same_model_with_a_different_prompt_is_not_independent(self):
        identity = reviewer_identity("independent_model", provider_id="provider-a", model="model-x")
        report = review_candidate(
            candidate(), goal=goal(), base_graph=None, materials=MATERIALS,
            reviewer=None, trusted_reviewer=identity,
            generation_identity={"provider_id": "provider-a", "model": "model-x"},
            attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(report["status"], "pending")
        self.assertIn("同一 provider/model", report["reason"])

    def test_same_glm_model_with_host_alias_is_not_independent(self):
        identity = reviewer_identity(
            "independent_model", provider_id="glm", model="glm-4.6v"
        )
        report = review_candidate(
            candidate(), goal=goal(), base_graph=None, materials=MATERIALS,
            reviewer=None, trusted_reviewer=identity,
            generation_identity={"provider_id": "open.bigmodel.cn", "model": "glm-4.6v"},
            attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(report["status"], "pending")
        self.assertIn("同一 provider/model", report["reason"])

    def test_simulated_review_cannot_pass_even_with_all_claims_marked_supported(self):
        reviewer = SimulatedReviewer()
        report = run_review(reviewer=reviewer, identity=reviewer_identity("simulated"))
        self.assertEqual(report["status"], "pending")
        self.assertEqual(report["reviewer"]["kind"], "simulated")
        self.assertTrue(all(item["status"] != "passed" for item in report["checks"]))

    def test_browser_style_status_tampering_breaks_server_signature(self):
        reviewer = SimulatedReviewer()
        cand = candidate()
        report = run_review(cand, reviewer=reviewer)
        tampered = copy.deepcopy(report)
        tampered["status"] = "passed"
        result = validate_review_binding(
            tampered, cand, goal=goal(), base_graph=None, materials=MATERIALS,
            trusted_reviewer=reviewer_identity(), attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(result["status"], "failed")
        self.assertFalse(result["authorized_for_publication"])
        self.assertTrue(any("签名无效" in item for item in result["issues"]))

    def test_generate_then_review_invokes_candidate_factory_once(self):
        calls = []
        reviewer = SimulatedReviewer()
        result = generate_and_review_candidate(
            lambda: calls.append("generated") or candidate(),
            goal=goal(), base_graph=None, materials=MATERIALS,
            reviewer=reviewer, trusted_reviewer=reviewer_identity(),
            attestation_key=ATTESTATION_KEY,
        )
        self.assertEqual(calls, ["generated"])
        self.assertEqual(result["review"]["binding"]["candidate_fingerprint"], _fingerprint(result["candidate"]))
        self.assertEqual(result["review"]["status"], "pending")

    def test_review_does_not_mutate_candidate_input(self):
        original = candidate()
        before = copy.deepcopy(original)
        reviewer = SimulatedReviewer()
        report = run_review(original, reviewer=reviewer)
        self.assertEqual(original, before)
        self.assertEqual(report["binding"]["candidate_fingerprint"], _fingerprint(original))


if __name__ == "__main__":
    unittest.main()
