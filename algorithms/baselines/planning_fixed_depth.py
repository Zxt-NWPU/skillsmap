"""Fixed-depth graph expansion baseline for comparison with goal-aware expansion.

This is an evaluation baseline only. It follows composition edges from whole to parts and
does not estimate learning benefit. Prerequisite legality must still be checked separately.
"""

from __future__ import annotations

from collections import deque
from typing import Any, Mapping


METHOD_VERSION = "planning-fixed-depth-composition-0.1.0"


def fixed_depth_nodes(graph: Mapping[str, Any], root_node_ids: list[str], depth: int = 1) -> list[str]:
    if depth < 0:
        raise ValueError("depth must be non-negative")
    adjacency: dict[str, list[str]] = {}
    for edge in graph.get("edges", []):
        if isinstance(edge, Mapping) and edge.get("relation") == "composition":
            adjacency.setdefault(str(edge.get("source_id")), []).append(str(edge.get("target_id")))
    visited: set[str] = set()
    queue = deque((node_id, 0) for node_id in root_node_ids)
    while queue:
        node_id, level = queue.popleft()
        if node_id in visited or level > depth:
            continue
        visited.add(node_id)
        if level < depth:
            queue.extend((child, level + 1) for child in sorted(adjacency.get(node_id, [])))
    return sorted(visited)
