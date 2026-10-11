"""Small resource-match comparator; quality and access are not relevance signals."""

from __future__ import annotations

from typing import Any, Mapping
from skillsmap_algorithms.resource_ranking.eligibility import resource_access_rejection


METHOD_VERSION = "resource-explicit-map-scope-overlap-0.2.0"


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def rank_resource_matches(
    candidates: list[Mapping[str, Any]], target_node_id: str, target_terms: list[str]
) -> list[dict[str, Any]]:
    """Order an already eligibility-filtered pool using mapping then scope overlap.

    An absent explicit target mapping receives no identity credit; titles are never used
    to bind node identity. Reachability, difficulty, quality basis, and stars are ignored.
    """
    terms = [str(term).casefold() for term in target_terms if str(term).strip()]
    ranked: list[dict[str, Any]] = []
    for candidate in candidates:
        if not isinstance(candidate, Mapping):
            continue
        resource = candidate.get("resource") if isinstance(candidate.get("resource"), Mapping) else candidate
        if resource_access_rejection(resource):
            continue
        match_context = candidate.get("match_context") if isinstance(candidate.get("match_context"), Mapping) else {}
        resource_id = str(resource.get("resource_id", ""))
        if not resource_id:
            continue
        mapped_nodes = {str(value) for value in _list(match_context.get("node_ids"))}
        exact_node_match = bool(target_node_id and target_node_id in mapped_nodes)
        scope_terms = [str(value).casefold() for value in _list(match_context.get("scope_terms")) if str(value).strip()]
        resource_text = str(resource.get("title", "")).casefold()
        hits = sorted({term for term in terms if any(term in value for value in [resource_text, *scope_terms])})
        score = 2.0 if exact_node_match else (len(hits) / max(1, len(terms)))
        ranked.append({
            "resource": dict(resource),
            "ranking": {
                "score": round(score, 6),
                "signals": {"explicit_target_node_match": exact_node_match, "matched_scope_terms": hits},
                "method_version": METHOD_VERSION,
            },
        })
    ranked.sort(key=lambda item: (-item["ranking"]["score"], item["resource"]["resource_id"]))
    for position, item in enumerate(ranked, 1):
        item["ranking"]["position"] = position
    return ranked
