"""Conservative next-step proposals for formal learning evidence.

This module is an offline decision helper. It reads only a narrow snapshot
assembled by the owning server; it does not authenticate the snapshot, create
checks, grade answers, write learner events, or change capability state.

Required context (all fields are server supplied and minimized):

* ``goal``: only ``goal_id``, ``goal_version``, and confirmed ``status``.
* ``graph``: only goal/version binding and ``nodes`` projected to
  ``node_id``/``scope`` (plus optional ``working_patch_id``).
* ``graph_release``: server-side release/review record bound to the same goal
  and versions, with ``release_status='published'`` and
  ``review_status='passed'``. A graph version alone is insufficient.
* ``target_node_id``: the node to consider. Its scope is read only from the
  uniquely matching node in ``graph``.
* ``capability_state``: a projection of learner state, augmented by A with
  goal id/version. Include only method, graph/version, cutoff and current
  target rows; do not pass the event ledger or event notes.
* ``formal_checks``: minimized server-owned check snapshots with public
  question/template data, outcome, versions and event IDs; omit answers,
  reviewer data and private materials/rubrics.
* ``pending_work``: narrow summaries with goal/node/version/status for active
  checks, proposals, or jobs.
* ``execution_conditions``: a server-computed ``can_start_formal_check``
  decision. This is a precondition for suggesting an executable proposal, not
  an authorization token; A must recheck permission and versions at execution.

Only a public authored check template is selected. The selection preserves
``get_practice_checks()`` order and A's exact capability/coverage/depth plus
context matching rule. The result's ``execution_params`` contains only current
``CheckRequest`` fields. Template identity and version bindings are internal
metadata, never extra request fields.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from typing import Any

from skillsmap_algorithms.assessment.api import get_practice_checks


METHOD_VERSION = "formal-evidence-next-step-v1.1.0"
_DEPTH_RANK = {"basic": 1, "application": 2, "deep": 3}
_SCOPE_KEYS = {"capability_id", "coverage", "depth", "context"}
_KNOWN_EVIDENCE_STATUSES = {
    "unknown",
    "self_reported",
    "assisted_performance",
    "assisted_performance_with_difficulty",
    "assessment_unknown_independence",
    "observed_failure_unknown_independence",
    "observed_difficulty",
    "verified_independent",
    "conflicted",
    "mock_only",
    "learning_activity_only",
    "feedback_only",
    "inconclusive",
}
_PENDING_CHECK_STATUSES = {"draft", "offered"}
_PENDING_WORK_STATUSES = {
    "queued", "running", "pending", "proposed", "awaiting_confirmation",
    "draft", "offered",
}
_TRANSFER_PROOF_VERSION = "trusted-capability-transfer-proof-v1"


def _is_version(value: Any, *, minimum: int = 1) -> bool:
    return type(value) is int and value >= minimum


def _valid_scope(value: Any) -> bool:
    if not isinstance(value, Mapping) or set(value) != _SCOPE_KEYS:
        return False
    capability_id = value.get("capability_id")
    coverage = value.get("coverage")
    depth = value.get("depth")
    context = value.get("context")
    return (
        isinstance(capability_id, str) and bool(capability_id.strip())
        and isinstance(coverage, list) and bool(coverage)
        and all(isinstance(item, str) and bool(item.strip()) for item in coverage)
        and len(set(coverage)) == len(coverage)
        and isinstance(depth, str) and depth in {*_DEPTH_RANK, "unspecified"}
        and isinstance(context, str) and bool(context.strip())
    )


def _scope_matches(target: Mapping[str, Any], offered: Mapping[str, Any]) -> bool:
    """Mirror A's matched_scope and formal_checks.start context condition."""
    if not _valid_scope(target) or not _valid_scope(offered):
        return False
    target_rank = _DEPTH_RANK.get(target.get("depth"), 0)
    offered_rank = _DEPTH_RANK.get(offered.get("depth"), 99)
    return (
        bool(target.get("capability_id"))
        and target["capability_id"] == offered["capability_id"]
        and set(offered["coverage"]).issubset(target["coverage"])
        and offered_rank <= target_rank
        and offered.get("context") == target.get("context")
    )


def _template_public_shape(template: Any) -> bool:
    return (
        isinstance(template, Mapping)
        and set(template) == {"check_id", "scope", "question", "choices", "rubric_version", "status", "grading_mode"}
        and isinstance(template.get("check_id"), str) and bool(template["check_id"].strip())
        and _valid_scope(template.get("scope"))
        and isinstance(template.get("question"), str) and bool(template["question"].strip())
        and isinstance(template.get("choices"), list)
        and all(isinstance(choice, str) and bool(choice.strip()) for choice in template["choices"])
        and isinstance(template.get("rubric_version"), str) and bool(template["rubric_version"].strip())
        and template.get("status") == "offered"
        and template.get("grading_mode") == "deterministic"
    )


def _catalog_snapshot() -> tuple[list[dict[str, Any]], str] | None:
    """Copy and fingerprint public catalog fields, preserving catalog order."""
    try:
        raw = get_practice_checks()
    except Exception:
        return None
    if not isinstance(raw, list) or any(not _template_public_shape(item) for item in raw):
        return None
    ids = [item["check_id"] for item in raw]
    if len(ids) != len(set(ids)):
        return None
    # Fingerprint all public check data A uses to create the offered question.
    canonical = json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return deepcopy(raw), digest


