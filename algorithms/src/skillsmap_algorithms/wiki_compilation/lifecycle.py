"""Pure version, invalidation, withdrawal and restoration proposals for Wiki.

This module never writes a Wiki. Every returned operation is a version-bound
proposal for the owning service to recheck under its transaction and review
rules. Missing snapshot data is reported as unknown; it is not treated as
proof that an event or source was revoked.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Mapping


METHOD_VERSION = "wiki-lifecycle-proposals-v1.0.0"
SNAPSHOT_KEYS = {"wiki_id", "owner_id", "visibility", "version", "history_cutoff", "items"}
_OPTIONAL_SNAPSHOT_KEYS = {"applied_proposal_ids"}
_PRIVATE = "private"
_DOMAIN = "domain"
_ACTIVE_STATUSES = {"proposed", "pending_human_review", "conflict_pending_review", "published", "active", "working_draft"}
_RESTORABLE_STATUSES = {"paused", "suspended", "withdrawn", "retired", "invalidated"}
_CLAIM_TYPES = {"event_summary", "source_fact", "error_hypothesis", "correction"}
_EXPLICIT_INVALID_SOURCE_STATUSES = {"revoked", "invalid", "withdrawn", "expired"}
_UNAVAILABLE_SOURCE_STATUSES = {"unreachable", "unavailable", "timeout"}
_EXPLICIT_INVALID_EVENT_STATUSES = {"revoked", "invalid", "withdrawn", "deleted"}


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _version(value: Any, *, minimum: int = 0) -> bool:
    return type(value) is int and value >= minimum


def _time(value: Any) -> datetime | None:
    if not _nonempty(value):
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _source_version(record: Mapping[str, Any]) -> Any:
    for key in ("content_version", "source_version", "version"):
        value = record.get(key)
        if _nonempty(value) or _version(value):
            return value
    return None


def _stable_id(prefix: str, value: Mapping[str, Any]) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return prefix + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def make_wiki_proposal_id(
    *, wiki_id: Any, owner_id: Any, visibility: Any, base_wiki_version: Any,
    candidate_id: str, claim_type: str, claim_text: str, fact_key: str | None,
    event_refs: list[str], source_refs: list[str], correction_of: str | None,
) -> str:
    """Return a stable idempotency identity for one proposal basis."""
    return _stable_id("wiki-proposal-", {
        "wiki_id": wiki_id, "owner_id": owner_id, "visibility": visibility,
        "base_wiki_version": base_wiki_version, "candidate_id": candidate_id,
        "claim_type": claim_type, "claim_text": claim_text, "fact_key": fact_key,
        "event_refs": sorted(set(event_refs)), "source_refs": sorted(set(source_refs)),
        "correction_of": correction_of, "method_version": METHOD_VERSION,
    })


def filter_events_for_history_cutoff(events: Any, history_cutoff: Any) -> tuple[list[Mapping[str, Any]], list[str]]:
    """Keep only fully timestamped events whose occurrence and recording fit the cutoff."""
    cutoff = _time(history_cutoff)
    if cutoff is None:
        return [], ["history_cutoff_invalid"]
    if not isinstance(events, list):
        return [], ["learning_events_must_be_list"]
    included: list[Mapping[str, Any]] = []
    warnings: list[str] = []
    for index, event in enumerate(events):
        if not isinstance(event, Mapping) or not _nonempty(event.get("event_id")):
            warnings.append(f"event_without_identity_excluded:{index}")
            continue
        recorded = _time(event.get("recorded_at"))
        occurred = _time(event.get("occurred_at"))
        if recorded is None or occurred is None:
            warnings.append(f"event_timestamp_missing_or_invalid_excluded:{event['event_id']}")
            continue
        if recorded > cutoff or occurred > cutoff:
            warnings.append(f"event_after_history_cutoff_excluded:{event['event_id']}")
            continue
        included.append(event)
    return included, warnings


def validate_wiki_snapshot(snapshot: Any) -> dict[str, Any]:
    """Validate the current authorized Wiki snapshot's identity and versions.

    Required internal shape::

        {wiki_id, owner_id, visibility, version, history_cutoff, items,
         applied_proposal_ids?}

    This is structural validation only. The caller must have authenticated
    ownership and assembled the snapshot from current server records.
    """
    if not isinstance(snapshot, Mapping):
        return {"status": "needs_input", "reason_codes": ["wiki_snapshot_required"]}
    keys = set(snapshot)
    missing = SNAPSHOT_KEYS - keys
    extra = keys - SNAPSHOT_KEYS - _OPTIONAL_SNAPSHOT_KEYS
    if missing:
        return {"status": "needs_input", "reason_codes": ["wiki_snapshot_missing_fields:" + ",".join(sorted(missing))]}
    if extra:
        return {"status": "needs_input", "reason_codes": ["wiki_snapshot_unknown_fields:" + ",".join(sorted(extra))]}
    issues: list[str] = []
    if not _nonempty(snapshot.get("wiki_id")):
        issues.append("wiki_identity_invalid")
    if not _nonempty(snapshot.get("owner_id")):
        issues.append("wiki_owner_invalid")
    if snapshot.get("visibility") not in {_PRIVATE, _DOMAIN}:
        issues.append("wiki_visibility_invalid")
    if not _version(snapshot.get("version")):
        issues.append("wiki_version_invalid")
    if _time(snapshot.get("history_cutoff")) is None:
        issues.append("wiki_history_cutoff_invalid")
    items = snapshot.get("items")
    if not isinstance(items, list):
        issues.append("wiki_items_must_be_list")
        items = []
    seen: dict[str, Mapping[str, Any]] = {}
    duplicates: list[str] = []
    conflicts: list[str] = []
    for item in items:
        if not isinstance(item, Mapping) or not _nonempty(item.get("item_id")):
            issues.append("wiki_item_identity_missing")
            continue
        item_id = item["item_id"]
        if not _version(item.get("version"), minimum=1) or not _nonempty(item.get("status")):
            issues.append("wiki_item_version_or_status_invalid:" + item_id)
        if item.get("claim_type") not in _CLAIM_TYPES:
            issues.append("wiki_item_claim_type_invalid:" + item_id)
        if item.get("visibility") != snapshot.get("visibility"):
            issues.append("wiki_item_visibility_mismatch:" + item_id)
        if snapshot.get("visibility") == _PRIVATE and item.get("owner_id") != snapshot.get("owner_id"):
            issues.append("wiki_item_private_owner_mismatch:" + item_id)
        if snapshot.get("visibility") == _DOMAIN and item.get("owner_id") is not None:
            issues.append("wiki_domain_item_contains_private_owner:" + item_id)
        evidence_refs = item.get("evidence_refs")
        if not isinstance(evidence_refs, Mapping) or set(evidence_refs) != {"learning_event_ids", "knowledge_source_ids"}:
            issues.append("wiki_item_evidence_refs_invalid:" + item_id)
        elif any(not isinstance(evidence_refs.get(key), list)
                 or any(not _nonempty(ref) for ref in evidence_refs.get(key, []))
                 for key in ("learning_event_ids", "knowledge_source_ids")):
            issues.append("wiki_item_evidence_refs_invalid:" + item_id)
        elif snapshot.get("visibility") == _DOMAIN and evidence_refs["learning_event_ids"]:
            issues.append("domain_item_contains_public_learning_event_refs:" + item_id)
        restricted_refs = item.get("restricted_audit_event_refs", [])
        if not isinstance(restricted_refs, list) or any(not _nonempty(ref) for ref in restricted_refs):
            issues.append("wiki_item_restricted_event_refs_invalid:" + item_id)
        if item_id in seen:
            if dict(seen[item_id]) == dict(item):
                duplicates.append(item_id)
            else:
                conflicts.append(item_id)
        else:
            seen[item_id] = item
    if duplicates:
        issues.extend("duplicate_wiki_item_identity:" + item_id for item_id in sorted(set(duplicates)))
    if conflicts:
        issues.extend("conflicting_wiki_item_identity:" + item_id for item_id in sorted(set(conflicts)))
    proposals = snapshot.get("applied_proposal_ids", [])
    if not isinstance(proposals, list) or any(not _nonempty(item) for item in proposals):
        issues.append("applied_proposal_ids_invalid")
    elif len(proposals) != len(set(proposals)):
        issues.append("duplicate_applied_proposal_identity")
    return {"status": "ok" if not issues else "needs_review", "reason_codes": issues}


def _index(records: Any, id_key: str) -> tuple[dict[str, Mapping[str, Any]], set[str]]:
    values: dict[str, Mapping[str, Any]] = {}
    conflicted: set[str] = set()
    if not isinstance(records, list):
        return values, conflicted
    for record in records:
        if not isinstance(record, Mapping) or not _nonempty(record.get(id_key)):
            continue
        record_id = record[id_key]
        if record_id not in values:
            values[record_id] = record
        elif dict(values[record_id]) != dict(record):
            conflicted.add(record_id)
    for record_id in conflicted:
        values.pop(record_id, None)
    return values, conflicted


def _active_item(item: Mapping[str, Any]) -> bool:
    return item.get("status") in _ACTIVE_STATUSES


def _item_refs(item: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    refs = item.get("evidence_refs")
    if not isinstance(refs, Mapping):
        return [], []
    events = refs.get("learning_event_ids")
    sources = refs.get("knowledge_source_ids")
    return (
        [value for value in events if _nonempty(value)] if isinstance(events, list) else [],
        [value for value in sources if _nonempty(value)] if isinstance(sources, list) else [],
    )


def _bound_ref_version(item: Mapping[str, Any], group: str, identity_key: str, identity: str) -> Any:
    bindings = item.get("evidence_bindings")
    records = bindings.get(group) if isinstance(bindings, Mapping) else None
    if not isinstance(records, list):
        return None
    matches = [row for row in records if isinstance(row, Mapping) and row.get(identity_key) == identity]
    return matches[0].get("version") if len(matches) == 1 else None


def _evidence_versions_match(
    item: Mapping[str, Any], events: Mapping[str, Mapping[str, Any]], sources: Mapping[str, Mapping[str, Any]],
    event_refs: list[str], source_refs: list[str],
) -> tuple[list[str], list[str], list[str]]:
    changed: list[str] = []
    unknown: list[str] = []
    invalid: list[str] = []
    for event_id in event_refs:
        event = events.get(event_id)
        if event is None:
            continue
        current_version = event.get("event_version", event.get("version"))
        bound_version = _bound_ref_version(item, "learning_events", "event_id", event_id)
        if current_version is None or bound_version is None:
            unknown.append("event_version:" + event_id)
        elif current_version != bound_version:
            changed.append("event_version:" + event_id)
    for source_id in source_refs:
        source = sources.get(source_id)
        if source is None:
            continue
        current_version = _source_version(source)
        bound_version = _bound_ref_version(item, "knowledge_sources", "source_id", source_id)
        if current_version is None or bound_version is None:
            unknown.append("source_version:" + source_id)
        elif current_version != bound_version:
            changed.append("source_version:" + source_id)
    return changed, unknown, invalid


def _make_result(status: str, reasons: list[str], **fields: Any) -> dict[str, Any]:
    return {
        "status": status,
        **fields,
        "reason_codes": reasons,
        "method_version": METHOD_VERSION,
        "write_performed": False,
    }


def validate_wiki_proposal_binding(proposal: Any, current_wiki: Any) -> dict[str, Any]:
    """Compare a compiled proposal's basis against the current Wiki snapshot.

    ``accepted`` means only that the proposal is current and may proceed to A's
    review/transaction checks. It never saves or publishes the proposed item.
    """
    snapshot_status = validate_wiki_snapshot(current_wiki)
    if snapshot_status["status"] != "ok":
        status = "conflict" if snapshot_status["status"] == "needs_review" else "needs_input"
        return _make_result(status, ["current_wiki_snapshot_not_valid", *snapshot_status["reason_codes"]])
    if isinstance(proposal, Mapping) and isinstance(proposal.get("item"), Mapping):
        candidate = proposal["item"]
    else:
        candidate = proposal
    if not isinstance(candidate, Mapping):
        return _make_result("needs_input", ["wiki_proposal_required"])
    required = {"proposal_id", "candidate_id", "wiki_id", "wiki_owner_id", "visibility", "base_wiki_version", "history_cutoff", "claim_text", "fact_key", "supersedes_item_id", "supersedes_item_version"}
    missing = sorted(required - set(candidate))
    if missing:
        return _make_result("needs_input", ["wiki_proposal_binding_missing:" + ",".join(missing)])
    if not _nonempty(candidate.get("proposal_id")) or not _nonempty(candidate.get("candidate_id")):
        return _make_result("needs_input", ["wiki_proposal_identity_invalid"])
    if not _version(candidate.get("base_wiki_version")):
        return _make_result("needs_input", ["wiki_proposal_base_version_invalid"])
    if (
        candidate.get("wiki_id") != current_wiki["wiki_id"]
        or candidate.get("wiki_owner_id") != current_wiki["owner_id"]
        or candidate.get("visibility") != current_wiki["visibility"]
    ):
        return _make_result("conflict", ["wiki_proposal_identity_or_owner_mismatch"])
    base = candidate["base_wiki_version"]
    current = current_wiki["version"]
    if base < current:
        return _make_result("expired", ["wiki_proposal_base_version_is_stale"], base_wiki_version=base, current_wiki_version=current)
    if base > current:
        return _make_result("conflict", ["wiki_current_version_precedes_proposal_base"], base_wiki_version=base, current_wiki_version=current)
    proposal_cutoff = _time(candidate.get("history_cutoff"))
    current_cutoff = _time(current_wiki.get("history_cutoff"))
    if proposal_cutoff is None:
        return _make_result("needs_input", ["wiki_proposal_history_cutoff_invalid"])
    if proposal_cutoff < current_cutoff:
        return _make_result("expired", ["wiki_proposal_history_cutoff_is_stale"], base_wiki_version=base, current_wiki_version=current)
    if proposal_cutoff > current_cutoff:
        return _make_result("conflict", ["proposal_history_cutoff_is_ahead_of_authorized_snapshot"], base_wiki_version=base, current_wiki_version=current)
    applied_ids = current_wiki.get("applied_proposal_ids", [])
    if candidate["proposal_id"] in applied_ids:
        return _make_result("duplicate", ["proposal_already_applied"], base_wiki_version=base, current_wiki_version=current)
    items = current_wiki["items"]
    if any(item.get("proposal_id") == candidate["proposal_id"] for item in items if isinstance(item, Mapping)):
        return _make_result("duplicate", ["proposal_identity_already_present"], base_wiki_version=base, current_wiki_version=current)
    candidate_id_matches = [item for item in items if isinstance(item, Mapping) and item.get("candidate_id") == candidate["candidate_id"]]
    if candidate_id_matches:
        same = any(item.get("claim_text") == candidate.get("claim_text") and item.get("fact_key") == candidate.get("fact_key") for item in candidate_id_matches)
        return _make_result("duplicate" if same else "conflict", ["candidate_identity_already_present"], base_wiki_version=base, current_wiki_version=current)
    supersedes = candidate.get("supersedes_item_id")
    if supersedes:
        correction_targets = [item for item in items if isinstance(item, Mapping) and item.get("item_id") == supersedes]
        if len(correction_targets) != 1:
            return _make_result("conflict", ["correction_target_missing_or_ambiguous"], base_wiki_version=base, current_wiki_version=current)
        if candidate.get("supersedes_item_version") != correction_targets[0].get("version"):
            return _make_result("expired", ["correction_target_item_version_changed"], base_wiki_version=base, current_wiki_version=current)
    elif candidate.get("supersedes_item_version") is not None:
        return _make_result("conflict", ["supersedes_version_without_item_identity"])
    fact_key = candidate.get("fact_key")
    conflicting = [item for item in items if isinstance(item, Mapping) and _active_item(item)
                   and fact_key and item.get("fact_key") == fact_key
                   and item.get("claim_text") != candidate.get("claim_text")]
    unexpected_conflicts = [item for item in conflicting if item.get("item_id") != supersedes]
    if unexpected_conflicts:
        return _make_result("conflict", ["current_item_conflicts_with_proposal"], conflicting_item_ids=[item["item_id"] for item in unexpected_conflicts], base_wiki_version=base, current_wiki_version=current)
    return _make_result("accepted", [], proposal_id=candidate["proposal_id"], base_wiki_version=base, current_wiki_version=current,
                        requires_review=True, confirmation_policy="A must recheck authorization and version under its write transaction")


def propose_wiki_invalidation_updates(
    current_wiki: Any,
    *,
    events: Any,
    knowledge_sources: Any,
    authorization_context: Any = None,
) -> dict[str, Any]:
    """Propose pause, withdrawal or recompilation for invalidated evidence.

    A reference absent from this call's snapshot is classified as unknown, not
    revoked. Explicit revocation/correction and content-version drift are
    treated separately and always leave the historical item untouched.
    """
    checked = validate_wiki_snapshot(current_wiki)
    if checked["status"] != "ok":
        status = "needs_review" if checked["status"] == "needs_review" else "needs_input"
        return _make_result(status, ["current_wiki_snapshot_not_valid", *checked["reason_codes"]], actions=[])
    event_index, event_conflicts = _index(events, "event_id")
    source_index, source_conflicts = _index(knowledge_sources, "source_id")
    cutoff = _time(current_wiki["history_cutoff"])
    if not isinstance(events, list) or not isinstance(knowledge_sources, list):
        return _make_result("needs_input", ["current_event_and_source_snapshots_required"], actions=[])
    visible_events: dict[str, Mapping[str, Any]] = {}
    for event_id, event in event_index.items():
        recorded = _time(event.get("recorded_at"))
        occurred = _time(event.get("occurred_at"))
        if recorded is not None and occurred is not None and cutoff is not None and recorded <= cutoff and occurred <= cutoff:
            visible_events[event_id] = event
    superseded: dict[str, list[str]] = {}
    for event_id, event in visible_events.items():
        old_id = event.get("supersedes_event_id")
        if _nonempty(old_id):
            superseded.setdefault(old_id, []).append(event_id)

    auth = authorization_context if isinstance(authorization_context, Mapping) else {}
    actions: list[dict[str, Any]] = []
    for item in current_wiki["items"]:
        if not isinstance(item, Mapping):
            continue
        event_refs, source_refs = _item_refs(item)
        if item.get("visibility") == _DOMAIN:
            restricted = item.get("restricted_audit_event_refs")
            if isinstance(restricted, list):
                event_refs += [ref for ref in restricted if _nonempty(ref)]
        refs = event_refs + source_refs
        if not refs:
            continue
        missing: list[str] = []
        conflicted: list[str] = []
        invalid: list[str] = []
        unavailable: list[str] = []
        unknown_state: list[str] = []
        review_changed: list[str] = []
        corrected: list[dict[str, str]] = []
        changed, unknown_versions, _ = _evidence_versions_match(item, visible_events, source_index, event_refs, source_refs)
        for ref in event_refs:
            if ref in event_conflicts:
                conflicted.append("event:" + ref)
            elif ref not in visible_events:
                missing.append("event:" + ref)
            else:
                event = visible_events[ref]
                if event.get("status") in _EXPLICIT_INVALID_EVENT_STATUSES or event.get("is_current") is False:
                    invalid.append("event:" + ref)
                elif event.get("is_current") is not True and event.get("status") not in {"active", "current"}:
                    unknown_state.append("event_current_state:" + ref)
                if ref in superseded:
                    corrected.extend({"old_event_id": ref, "replacement_event_id": replacement} for replacement in superseded[ref])
        for ref in source_refs:
            if ref in source_conflicts:
                conflicted.append("source:" + ref)
            elif ref not in source_index:
                missing.append("source:" + ref)
            else:
                source = source_index[ref]
                status = source.get("status")
                if status in _EXPLICIT_INVALID_SOURCE_STATUSES or source.get("is_current") is False:
                    invalid.append("source:" + ref)
                elif status in _UNAVAILABLE_SOURCE_STATUSES or source.get("verification_status") in _UNAVAILABLE_SOURCE_STATUSES:
                    unavailable.append("source:" + ref)
                elif source.get("is_current") is not True and status not in {"active", "current"}:
                    unknown_state.append("source_current_state:" + ref)
                if (item.get("claim_type") == "source_fact"
                    and not (item.get('visibility') == 'private' and item.get('evidence_status') == 'source_excerpt_unverified')
                    and (source.get("review_status") != "human_reviewed"
                         or not isinstance(source.get("reviewed_claim_ids"), list)
                         or item.get("candidate_id") not in source["reviewed_claim_ids"])):
                    review_changed.append("source_claim_review:" + ref)
        requires_consent = item.get("visibility") == _DOMAIN and bool(event_refs)
        consent_not_authorized = requires_consent and (
            auth.get("consent_revoked") is True or auth.get("consent_status") == "revoked"
            or "consent_allows_publication" in auth and auth.get("consent_allows_publication") is False
        )
        if requires_consent and not consent_not_authorized and (
            auth.get("consent_allows_publication") is not True
            or auth.get("deidentification_reviewed") is not True
        ):
            unknown_state.append("domain_event_consent_or_deidentification_unknown")
        if not (missing or conflicted or invalid or unavailable or unknown_state or review_changed or corrected or changed or consent_not_authorized or unknown_versions):
            continue
        reasons: list[str] = []
        operation: str
        if consent_not_authorized:
            operation = "propose_withdrawal"
            reasons.append("domain_publication_consent_not_currently_authorized")
        elif invalid and len(invalid) == len(refs):
            operation = "propose_withdrawal"
            reasons.append("all_recorded_evidence_explicitly_invalid")
        else:
            operation = "pause_and_recompile" if invalid or unavailable or corrected or changed else "pause_for_review"
            if invalid:
                reasons.append("evidence_explicitly_invalid")
            if unavailable:
                reasons.append("source_access_unavailable_content_not_determined")
            if unknown_state:
                if any(ref.startswith("source_current_state:") for ref in unknown_state):
                    reasons.append("source_current_state_unknown")
                if any(ref.startswith("event_current_state:") for ref in unknown_state):
                    reasons.append("event_current_state_unknown")
                if "domain_event_consent_or_deidentification_unknown" in unknown_state:
                    reasons.append("current_event_consent_and_deidentification_required")
            if review_changed:
                reasons.append("claim_specific_source_review_missing_or_changed")
            if corrected:
                reasons.append("learning_event_corrected")
            if changed:
                reasons.append("evidence_content_version_changed")
            if conflicted:
                reasons.append("evidence_identity_conflict")
            if missing:
                reasons.append("reference_absent_from_current_snapshot_unknown")
            if unknown_versions:
                reasons.append("reference_version_not_recorded_or_not_supplied")
        actions.append({
            "proposal_id": _stable_id("wiki-lifecycle-", {
                "wiki_id": current_wiki["wiki_id"], "owner_id": current_wiki["owner_id"],
                "base_wiki_version": current_wiki["version"], "item_id": item.get("item_id"),
                "item_version": item.get("version"), "operation": operation,
                "reason_codes": reasons, "affected_refs": sorted(invalid + missing + conflicted + unknown_versions),
            }),
            "operation": operation,
            "item_id": item.get("item_id"),
            "item_version": item.get("version"),
            "status_after_proposal": "withdrawn" if operation == "propose_withdrawal" else "paused",
            "base_wiki_version": current_wiki["version"],
            "reason_codes": reasons,
            "invalid_refs": sorted(invalid),
            "unavailable_refs": sorted(unavailable),
            "corrected_event_links": corrected,
            "changed_version_refs": sorted(changed),
            "unknown_refs": sorted(missing + conflicted + unknown_versions + unknown_state + review_changed),
            "history_preserved": True,
        })
    overall = "needs_review" if actions else "ok"
    all_reasons = ["one_or_more_items_need_lifecycle_review"] if actions else []
    return _make_result(overall, all_reasons, wiki_id=current_wiki["wiki_id"], owner_id=current_wiki["owner_id"],
                        base_wiki_version=current_wiki["version"], history_cutoff=current_wiki["history_cutoff"], actions=actions,
                        unknown_reference_policy="missing from snapshot is unknown, never evidence of revocation")


def propose_wiki_restore(
    current_wiki: Any,
    *,
    item_id: str,
    base_wiki_version: Any,
    events: Any,
    knowledge_sources: Any,
    authorization_context: Any,
) -> dict[str, Any]:
    """Propose restoring a historical item only when current premises hold."""
    checked = validate_wiki_snapshot(current_wiki)
    if checked["status"] != "ok":
        status = "conflict" if checked["status"] == "needs_review" else "needs_input"
        return _make_result(status, ["current_wiki_snapshot_not_valid", *checked["reason_codes"]])
    if not _version(base_wiki_version):
        return _make_result("needs_input", ["restore_base_wiki_version_required"])
    if base_wiki_version < current_wiki["version"]:
        return _make_result("expired", ["restore_base_version_is_stale"], current_wiki_version=current_wiki["version"])
    if base_wiki_version > current_wiki["version"]:
        return _make_result("conflict", ["restore_base_version_is_ahead_of_current"], current_wiki_version=current_wiki["version"])
    matches = [item for item in current_wiki["items"] if item.get("item_id") == item_id]
    if len(matches) != 1:
        return _make_result("conflict", ["restore_item_missing_or_ambiguous"])
    item = matches[0]
    if item.get("status") not in _RESTORABLE_STATUSES:
        return _make_result("conflict", ["item_is_not_in_a_restorable_lifecycle_state"], item_status=item.get("status"))
    auth = authorization_context if isinstance(authorization_context, Mapping) else {}
    if current_wiki["visibility"] == _PRIVATE:
        if auth.get("can_write_private_wiki") is not True or auth.get("private_wiki_owner_id") != current_wiki["owner_id"] or auth.get("authorized_event_owner_id") != current_wiki["owner_id"]:
            return _make_result("blocked", ["current_private_wiki_owner_authorization_required"])
    else:
        if auth.get("can_publish_domain_wiki") is not True:
            return _make_result("blocked", ["current_domain_wiki_publication_permission_required"])
    event_refs, source_refs = _item_refs(item)
    restricted = item.get("restricted_audit_event_refs", []) if isinstance(item.get("restricted_audit_event_refs"), list) else []
    if current_wiki["visibility"] == _DOMAIN and restricted:
        # These IDs are private audit references rather than public citations,
        # but restore still has to verify that the underlying events remain
        # current before proposing another version.
        event_refs = list(dict.fromkeys([*event_refs, *restricted]))
    claim_type = item.get("claim_type")
    if claim_type == "source_fact" and not source_refs:
        return _make_result("needs_review", ["source_fact_restore_has_no_knowledge_source"])
    if claim_type in {"event_summary", "error_hypothesis"} and not event_refs:
        return _make_result("needs_review", ["event_based_restore_has_no_learning_event"])
    if claim_type == "correction" and not (event_refs or source_refs):
        return _make_result("needs_review", ["correction_restore_has_no_current_evidence"])
    if current_wiki["visibility"] == _DOMAIN and event_refs:
        if auth.get("consent_revoked") is True or auth.get("consent_status") == "revoked":
            return _make_result("blocked", ["revoked_private_data_consent_cannot_be_restored"])
        if "consent_allows_publication" in auth and auth.get("consent_allows_publication") is False:
            return _make_result("blocked", ["current_private_data_consent_not_authorized"])
        if auth.get("consent_allows_publication") is not True or auth.get("deidentification_reviewed") is not True:
            return _make_result("needs_input", ["current_consent_and_deidentification_review_required"])
    if not isinstance(events, list) or not isinstance(knowledge_sources, list):
        return _make_result("needs_input", ["current_event_and_source_snapshots_required"])
    visible_events, _ = filter_events_for_history_cutoff(events, current_wiki["history_cutoff"])
    event_index, event_conflicts = _index(visible_events, "event_id")
    source_index, source_conflicts = _index(knowledge_sources, "source_id")
    for ref in event_refs:
        if ref in event_conflicts:
            return _make_result("conflict", ["restore_event_reference_conflicted"], reference_id=ref)
        event = event_index.get(ref)
        if event is None:
            return _make_result("needs_input", ["restore_event_reference_missing_from_snapshot"], reference_id=ref)
        if event.get("status") in _EXPLICIT_INVALID_EVENT_STATUSES or event.get("is_current") is False:
            return _make_result("blocked", ["restore_event_reference_revoked_or_invalid"], reference_id=ref)
        if event.get("is_current") is not True and event.get("status") not in {"active", "current"}:
            return _make_result("needs_input", ["restore_event_current_state_unknown"], reference_id=ref)
        if any(row.get("supersedes_event_id") == ref for row in visible_events if isinstance(row, Mapping)):
            return _make_result("blocked", ["restore_event_reference_has_been_corrected"], reference_id=ref)
    for ref in source_refs:
        if ref in source_conflicts:
            return _make_result("conflict", ["restore_source_reference_conflicted"], reference_id=ref)
        source = source_index.get(ref)
        if source is None:
            return _make_result("needs_input", ["restore_source_reference_missing_from_snapshot"], reference_id=ref)
        if source.get("status") in _EXPLICIT_INVALID_SOURCE_STATUSES or source.get("is_current") is False:
            return _make_result("blocked", ["restore_source_reference_revoked_or_invalid"], reference_id=ref)
        if source.get("status") in _UNAVAILABLE_SOURCE_STATUSES or source.get("verification_status") in _UNAVAILABLE_SOURCE_STATUSES:
            return _make_result("needs_review", ["restore_source_access_unavailable_content_not_determined"], reference_id=ref)
        if source.get("is_current") is not True and source.get("status") not in {"active", "current"}:
            return _make_result("needs_input", ["restore_source_current_state_unknown"], reference_id=ref)
        if item.get("claim_type") == "source_fact" and not (
            item.get('visibility') == 'private' and item.get('evidence_status') == 'source_excerpt_unverified'
        ) and (
            source.get("review_status") != "human_reviewed"
            or not isinstance(source.get("reviewed_claim_ids"), list)
            or item.get("candidate_id") not in source["reviewed_claim_ids"]
        ):
            return _make_result("needs_review", ["source_fact_requires_current_claim_specific_review"], reference_id=ref)
    changed, unknown, _ = _evidence_versions_match(item, event_index, source_index, event_refs, source_refs)
    if changed:
        return _make_result("needs_review", ["restore_evidence_content_version_changed"], changed_refs=sorted(changed))
    if unknown:
        return _make_result("needs_input", ["restore_evidence_version_not_available"], unknown_refs=sorted(unknown))
    fact_key = item.get("fact_key")
    conflicts = [other.get("item_id") for other in current_wiki["items"] if other.get("item_id") != item_id
                 and _active_item(other) and fact_key and other.get("fact_key") == fact_key
                 and other.get("claim_text") != item.get("claim_text")]
    if conflicts:
        return _make_result("conflict", ["current_correction_or_claim_conflicts_with_restore"], conflicting_item_ids=conflicts)
    proposal_id = _stable_id("wiki-restore-", {"wiki_id": current_wiki["wiki_id"], "owner_id": current_wiki["owner_id"],
        "base_wiki_version": base_wiki_version, "item_id": item_id, "item_version": item["version"]})
    return _make_result("proposal_ready", [], proposal_id=proposal_id, operation="restore_item",
                        wiki_id=current_wiki["wiki_id"], owner_id=current_wiki["owner_id"],
                        base_wiki_version=base_wiki_version, item_id=item_id, item_version=item["version"],
                        status_after_proposal="pending_human_review", requires_review=True,
                        confirmation_policy="A rechecks authorization/version in a transaction; historical evidence is not revived or republished by this function")
