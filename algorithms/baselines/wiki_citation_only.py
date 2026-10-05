"""Evaluation-only citation and owner gate comparator without conflict/version rules."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping


METHOD_VERSION = "wiki-citation-owner-gate-only-0.2.0"


def compile_cited_proposals(
    context: Mapping[str, Any],
    *,
    citation_validation: bool = True,
    owner_gate: bool = True,
    conflict_handling: bool = False,
    correction_lineage: bool = False,
) -> dict[str, Any]:
    """Build offline proposals with independently switchable evaluation rules.

    This comparator is not a writer. Its switches exist to run one-factor ablations
    against an otherwise identical citation/owner-gate baseline.
    """
    events = {str(item.get("event_id")): item for item in context.get("events", []) if isinstance(item, Mapping) and item.get("event_id")}
    sources = {str(item.get("source_id")): item for item in context.get("knowledge_sources", []) if isinstance(item, Mapping) and item.get("source_id")}
    auth = context.get("authorization_context") if isinstance(context.get("authorization_context"), Mapping) else {}
    existing = context.get("existing_wiki") if isinstance(context.get("existing_wiki"), Mapping) else {}
    existing_items = [item for item in existing.get("items", []) if isinstance(item, Mapping)]
    changes: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for candidate in context.get("candidates", []):
        if not isinstance(candidate, Mapping) or not candidate.get("candidate_id"):
            rejected.append({"candidate_id": None, "reason_codes": ["candidate_id_required"]})
            continue
        candidate_id = str(candidate["candidate_id"])
        visibility = candidate.get("visibility")
        owner_id = candidate.get("owner_id")
        event_refs = list(dict.fromkeys(str(value) for value in candidate.get("event_refs", []) if value))
        source_refs = list(dict.fromkeys(str(value) for value in candidate.get("source_refs", []) if value))
        reasons: list[str] = []
        if citation_validation and any(ref not in events for ref in event_refs):
            reasons.append("missing_or_conflicted_learning_event_reference")
        if citation_validation and any(ref not in sources for ref in source_refs):
            reasons.append("missing_or_conflicted_knowledge_source_reference")
        if owner_gate and visibility == "private" and (
            not auth.get("can_write_private_wiki")
            or owner_id != auth.get("private_wiki_owner_id")
            or owner_id != auth.get("authorized_event_owner_id")
        ):
            reasons.append("private_owner_not_authorized")
        if owner_gate and visibility == "domain" and event_refs and not (
            auth.get("can_publish_domain_wiki")
            and auth.get("consent_allows_publication")
            and auth.get("deidentification_reviewed")
        ):
            reasons.append("private_event_not_authorized_for_domain")
        if reasons:
            rejected.append({"candidate_id": candidate_id, "reason_codes": reasons})
            continue
        status = "proposed"
        conflicts: list[str] = []
        supersedes_item_id = None
        if conflict_handling and candidate.get("fact_key") and candidate.get("claim_type") != "correction":
            conflicts = [
                str(item.get("item_id")) for item in existing_items
                if item.get("fact_key") == candidate.get("fact_key")
                and item.get("claim_text") != candidate.get("claim_text")
                and item.get("item_id")
            ]
            if conflicts:
                status = "conflict_pending_review"
        if correction_lineage and candidate.get("claim_type") == "correction":
            correction_of = str(candidate.get("correction_of", ""))
            if correction_of and any(str(item.get("item_id")) == correction_of for item in existing_items):
                supersedes_item_id = correction_of
                status = "proposed_correction"
        changes.append({
            "operation": "propose_cited_claim",
            "item": {
                "candidate_id": candidate_id,
                "claim_text": str(candidate.get("claim_text", "")),
                "claim_type": candidate.get("claim_type"),
                "visibility": visibility,
                "owner_id": owner_id if visibility == "private" else None,
                "fact_key": candidate.get("fact_key"),
                "evidence_refs": {
                    "learning_event_ids": event_refs if candidate.get("claim_type") in {"event_summary", "error_hypothesis"} else [],
                    "knowledge_source_ids": source_refs,
                },
                "status": status,
                "conflicts_with_item_ids": conflicts,
                "supersedes_item_id": supersedes_item_id,
            },
        })
    return {
        "status": "ok" if changes or not rejected else "needs_review",
        "changes": changes,
        "rejected": rejected,
        "method_version": (
            METHOD_VERSION
            + ("+citation-validation" if citation_validation else "+citation-validation-off")
            + ("+owner-gate" if owner_gate else "+owner-gate-off")
            + ("+conflict-gate" if conflict_handling else "")
            + ("+correction-lineage" if correction_lineage else "")
        ),
        "write_performed": False,
        "known_gaps": [
            *([] if conflict_handling else ["no conflict detection"]),
            *([] if correction_lineage else ["no correction history"]),
            *([] if citation_validation else ["citation existence is not validated"]),
            *([] if owner_gate else ["private owner/publication authorization is not enforced"]),
            "no full claim-to-existing-fact reconciliation",
        ],
    }