def _result(
    status: str,
    reason: str,
    *,
    goal_id: str | None = None,
    goal_version: int | None = None,
    graph_version: int | None = None,
    node_id: str | None = None,
    scope: Mapping[str, Any] | None = None,
    evidence_status: str | None = None,
    execution_params: Mapping[str, Any] | None = None,
    selection: Mapping[str, Any] | None = None,
    warnings: list[str] | None = None,
    missing_conditions: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "proposal_type": "formal_check" if status == "proposal_ready" else None,
        "goal_id": goal_id,
        "goal_version": goal_version,
        "graph_version": graph_version,
        "node_id": node_id,
        "scope": deepcopy(dict(scope)) if isinstance(scope, Mapping) else None,
        "evidence_status": evidence_status,
        "execution_params": deepcopy(dict(execution_params)) if isinstance(execution_params, Mapping) else None,
        "selection": deepcopy(dict(selection)) if isinstance(selection, Mapping) else None,
        "reasons": [reason],
        "warnings": list(warnings or []),
        "missing_conditions": list(missing_conditions or []),
        "proposal_only": True,
        "executed": False,
        "method_version": METHOD_VERSION,
    }


def _bound_result(
    status: str,
    reason: str,
    *,
    goal: Mapping[str, Any],
    graph: Mapping[str, Any],
    node_id: str | None = None,
    scope: Mapping[str, Any] | None = None,
    evidence_status: str | None = None,
    warnings: list[str] | None = None,
    missing_conditions: list[str] | None = None,
) -> dict[str, Any]:
    return _result(
        status, reason,
        goal_id=goal.get("goal_id") if isinstance(goal.get("goal_id"), str) else None,
        goal_version=goal.get("goal_version") if _is_version(goal.get("goal_version")) else None,
        graph_version=graph.get("graph_version") if _is_version(graph.get("graph_version"), minimum=0) else None,
        node_id=node_id,
        scope=scope,
        evidence_status=evidence_status,
        warnings=warnings,
        missing_conditions=missing_conditions,
    )


def _node_for(graph: Mapping[str, Any], target_node_id: Any) -> tuple[Mapping[str, Any] | None, str | None]:
    nodes = graph.get("nodes")
    if not isinstance(target_node_id, str) or not target_node_id.strip():
        return None, "target_node_id must identify a current graph node"
    if not isinstance(nodes, list):
        return None, "graph.nodes must be a list"
    if any(not isinstance(node, Mapping) or set(node) != {"node_id", "scope"} for node in nodes):
        return None, "graph nodes must be minimized to node_id and scope"
    ids = [node.get("node_id") for node in nodes if isinstance(node, Mapping)]
    string_ids = [value for value in ids if isinstance(value, str)]
    if len(string_ids) != len(set(string_ids)) or len(string_ids) != len(ids):
        return None, "graph contains duplicate node identities"
    matches = [node for node in nodes if isinstance(node, Mapping) and node.get("node_id") == target_node_id]
    if not matches:
        return None, "target node does not exist in the current graph"
    node = matches[0]
    if not _valid_scope(node.get("scope")):
        return None, "current graph node has a missing or invalid scope"
    return node, None


def _bound_matches(item: Mapping[str, Any], goal_id: str, node_id: str, goal_version: int, graph_version: int) -> bool:
    return (
        item.get("goal_id") == goal_id
        and item.get("node_id") == node_id
        and item.get("goal_version") == goal_version
        and item.get("graph_version") == graph_version
    )


def _formal_check_bindings(
    raw_checks: Any,
    *,
    goal_id: str,
    node_id: str,
    goal_version: int,
    graph_version: int,
    node_scope: Mapping[str, Any],
) -> tuple[list[Mapping[str, Any]], str | None]:
    if not isinstance(raw_checks, list):
        return [], "formal_checks must be a server-owned list"
    current: list[Mapping[str, Any]] = []
    for item in raw_checks:
        if not isinstance(item, Mapping):
            return [], "formal_checks contains a non-object record"
        if set(item) != {"check_id", "goal_id", "node_id", "goal_version", "graph_version", "check_version", "check", "event_ids", "outcome"}:
            return [], "formal_checks contains answer or private review data; pass minimized records only"
        if item.get("goal_id") != goal_id or item.get("node_id") != node_id:
            continue
        check = item.get("check")
        if not isinstance(check, Mapping):
            return [], "a current-node formal check has no public check snapshot"
        if set(check) != {"check_id", "scope", "question", "choices", "rubric_version", "status", "grading_mode"}:
            return [], "formal check snapshot contains private fields"
        status = check.get("status")
        if not isinstance(status, str) or status not in {"draft", "offered", "answered", "declined"}:
            return [], "a current-node formal check has an unknown status"
        same_versions = (
            _is_version(item.get("goal_version")) and item.get("goal_version") == goal_version
            and _is_version(item.get("graph_version")) and item.get("graph_version") == graph_version
        )
        offered_scope = check.get("scope")
        same_scope = _scope_matches(node_scope, offered_scope)
        if status in _PENDING_CHECK_STATUSES and (not same_versions or not same_scope):
            return [], "a pending check for this node is stale or scope-mismatched"
        if same_versions and not same_scope:
            return [], "a formal check at current versions is not scoped to the current node"
        if same_versions and same_scope:
            event_ids = item.get("event_ids")
            if (
                not isinstance(item.get("check_id"), str) or not item["check_id"].strip()
                or not _is_version(item.get("check_version"))
                or not isinstance(event_ids, list)
                or any(not isinstance(event_id, str) or not event_id.strip() for event_id in event_ids)
            ):
                return [], "a current formal check is missing its version/event binding"
            current.append(item)
    return current, None


