"""Unstructured-summary comparator; private/offline only and not a Wiki writer."""

from __future__ import annotations

from typing import Any, Iterable, Mapping


METHOD_VERSION = "wiki-plain-summary-private-offline-0.1.0"


def plain_summary(events: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Concatenate available event notes as the deliberately weak summary baseline.

    The output has no claim-level citations and must not be used for public Wiki or persistence.
    """
    unique: dict[str, Mapping[str, Any]] = {}
    for event in events:
        if not isinstance(event, Mapping):
            continue
        event_id = event.get("event_id")
        if event_id and event_id not in unique:
            unique[str(event_id)] = event
    notes = [str(event.get("note", "")).strip() for event in unique.values() if str(event.get("note", "")).strip()]
    return {
        "summary": " ".join(notes),
        "event_count": len(unique),
        "learning_event_refs": [],
        "knowledge_source_refs": [],
        "citation_status": "not_provided_by_plain_summary_baseline",
        "visibility": "private_offline_only",
        "persistence_performed": False,
    }
