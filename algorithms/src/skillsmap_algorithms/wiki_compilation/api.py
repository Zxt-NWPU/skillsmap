"""Compile explicit, evidence-checked Wiki candidates into a reviewable proposal.

No persistence occurs here. Learner events and knowledge-source references use separate
fields. An item returned by this module is a proposal, never an automatic confirmed memory.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

from .lifecycle import (
    METHOD_VERSION as LIFECYCLE_METHOD_VERSION,
    filter_events_for_history_cutoff,
    make_wiki_proposal_id,
    validate_wiki_snapshot,
)


METHOD_VERSION = "wiki-deterministic-compiler-0.2.1"
CLAIM_TYPES = {"event_summary", "source_fact", "error_hypothesis", "correction"}
VISIBILITIES = {"private", "domain"}


def _s(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _index_records(records: Any, id_key: str) -> tuple[dict[str, Mapping[str, Any]], set[str], list[str], int]:
    index: dict[str, Mapping[str, Any]] = {}
    conflicted: set[str] = set()
    warnings: list[str] = []
    duplicates = 0
    for record in _list(records):
        if not isinstance(record, Mapping) or not _s(record.get(id_key)):
            warnings.append(f"record_missing_{id_key}")
            continue
        record_id = str(record[id_key])
        if record_id not in index:
            index[record_id] = record
        elif dict(index[record_id]) == dict(record):
            duplicates += 1
            warnings.append(f"duplicate_{id_key}:{record_id}")
        else:
            conflicted.add(record_id)
            warnings.append(f"conflicting_duplicate_{id_key}:{record_id}")
    for record_id in conflicted:
        index.pop(record_id, None)
    return index, conflicted, warnings, duplicates


def _event_observation(event: Mapping[str, Any]) -> str:
    scope = event.get("scope") if isinstance(event.get("scope"), Mapping) else {}
    coverage = ", ".join(str(item) for item in _list(scope.get("coverage"))) or "unspecified coverage"
    depth = _s(scope.get("depth")) or "unspecified"
    if event.get("kind") == "assessment" and isinstance(event.get("assessment"), Mapping):
        assessment = event["assessment"]
        result = _s(assessment.get("result")) or "unknown result"
        independence = _s(assessment.get("independence")) or "unknown independence"
        return f"An assessment event was recorded for {coverage} at {depth} depth: result={result}, independence={independence}."
    return f"A self-report event was recorded for {coverage} at {depth} depth; the original note is not copied into the Wiki."


def _reference_version(record: Mapping[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        value = record.get(key)
        if (isinstance(value, str) and value.strip()) or (type(value) is int and value >= 0):
            return value
    return None


def compile_wiki(context: Mapping[str, Any]) -> dict[str, Any]:
    """Return a deterministic Wiki proposal for explicit candidates in ``context``.

    The business layer must pass authorized events, source metadata and authorization context.
    ``candidates`` are structured proposals; this function does not infer a learner's cause
    from free text and never writes to persistent storage.
    """
    if not isinstance(context, Mapping):
        return {"status": "needs_input", "changes": [], "rejected": [], "warnings": ["context_must_be_object"], "method_version": METHOD_VERSION}

    snapshot = context.get("wiki_snapshot")
    if snapshot is not None:
        validation = validate_wiki_snapshot(snapshot)
        if validation["status"] != "ok":
            return {
                "status": "needs_review" if validation["status"] == "needs_review" else "needs_input",
                "changes": [], "rejected": [], "warnings": ["wiki_snapshot_invalid", *validation["reason_codes"]],
                "method_version": METHOD_VERSION, "lifecycle_method_version": LIFECYCLE_METHOD_VERSION,
                "write_performed": False,
            }
        if "existing_wiki" in context and context["existing_wiki"] != snapshot:
            return {"status": "needs_review", "changes": [], "rejected": [], "warnings": ["conflicting_wiki_snapshots"],
                    "method_version": METHOD_VERSION, "lifecycle_method_version": LIFECYCLE_METHOD_VERSION,
                    "write_performed": False}
        expected_version = context.get("base_wiki_version", snapshot["version"])
        if type(expected_version) is not int or expected_version < 0:
            return {"status": "needs_input", "changes": [], "rejected": [], "warnings": ["base_wiki_version_invalid"],
                    "method_version": METHOD_VERSION, "lifecycle_method_version": LIFECYCLE_METHOD_VERSION,
                    "write_performed": False}
        if expected_version != snapshot["version"]:
            state = "stale" if expected_version < snapshot["version"] else "conflict"
            return {"status": "needs_review", "version_state": state, "changes": [], "rejected": [],
                    "base_wiki_version": expected_version, "current_wiki_version": snapshot["version"],
                    "warnings": ["wiki_version_changed_before_compilation"], "method_version": METHOD_VERSION,
                    "lifecycle_method_version": LIFECYCLE_METHOD_VERSION, "write_performed": False}
        cutoff = context.get("history_cutoff", snapshot["history_cutoff"])
        if cutoff != snapshot["history_cutoff"]:
            return {"status": "needs_review", "version_state": "stale_history_cutoff", "changes": [], "rejected": [],
                    "base_wiki_version": expected_version, "current_wiki_version": snapshot["version"],
                    "warnings": ["history_cutoff_does_not_match_authorized_wiki_snapshot"], "method_version": METHOD_VERSION,
                    "lifecycle_method_version": LIFECYCLE_METHOD_VERSION, "write_performed": False}
        existing = snapshot
    else:
        if "base_wiki_version" in context:
            return {"status": "needs_input", "changes": [], "rejected": [],
                    "warnings": ["base_wiki_version_requires_authorized_wiki_snapshot"],
                    "method_version": METHOD_VERSION, "lifecycle_method_version": LIFECYCLE_METHOD_VERSION,
                    "write_performed": False}
        existing = context.get("existing_wiki") if isinstance(context.get("existing_wiki"), Mapping) else {}
        cutoff = context.get("history_cutoff")

    raw_events = context.get("events")
    event_filter_warnings: list[str] = []
    if cutoff is not None:
        raw_events, event_filter_warnings = filter_events_for_history_cutoff(raw_events, cutoff)
    events, conflicted_events, event_warnings, duplicate_event_count = _index_records(raw_events, "event_id")
    sources, conflicted_sources, source_warnings, duplicate_source_count = _index_records(context.get("knowledge_sources"), "source_id")
    existing_items, conflicted_existing, existing_warnings, _ = _index_records(existing.get("items"), "item_id")
    authorization = context.get("authorization_context") if isinstance(context.get("authorization_context"), Mapping) else {}
    warnings = event_filter_warnings + event_warnings + source_warnings + existing_warnings
    if conflicted_existing:
        return {"status": "needs_review", "changes": [], "rejected": [],
                "warnings": warnings + ["conflicting_existing_wiki_item_identity:" + item_id for item_id in sorted(conflicted_existing)],
                "base_wiki_version": existing.get("version"), "method_version": METHOD_VERSION,
                "lifecycle_method_version": LIFECYCLE_METHOD_VERSION, "write_performed": False}
    rejected: list[dict[str, Any]] = []
    changes: list[dict[str, Any]] = []
    seen_candidates: dict[str, Mapping[str, Any]] = {}
    batch_claims: dict[str, tuple[str, str, int]] = {}
    candidate_duplicates = 0

    for index, candidate in enumerate(_list(context.get("candidates"))):
        if not isinstance(candidate, Mapping) or not _s(candidate.get("candidate_id")):
            rejected.append({"candidate_index": index, "reason_codes": ["candidate_id_required"]})
            continue
        candidate_id = str(candidate["candidate_id"])
        if candidate_id in seen_candidates:
            if dict(seen_candidates[candidate_id]) == dict(candidate):
                candidate_duplicates += 1
                warnings.append(f"duplicate_candidate:{candidate_id}")
            else:
                rejected.append({"candidate_id": candidate_id, "reason_codes": ["conflicting_duplicate_candidate"]})
            continue
        seen_candidates[candidate_id] = candidate

        claim_type = _s(candidate.get("claim_type"))
        visibility = _s(candidate.get("visibility"))
        owner_id = _s(candidate.get("owner_id"))
        event_refs = list(dict.fromkeys(str(item) for item in _list(candidate.get("event_refs")) if _s(item)))
        source_refs = list(dict.fromkeys(str(item) for item in _list(candidate.get("source_refs")) if _s(item)))
        reasons: list[str] = []
        if claim_type not in CLAIM_TYPES:
            reasons.append("unsupported_claim_type")
        if visibility not in VISIBILITIES:
            reasons.append("visibility_must_be_private_or_domain")
        if snapshot is not None and visibility != snapshot.get("visibility"):
            reasons.append("candidate_visibility_does_not_match_current_wiki")
        if any(ref in conflicted_events or ref not in events for ref in event_refs):
            reasons.append("missing_or_conflicted_learning_event_reference")
        if any(ref in conflicted_sources or ref not in sources for ref in source_refs):
            reasons.append("missing_or_conflicted_knowledge_source_reference")

        if visibility == "private":
            if not authorization.get("can_write_private_wiki"):
                reasons.append("private_wiki_write_not_authorized")
            authorized_owner = _s(authorization.get("private_wiki_owner_id"))
            event_owner = _s(authorization.get("authorized_event_owner_id"))
            if not owner_id or owner_id != authorized_owner or event_owner != authorized_owner:
                reasons.append("private_wiki_owner_mismatch")
        elif visibility == "domain":
            if not authorization.get("can_publish_domain_wiki"):
                reasons.append("domain_wiki_publication_not_authorized")
            if event_refs and not (authorization.get("deidentification_reviewed") and authorization.get("consent_allows_publication")):
                reasons.append("private_event_cannot_enter_domain_wiki_without_consent_and_deidentification_review")

        if reasons:
            rejected.append({"candidate_id": candidate_id, "reason_codes": reasons})
            continue

        evidence_event_refs: list[str] = []
        evidence_source_refs: list[str] = []
        evidence_status: str
        status: str = "proposed"
        statement = _s(candidate.get("claim_text"))
        claim_key = _s(candidate.get("fact_key"))
        if claim_type == "event_summary":
            if not event_refs or (visibility == "domain" and not (
                authorization.get("can_publish_domain_wiki")
                and authorization.get("consent_allows_publication")
                and authorization.get("deidentification_reviewed")
            )):
                rejected.append({"candidate_id": candidate_id, "reason_codes": ["event_summary_requires_authorized_private_or_deidentified_public_event"]})
                continue
            # Event summaries are compiled from structured fields; raw private notes are omitted.
            statement = " ".join(_event_observation(events[ref]) for ref in event_refs)
            evidence_event_refs = event_refs
            evidence_status = "directly_supported_event_metadata"
        elif claim_type == "source_fact":
            if not statement or not source_refs:
                rejected.append({"candidate_id": candidate_id, "reason_codes": ["source_fact_requires_text_and_knowledge_source"]})
                continue
            unsupported = [
                ref for ref in source_refs
                if sources[ref].get("review_status") != "human_reviewed"
                or candidate_id not in _list(sources[ref].get("reviewed_claim_ids"))
                or sources[ref].get("is_current") is not True
                or sources[ref].get("verification_status") == "unreachable"
            ]
            working_source = (visibility == 'private'
                and authorization.get('allow_private_working_sources') is True
                and isinstance(candidate.get('source_quotes'), Mapping)
                and all(sources[ref].get('is_current') is True
                    and sources[ref].get('content_basis') == 'page_excerpt'
                    and sources[ref].get('verification_status') != 'unreachable'
                    and isinstance(sources[ref].get('text'), str)
                    and _s(sources[ref].get('content_version'))
                    and _s(candidate.get('source_quotes', {}).get(ref))
                    and candidate['source_quotes'][ref] in sources[ref].get('text', '') for ref in source_refs))
            if unsupported and not working_source:
                rejected.append({"candidate_id": candidate_id, "reason_codes": ["knowledge_source_not_reviewed_for_claim_or_not_current"], "source_ids": unsupported})
                continue
            evidence_source_refs = source_refs
            evidence_status = "source_excerpt_unverified" if unsupported else "reviewed_source_support_recorded"
            if unsupported:
                status = 'working_draft'
        elif claim_type == "error_hypothesis":
            if not statement or not event_refs:
                rejected.append({"candidate_id": candidate_id, "reason_codes": ["error_hypothesis_requires_event_and_explicit_text"]})
                continue
            evidence_event_refs = event_refs
            evidence_status = "hypothesis_not_causal_evidence"
            status = "pending_human_review"
            if _s(candidate.get("origin")) == "model_generated":
                warnings.append(f"model_error_explanation_remains_hypothesis:{candidate_id}")
        else:  # versioned correction proposal
            correction_of = _s(candidate.get("correction_of"))
            if not correction_of or correction_of not in existing_items or not statement or not (event_refs or source_refs):
                rejected.append({"candidate_id": candidate_id, "reason_codes": ["correction_requires_existing_item_new_text_and_evidence"]})
                continue
            evidence_event_refs = event_refs
            evidence_source_refs = source_refs
            evidence_status = "correction_evidence_references_resolved"
            status = "proposed_correction"

        if visibility == "domain" and event_refs:
            # Keep audit IDs in a restricted proposal field; never place them in public evidence refs.
            evidence_event_refs = []
        elif claim_type not in {"event_summary", "error_hypothesis"}:
            evidence_event_refs = event_refs
        if visibility == "domain" and not evidence_source_refs and claim_type != "source_fact":
            evidence_status = "requires_public_source_before_publication"
            status = "pending_human_review"

        duplicate_item = None
        batch_conflict_ids: list[str] = []
        if claim_key:
            for item_id, item in existing_items.items():
                if _s(item.get("fact_key")) == claim_key and _s(item.get("claim_text")) == statement:
                    duplicate_item = item_id
                    break
            previous_batch = batch_claims.get(claim_key)
            if previous_batch and previous_batch[0] == statement:
                warnings.append(f"duplicate_candidate_fact:{candidate_id}:{previous_batch[1]}")
                continue
            if previous_batch and previous_batch[0] != statement:
                batch_conflict_ids.append(previous_batch[1])
                previous_item = changes[previous_batch[2]]["item"]
                previous_item["status"] = "conflict_pending_review"
                previous_conflicts = previous_item.setdefault("conflicts_with_item_ids", [])
                if candidate_id not in previous_conflicts:
                    previous_conflicts.append(candidate_id)
        if duplicate_item:
            warnings.append(f"existing_wiki_item_already_matches:{candidate_id}:{duplicate_item}")
            continue

        base_wiki_version = existing.get("version")
        correction_target = existing_items.get(_s(candidate.get("correction_of"))) if _s(candidate.get("correction_of")) else None
        proposal_id = make_wiki_proposal_id(
            wiki_id=existing.get("wiki_id"), owner_id=existing.get("owner_id") or owner_id,
            visibility=visibility, base_wiki_version=base_wiki_version,
            candidate_id=candidate_id, claim_type=claim_type, claim_text=statement,
            fact_key=claim_key or None, event_refs=event_refs, source_refs=source_refs,
            correction_of=_s(candidate.get("correction_of")) or None,
        )
        applied_ids = existing.get("applied_proposal_ids", [])
        if isinstance(applied_ids, list) and proposal_id in applied_ids:
            warnings.append(f"proposal_already_applied:{candidate_id}")
            continue
        if any(item.get("proposal_id") == proposal_id for item in existing_items.values()):
            warnings.append(f"proposal_identity_already_present:{candidate_id}")
            continue

        conflicts = []
        if claim_key:
            for item_id, item in existing_items.items():
                if _s(item.get("fact_key")) == claim_key and _s(item.get("claim_text")) != statement:
                    conflicts.append(item_id)
        conflicts.extend(item_id for item_id in batch_conflict_ids if item_id not in conflicts)
        if conflicts and claim_type != "correction":
            status = "conflict_pending_review"

        item: dict[str, Any] = {
            "proposal_id": proposal_id,
            "candidate_id": candidate_id,
            "wiki_id": existing.get("wiki_id"),
            "wiki_owner_id": existing.get("owner_id"),
            "claim_type": claim_type,
            "visibility": visibility,
            "owner_id": owner_id if visibility == "private" else None,
            "claim_text": statement,
            "fact_key": claim_key or None,
            "evidence_refs": {
                "learning_event_ids": evidence_event_refs,
                "knowledge_source_ids": evidence_source_refs,
            },
            "evidence_status": evidence_status,
            "status": status,
            "conflicts_with_item_ids": conflicts,
            "supersedes_item_id": _s(candidate.get("correction_of")) or None,
            "supersedes_item_version": correction_target.get("version") if correction_target else None,
            "base_wiki_version": base_wiki_version,
            "history_cutoff": cutoff,
            "evidence_bindings": {
                "learning_events": [
                    {"event_id": ref, "version": _reference_version(events[ref], ("event_version", "version"))}
                    for ref in event_refs if ref in events
                ],
                "knowledge_sources": [
                    {"source_id": ref, "version": _reference_version(sources[ref], ("content_version", "source_version", "version"))}
                    for ref in source_refs if ref in sources
                ],
            },
            "restricted_audit_event_refs": event_refs if visibility == "domain" and event_refs else [],
        }
        if evidence_status == 'source_excerpt_unverified':
            item['source_quotes'] = {ref:candidate['source_quotes'][ref] for ref in source_refs}
        changes.append({"operation": "append_version", "item": item})
        if claim_key:
            batch_claims[claim_key] = (statement, candidate_id, len(changes) - 1)

    return {
        "status": "ok" if changes or not rejected else "needs_review",
        "wiki_id": existing.get("wiki_id"),
        "owner_id": existing.get("owner_id"),
        "visibility": existing.get("visibility"),
        "history_cutoff": cutoff,
        "base_wiki_version": existing.get("version"),
        "changes": changes,
        "rejected": rejected,
        "warnings": warnings,
        "deduplication": {
            "duplicate_event_count": duplicate_event_count,
            "conflicted_event_ids": sorted(conflicted_events),
            "duplicate_source_count": duplicate_source_count,
            "conflicted_source_ids": sorted(conflicted_sources),
            "duplicate_candidate_count": candidate_duplicates,
        },
        "method_version": METHOD_VERSION,
        "lifecycle_method_version": LIFECYCLE_METHOD_VERSION,
        "write_performed": False,
        "confirmation_policy": "all changes are proposals; business storage and human/domain review are separate",
    }