def _pending_work_status(
    raw_work: Any,
    *,
    goal_id: str,
    node_id: str,
    goal_version: int,
    graph_version: int,
) -> tuple[str | None, str | None]:
    if not isinstance(raw_work, list):
        return "needs_input", "pending_work must be a server-owned list"
    for item in raw_work:
        if not isinstance(item, Mapping):
            return "needs_review", "pending_work contains an invalid record"
        if set(item) != {"goal_id", "node_id", "goal_version", "graph_version", "kind", "status"}:
            return "needs_review", "pending_work must contain only binding and status fields"
        if (
            not isinstance(item.get("goal_id"), str) or not item["goal_id"].strip()
            or item.get("node_id") is not None and not isinstance(item.get("node_id"), str)
            or not _is_version(item.get("goal_version"))
            or not _is_version(item.get("graph_version"), minimum=0)
            or not isinstance(item.get("kind"), str) or not item["kind"].strip()
            or not isinstance(item.get("status"), str) or not item["status"].strip()
        ):
            return "needs_review", "pending_work has an invalid binding or status"
        if item.get("goal_id") != goal_id:
            continue
        work_node_id = item.get("node_id")
        if work_node_id is not None and not isinstance(work_node_id, str):
            return "needs_review", "pending_work has an invalid node binding"
        if work_node_id not in (None, node_id):
            continue
        work_status = item.get("status")
        if not isinstance(work_status, str) or work_status not in _PENDING_WORK_STATUSES:
            continue
        if (
            not _is_version(item.get("goal_version")) or item.get("goal_version") != goal_version
            or not _is_version(item.get("graph_version"), minimum=0) or item.get("graph_version") != graph_version
        ):
            return "needs_review", "related pending work is not bound to the current goal/graph versions"
        return "waiting", "a matching formal check, proposal, or task is already pending"
    return None, None


def _current_evidence_target(
    state: Any,
    *,
    goal_id: str,
    node_id: str,
    goal_version: int,
    graph_version: int,
    node_scope: Mapping[str, Any],
) -> tuple[Mapping[str, Any] | None, str | None]:
    if not isinstance(state, Mapping):
        return None, "capability_state must be a server-computed learner-state snapshot"
    if (
        state.get("goal_id") != goal_id
        or set(state).difference({"state_version", "goal_id", "goal_version", "graph_version", "history_cutoff", "current_graph_targets"})
        or not _is_version(state.get("goal_version"))
        or state.get("goal_version") != goal_version
        or not _is_version(state.get("graph_version"), minimum=0)
        or state.get("graph_version") != graph_version
    ):
        return None, "capability_state is stale or bound to a different goal/graph"
    if not isinstance(state.get("state_version"), str) or not state["state_version"].strip():
        return None, "capability_state is missing its method version"
    if not isinstance(state.get("history_cutoff"), str) or not state["history_cutoff"].strip():
        return None, "capability_state is missing its history cutoff"
    targets = state.get("current_graph_targets")
    if not isinstance(targets, list):
        return None, "capability_state.current_graph_targets must be a list"
    matches = [target for target in targets if isinstance(target, Mapping) and target.get("node_id") == node_id]
    if len(matches) != 1:
        return None, "capability_state must contain exactly one target row for this node"
    target = matches[0]
    if set(target).difference({"goal_id", "node_id", "scope", "capability_id", "matched_scope", "evidence_status", "event_refs", "conflicts", "coverage_status"}):
        return None, "capability evidence target includes event details; pass only the current summary row"
    if target.get("goal_id") != goal_id or target.get("scope") != node_scope:
        return None, "capability evidence target does not match the current graph node"
    status = target.get("evidence_status")
    if not isinstance(status, str) or status not in _KNOWN_EVIDENCE_STATUSES:
        return None, "capability evidence status is absent or unknown to this method version"
    refs = target.get("event_refs")
    if not isinstance(refs, list) or any(not isinstance(ref, str) or not ref.strip() for ref in refs):
        return None, "capability evidence target has invalid event references"
    coverage_status = target.get("coverage_status")
    if not isinstance(coverage_status, str) or coverage_status not in {"matched", "insufficient_or_unmapped"}:
        return None, "capability evidence target has an unknown coverage status"
    if status == "verified_independent" and target.get("coverage_status") != "matched":
        return None, "verified capability status has no matched current scope"
    return target, None


def _is_full_current_independent_evidence(
    record: Mapping[str, Any],
    *,
    goal_id: str,
    node_id: str,
    goal_version: int,
    graph_version: int,
    node_scope: Mapping[str, Any],
    current_event_refs: set[str],
) -> bool:
    check = record.get("check")
    outcome = record.get("outcome")
    event_ids = record.get("event_ids")
    if not isinstance(check, Mapping) or not isinstance(outcome, Mapping) or not isinstance(event_ids, list):
        return False
    covered = outcome.get("coverage")
    return (
        _bound_matches(record, goal_id, node_id, goal_version, graph_version)
        and check.get("status") == "answered"
        and _scope_matches(node_scope, check.get("scope"))
        and outcome.get("result") == "passed"
        and outcome.get("independence") == "independent"
        and outcome.get("grading_mode") in {"deterministic", "human_reviewed"}
        and isinstance(covered, list)
        and all(isinstance(item, str) and item for item in covered)
        and set(covered).issubset(set(check["scope"]["coverage"]))
        and set(node_scope["coverage"]).issubset(set(covered))
        and any(isinstance(event_id, str) and event_id in current_event_refs for event_id in event_ids)
    )


def _parse_bound_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def transfer_mapping_binding_fingerprint(mapping: Mapping[str, Any]) -> str:
    """Fingerprint the exact mapping fields an already-verified review binds.

    This is an anti-mixup binding, not a signature and not an authorization
    check. A must still verify the stored reviewer signature before producing
    the sidecar.
    """
    binding = {key: value for key, value in mapping.items() if key != "review"}
    canonical = json.dumps(binding, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validate_server_transfer_proof(
    proof: Any,
    *,
    owner_goal_id: str,
    owner_goal_version: int,
    target_graph_version: int,
    target_node_id: str,
    target_scope: Mapping[str, Any],
    target_history_cutoff: str,
    current_target_refs: set[str],
) -> str | None:
    """Validate the shape and bindings of one A-constructed trusted sidecar.

    The sidecar's origin is a server trust boundary: callers must invoke the
    authenticated transfer/review services before constructing it. This
    function has no key and cannot authenticate a signature itself.
    """
    proof_keys = {"protocol_version", "owner_id", "history_cutoff", "mapping", "source", "target"}
    if not isinstance(proof, Mapping) or set(proof) != proof_keys:
        return "trusted_transfer_proof_shape_invalid"
    owner_id = proof.get("owner_id")
    cutoff = proof.get("history_cutoff")
    if proof.get("protocol_version") != _TRANSFER_PROOF_VERSION:
        return "trusted_transfer_proof_version_unknown"
    if not isinstance(owner_id, str) or not owner_id.strip():
        return "trusted_transfer_owner_missing"
    cutoff_time = _parse_bound_time(cutoff)
    if cutoff_time is None or cutoff != target_history_cutoff:
        return "trusted_transfer_history_cutoff_mismatch"

    mapping = proof.get("mapping")
    source = proof.get("source")
    target = proof.get("target")
    mapping_keys = {
        "transfer_id", "status", "direction", "source_goal_id", "source_node_id",
        "source_goal_version", "source_graph_version", "target_goal_id", "target_node_id",
        "target_goal_version", "target_graph_version", "source_scope", "target_scope", "review",
    }
    source_keys = {
        "owner_id", "goal_id", "node_id", "goal_version", "graph_version", "scope",
        "evidence_status", "coverage_status", "event_refs", "conflicts", "trusted_event_ids",
        "formal_checks", "events", "history_cutoff",
    }
    target_keys = {
        "owner_id", "goal_id", "node_id", "goal_version", "graph_version", "scope",
        "event_refs", "event_origins", "history_cutoff",
    }
    if not isinstance(mapping, Mapping) or set(mapping) != mapping_keys:
        return "trusted_transfer_mapping_binding_invalid"
    if not isinstance(source, Mapping) or set(source) != source_keys:
        return "trusted_transfer_source_snapshot_invalid"
    if not isinstance(target, Mapping) or set(target) != target_keys:
        return "trusted_transfer_target_snapshot_invalid"

    for snapshot in (source, target):
        if (
            snapshot.get("owner_id") != owner_id
            or not isinstance(snapshot.get("goal_id"), str) or not snapshot["goal_id"].strip()
            or not isinstance(snapshot.get("node_id"), str) or not snapshot["node_id"].strip()
            or not _is_version(snapshot.get("goal_version"))
            or not _is_version(snapshot.get("graph_version"), minimum=0)
            or not _valid_scope(snapshot.get("scope"))
            or snapshot.get("history_cutoff") != cutoff
        ):
            return "trusted_transfer_goal_node_scope_or_version_invalid"
    if source["goal_id"] == target["goal_id"]:
        return "trusted_transfer_must_cross_goals"
    if (
        target["goal_id"] != owner_goal_id
        or target["goal_version"] != owner_goal_version
        or target["graph_version"] != target_graph_version
        or target["node_id"] != target_node_id
        or target["scope"] != target_scope
    ):
        return "trusted_transfer_target_is_stale_or_out_of_scope"

    from skillsmap_algorithms.learner_modeling.transfers import same_scope, projected_event_id

    if not same_scope(source["scope"], target["scope"], identity=False):
        return "trusted_transfer_scopes_are_not_equivalent"
    review = mapping.get("review")
    if (
        not isinstance(review, Mapping)
        or set(review) != {"verified_by", "status", "reviewer_id", "binding_fingerprint"}
        or review.get("verified_by") != "capability_transfers.reviewed"
        or review.get("status") != "valid"
        or not isinstance(review.get("reviewer_id"), str) or not review["reviewer_id"].strip()
        or not isinstance(review.get("binding_fingerprint"), str) or not review["binding_fingerprint"].strip()
        or review.get("binding_fingerprint") != transfer_mapping_binding_fingerprint(mapping)
    ):
        return "trusted_transfer_equivalence_review_not_server_verified"
    if (
        not isinstance(mapping.get("transfer_id"), str) or not mapping["transfer_id"].strip()
        or mapping.get("status") != "active"
        or mapping.get("direction") != "source_to_target"
        or mapping.get("source_goal_id") != source["goal_id"]
        or mapping.get("source_node_id") != source["node_id"]
        or mapping.get("source_goal_version") != source["goal_version"]
        or mapping.get("source_graph_version") != source["graph_version"]
        or mapping.get("target_goal_id") != target["goal_id"]
        or mapping.get("target_node_id") != target["node_id"]
        or mapping.get("target_goal_version") != target["goal_version"]
        or mapping.get("target_graph_version") != target["graph_version"]
        or mapping.get("source_scope") != source["scope"]
        or mapping.get("target_scope") != target["scope"]
    ):
        return "trusted_transfer_mapping_binding_invalid"

    source_refs = source.get("event_refs")
    trusted_ids = source.get("trusted_event_ids")
    conflicts = source.get("conflicts")
    records = source.get("events")
    source_checks = source.get("formal_checks")
    if (
        source.get("evidence_status") != "verified_independent"
        or source.get("coverage_status") != "matched"
        or not isinstance(source_refs, list) or not source_refs
        or any(not isinstance(ref, str) or not ref.strip() for ref in source_refs)
        or len(source_refs) != len(set(source_refs))
        or not isinstance(trusted_ids, list)
        or any(not isinstance(ref, str) or not ref.strip() for ref in trusted_ids)
        or len(trusted_ids) != len(set(trusted_ids))
        or not set(trusted_ids).issubset(set(source_refs))
        or conflicts != []
        or not isinstance(records, list)
        or not isinstance(source_checks, list)
    ):
        return "trusted_transfer_source_evidence_incomplete_or_conflicted"

    event_by_id: dict[str, Mapping[str, Any]] = {}
    event_keys = {"event_id", "node_id", "scope", "recorded_at", "occurred_at", "supersedes_event_id", "status"}
    superseded: set[str] = set()
    for event in records:
        if not isinstance(event, Mapping) or set(event) != event_keys:
            return "trusted_transfer_source_event_binding_invalid"
        event_id = event.get("event_id")
        if not isinstance(event_id, str) or not event_id.strip() or event_id in event_by_id:
            return "trusted_transfer_source_event_identity_conflict"
        if (
            event.get("node_id") != source["node_id"]
            or event.get("scope") != source["scope"]
            or event.get("status") != "current"
        ):
            return "trusted_transfer_source_event_not_current"
        recorded_at = _parse_bound_time(event.get("recorded_at"))
        occurred_at = _parse_bound_time(event.get("occurred_at"))
        if recorded_at is None or occurred_at is None or recorded_at > cutoff_time or occurred_at > cutoff_time:
            return "trusted_transfer_source_event_outside_history_cutoff"
        supersedes = event.get("supersedes_event_id")
        if supersedes is not None and (not isinstance(supersedes, str) or not supersedes.strip()):
            return "trusted_transfer_source_event_correction_binding_invalid"
        if supersedes:
            superseded.add(supersedes)
        event_by_id[event_id] = event
    if not set(source_refs).issubset(event_by_id):
        return "trusted_transfer_source_event_binding_incomplete"
    if not set(trusted_ids).issubset(event_by_id):
        return "trusted_transfer_source_trusted_event_missing"
    if set(trusted_ids).intersection(superseded):
        return "trusted_transfer_source_evidence_corrected"

    supporting_ids: set[str] = set()
    for record in source_checks:
        if not isinstance(record, Mapping) or set(record) != {"check_id", "goal_id", "node_id", "goal_version", "graph_version", "check_version", "check", "event_ids", "outcome"}:
            return "trusted_transfer_source_formal_check_invalid"
        check = record.get("check")
        outcome = record.get("outcome")
        event_ids = record.get("event_ids")
        if not isinstance(check, Mapping) or set(check) != {"check_id", "scope", "question", "choices", "rubric_version", "status", "grading_mode"}:
            return "trusted_transfer_source_formal_check_invalid"
        if not isinstance(outcome, Mapping) or not isinstance(event_ids, list):
            return "trusted_transfer_source_formal_check_invalid"
        if (
            not isinstance(record.get("check_id"), str) or not record["check_id"].strip()
            or check.get("check_id") != record.get("check_id")
            or outcome.get("check_id") not in (None, record.get("check_id"))
        ):
            return "trusted_transfer_source_formal_check_binding_mismatch"
        covered = outcome.get("coverage")
        valid = (
            record.get("goal_id") == source["goal_id"]
            and record.get("node_id") == source["node_id"]
            and record.get("goal_version") == source["goal_version"]
            and record.get("graph_version") == source["graph_version"]
            and _is_version(record.get("check_version"))
            and check.get("status") == "answered"
            and _scope_matches(source["scope"], check.get("scope"))
            and outcome.get("result") == "passed"
            and outcome.get("independence") == "independent"
            and outcome.get("grading_mode") in {"deterministic", "human_reviewed"}
            and isinstance(covered, list)
            and all(isinstance(item, str) and item for item in covered)
            and set(source["scope"]["coverage"]).issubset(set(covered))
            and set(covered).issubset(set(check["scope"]["coverage"]))
            and all(isinstance(event_id, str) and event_id.strip() for event_id in event_ids)
        )
        if valid:
            supporting_ids.update(set(event_ids).intersection(trusted_ids))
    if not supporting_ids:
        return "trusted_transfer_source_has_no_current_independent_check_event"
    if not supporting_ids.issubset(event_by_id) or supporting_ids.intersection(superseded):
        return "trusted_transfer_source_check_event_missing_or_corrected"

    target_refs = target.get("event_refs")
    origins = target.get("event_origins")
    if (
        not isinstance(target_refs, list)
        or any(not isinstance(ref, str) or not ref.strip() for ref in target_refs)
        or len(target_refs) != len(set(target_refs))
        or not set(target_refs).issubset(current_target_refs)
        or not isinstance(origins, list)
    ):
        return "trusted_transfer_projection_snapshot_invalid"
    origin_by_projection: dict[str, str] = {}
    for origin in origins:
        if not isinstance(origin, Mapping) or set(origin) != {"projected_event_id", "source_event_id"}:
            return "trusted_transfer_projection_origin_invalid"
        projected, source_id = origin.get("projected_event_id"), origin.get("source_event_id")
        if (
            not isinstance(projected, str) or not projected.strip()
            or not isinstance(source_id, str) or not source_id.strip()
            or projected in origin_by_projection
            or projected != projected_event_id(mapping["transfer_id"], source_id)
        ):
            return "trusted_transfer_projection_origin_invalid"
        origin_by_projection[projected] = source_id
    for source_id in supporting_ids:
        projected = projected_event_id(mapping["transfer_id"], source_id)
        if origin_by_projection.get(projected) != source_id or projected not in target_refs:
            return "trusted_transfer_projection_does_not_bind_source_check_event"
    return None


def _same_public_template(check: Mapping[str, Any], template: Mapping[str, Any]) -> bool:
    """Match a FormalCheckRecord's displayed public template (row id is replaced)."""
    return all(check.get(key) == template.get(key) for key in (
        "scope", "question", "choices", "rubric_version", "grading_mode",
    ))


def propose_evidence_next_step(
    context: Mapping[str, Any],
    *,
    server_transfer_proofs: Any = None,
) -> dict[str, Any]:
    """Propose a scoped formal check, or explain why no action is safe.

    The function does not perform I/O or mutation. Required fields are kept
    intentionally narrow; the caller should project only these server-owned
    values instead of passing conversation text, private rubrics, or raw
    learner-event notes. ``server_transfer_proofs`` is a separate server-only
    keyword sidecar; it must never be copied from the public request context.
    """
    required = {
        "goal", "graph", "graph_release", "target_node_id", "capability_state",
        "formal_checks", "pending_work", "execution_conditions",
    }
    if not isinstance(context, Mapping):
        return _result("needs_input", "context must be an authorized server snapshot", missing_conditions=["context"])
    if any(not isinstance(key, str) for key in context):
        return _result("needs_input", "context keys must be strings", missing_conditions=["json_object_context"])
    missing = sorted(required.difference(context))
    extras = sorted(set(context).difference(required))
    if missing:
        return _result("needs_input", "required server snapshot fields are missing", missing_conditions=missing)
    if extras:
        return _result("needs_input", "context contains unsupported fields; pass only the documented server snapshot", missing_conditions=[f"unsupported:{key}" for key in extras])

    goal, graph, release = context.get("goal"), context.get("graph"), context.get("graph_release")
    if not isinstance(goal, Mapping) or not isinstance(graph, Mapping) or not isinstance(release, Mapping):
        return _result("needs_input", "goal, graph and graph_release must be objects", missing_conditions=["valid_goal_graph_release"])
    if set(goal).difference({"goal_id", "goal_version", "status"}):
        return _result("needs_input", "goal snapshot contains unrelated private fields", missing_conditions=["minimized_goal_snapshot"])
    if set(graph).difference({"goal_id", "goal_version", "graph_version", "nodes", "working_patch_id"}):
        return _result("needs_input", "graph snapshot contains unrelated content; pass only node identities and scopes", missing_conditions=["minimized_graph_snapshot"])
    if set(release).difference({"goal_id", "goal_version", "graph_version", "release_status", "review_status"}):
        return _result("needs_input", "graph release snapshot contains unsupported fields", missing_conditions=["minimized_graph_release_snapshot"])
    goal_id, goal_version = goal.get("goal_id"), goal.get("goal_version")
    graph_goal_id, graph_goal_version, graph_version = graph.get("goal_id"), graph.get("goal_version"), graph.get("graph_version")
    if not isinstance(goal_id, str) or not goal_id.strip() or not _is_version(goal_version):
        return _result("needs_input", "goal identity or version is invalid", missing_conditions=["confirmed_goal_identity_and_version"])
    if graph_goal_id != goal_id or graph_goal_version != goal_version or not _is_version(graph_version, minimum=0):
        return _result("needs_review", "current graph is not bound to the current goal version", goal_id=goal_id, goal_version=goal_version, graph_version=graph_version if _is_version(graph_version, minimum=0) else None, missing_conditions=["current_graph_binding"])
    if goal.get("status") != "confirmed":
        return _result("needs_review", "the learning goal has not been confirmed", goal_id=goal_id, goal_version=goal_version, graph_version=graph_version, missing_conditions=["confirmed_goal"])

    node, node_error = _node_for(graph, context.get("target_node_id"))
    if node_error:
        return _result("needs_input", node_error, goal_id=goal_id, goal_version=goal_version, graph_version=graph_version, missing_conditions=["unique_current_graph_node"])
    node_id = node["node_id"]
    node_scope = deepcopy(dict(node["scope"]))
    base = {"goal": goal, "graph": graph, "node_id": node_id, "scope": node_scope}

    if graph_version == 0 or graph.get("working_patch_id") is not None:
        return _bound_result("needs_review", "version-0 or working graph cannot authorize a formal check", **base, missing_conditions=["formally_released_graph"])
    release_binding = (release.get("goal_id"), release.get("goal_version"), release.get("graph_version"))
    if not _is_version(release.get("goal_version")) or not _is_version(release.get("graph_version")):
        release_binding = (None, None, None)
    if release_binding != (goal_id, goal_version, graph_version):
        return _bound_result("needs_review", "graph release/review record is stale or belongs to another graph", **base, missing_conditions=["current_graph_release_binding"])
    if release.get("release_status") != "published" or release.get("review_status") != "passed":
        return _bound_result("needs_review", "current graph lacks a passed review and published release", **base, missing_conditions=["published_graph_with_passed_review"])

    state_target, state_error = _current_evidence_target(
        context.get("capability_state"), goal_id=goal_id, node_id=node_id,
        goal_version=goal_version, graph_version=graph_version, node_scope=node_scope,
    )
    if state_error:
        return _bound_result("needs_review", state_error, **base, missing_conditions=["current_scope_bound_capability_state"])
    evidence_status = state_target["evidence_status"]
    current_refs = set(state_target["event_refs"])

    current_checks, check_error = _formal_check_bindings(
        context.get("formal_checks"), goal_id=goal_id, node_id=node_id,
        goal_version=goal_version, graph_version=graph_version, node_scope=node_scope,
    )
    if check_error:
        return _bound_result("needs_review", check_error, **base, evidence_status=evidence_status, missing_conditions=["consistent_formal_check_snapshot"])
    if not isinstance(context.get("pending_work"), list):
        return _bound_result("needs_input", "pending_work must be a server-owned list", **base, evidence_status=evidence_status, missing_conditions=["pending_work_snapshot"])

    if evidence_status == "conflicted":
        return _bound_result("needs_review", "current evidence conflicts; resolve the record before proposing another check", **base, evidence_status=evidence_status, missing_conditions=["resolve_evidence_conflict"])

    verified_records = [record for record in current_checks if _is_full_current_independent_evidence(
        record, goal_id=goal_id, node_id=node_id, goal_version=goal_version,
        graph_version=graph_version, node_scope=node_scope, current_event_refs=current_refs,
    )]
    if evidence_status == "verified_independent":
        if verified_records:
            return _bound_result("already_supported", "current independent evidence covers the full node scope; avoid a duplicate check", **base, evidence_status=evidence_status, warnings=["No formal check was created or capability state changed."])
        if server_transfer_proofs is not None:
            if not isinstance(server_transfer_proofs, list) or not server_transfer_proofs:
                transfer_error = "trusted_transfer_sidecar_missing_or_invalid"
            else:
                transfer_errors = [
                    error for proof in server_transfer_proofs
                    if (error := _validate_server_transfer_proof(
                        proof,
                        owner_goal_id=goal_id,
                        owner_goal_version=goal_version,
                        target_graph_version=graph_version,
                        target_node_id=node_id,
                        target_scope=node_scope,
                        target_history_cutoff=context["capability_state"]["history_cutoff"],
                        current_target_refs=current_refs,
                    )) is not None
                ]
                transfer_error = transfer_errors[0] if transfer_errors else None
            if transfer_error is None:
                supported = _bound_result(
                    "already_supported",
                    "current full-scope independent evidence is supported by a server-verified capability mapping",
                    **base, evidence_status=evidence_status,
                    warnings=["Evidence is projected from a separately reviewed source goal; no current-target FormalCheckRecord was fabricated.", "No formal check was created and capability state was not changed."],
                )
                supported["transfer_sources"] = [{
                    "transfer_id": proof["mapping"]["transfer_id"],
                    "source_goal_id": proof["source"]["goal_id"],
                    "source_node_id": proof["source"]["node_id"],
                    "source_goal_version": proof["source"]["goal_version"],
                    "source_graph_version": proof["source"]["graph_version"],
                } for proof in server_transfer_proofs]
                return supported
            return _bound_result(
                "needs_review",
                "capability ledger reports independent evidence but the server transfer proof is incomplete, stale, or inconsistent",
                **base, evidence_status=evidence_status,
                missing_conditions=["valid_server_verified_transfer_proof", transfer_error],
            )
        return _bound_result("needs_review", "ledger reports verified evidence without a current, fully bound formal-check record", **base, evidence_status=evidence_status, missing_conditions=["corroborating_current_formal_check_record", "server_verified_transfer_proof_if_cross_goal"])
    if verified_records:
        # The ledger and its event references should reflect a valid current record.
        return _bound_result("needs_review", "formal check snapshot and capability-state summary disagree", **base, evidence_status=evidence_status, missing_conditions=["consistent_ledger_and_formal_check_snapshot"])

    for record in current_checks:
        check = record.get("check")
        if isinstance(check, Mapping) and check.get("status") in _PENDING_CHECK_STATUSES:
            return _bound_result("waiting", "a formal check for this current node is already awaiting an answer or review", **base, evidence_status=evidence_status, warnings=["The pending record is bound to the current goal, graph and node scope."])

    pending_status, pending_reason = _pending_work_status(
        context.get("pending_work"), goal_id=goal_id, node_id=node_id,
        goal_version=goal_version, graph_version=graph_version,
    )
    if pending_status:
        return _bound_result(pending_status, pending_reason or "pending work prevents a new proposal", **base, evidence_status=evidence_status, missing_conditions=["resolve_pending_work"] if pending_status == "needs_review" else [])

    conditions = context.get("execution_conditions")
    if not isinstance(conditions, Mapping) or set(conditions) != {"can_start_formal_check"} or type(conditions.get("can_start_formal_check")) is not bool:
        return _bound_result("needs_input", "server execution conditions are missing or invalid", **base, evidence_status=evidence_status, missing_conditions=["server_can_start_formal_check_decision"])
    if conditions["can_start_formal_check"] is not True:
        return _bound_result("blocked", "the server currently disallows starting a formal check", **base, evidence_status=evidence_status, missing_conditions=["formal_check_permission_or_availability"])

    catalog_result = _catalog_snapshot()
    if catalog_result is None:
        return _bound_result("needs_review", "public authored check catalog is unavailable or malformed", **base, evidence_status=evidence_status, missing_conditions=["valid_public_check_catalog"])
    catalog, catalog_fingerprint = catalog_result
    matches = [item for item in catalog if _scope_matches(node_scope, item["scope"])]
    if not matches:
        return _bound_result(
            "unsupported", "no public authored rule check matches this exact capability, scope, depth and context", **base,
            evidence_status=evidence_status,
            warnings=["A may offer its existing authorized human-authored custom-check path; this algorithm does not create a question or assign an observer."],
            missing_conditions=["matching_authored_check_template"],
        )

    selected = matches[0]  # A formal_checks.start selects the first such item.
    for record in current_checks:
        check = record.get("check")
        if not isinstance(check, Mapping) or check.get("status") not in {"answered", "declined"}:
            continue
        if _same_public_template(check, selected):
            if check.get("status") == "declined":
                return _bound_result(
                    "needs_input", "the first template A would select was already declined; wait for a new user choice", **base,
                    evidence_status=evidence_status,
                    warnings=["Do not automatically recreate a declined check. A may ask whether the learner wants the same check or a different path."],
                    missing_conditions=["user_choice_after_declined_check"],
                )
            return _bound_result(
                "needs_review", "A's default first matching template already has a current answer; do not create a duplicate or silently select another template", **base,
                evidence_status=evidence_status,
                warnings=["The answered template does not independently establish full-node mastery. A must review the existing record or provide an explicit template-selection adapter."],
                missing_conditions=["resolve_existing_answer_or_explicit_template_selection"],
            )

    warnings = [
        "This is a proposal only. It does not create a formal check, execute it, or establish passed/verified_independent.",
        f"Current capability evidence is {evidence_status}; that status is not changed by this proposal.",
        "A must recheck owner permission, goal/graph versions, release status, node scope, pending work, and the current first-match template before execution.",
    ]
    if evidence_status in {"self_reported", "assisted_performance", "assisted_performance_with_difficulty", "assessment_unknown_independence", "observed_failure_unknown_independence", "mock_only", "learning_activity_only", "feedback_only", "inconclusive", "unknown", "observed_difficulty"}:
        warnings.append("Self-report, feedback, assisted answers, unknown independence, or a failed check are not independent mastery evidence.")
    selection = {
        "template_id": selected["check_id"],
        "template_scope": deepcopy(selected["scope"]),
        "rubric_version": selected["rubric_version"],
        "catalog_fingerprint": catalog_fingerprint,
        "matching_template_count": len(matches),
        "selection_index": 0,
        "selection_rule": "first matching public template in get_practice_checks() order, matching A formal_checks.start",
        "scope_coverage_is_partial": set(selected["scope"]["coverage"]) != set(node_scope["coverage"]),
    }
    if selection["scope_coverage_is_partial"]:
        warnings.append("The selected check covers only part of the node scope; its result cannot establish mastery of the full node.")
    return _result(
        "proposal_ready", "a current public authored check matches the first template A would select",
        goal_id=goal_id, goal_version=goal_version, graph_version=graph_version,
        node_id=node_id, scope=node_scope, evidence_status=evidence_status,
        execution_params={"goal_id": goal_id, "node_id": node_id, "scope": node_scope},
        selection=selection, warnings=warnings,
    )
