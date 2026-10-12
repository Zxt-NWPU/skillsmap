"""Structural contract checks only; domain learning semantics are owned by member B."""

import json
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[3]
SCHEMA = json.loads(
    (ROOT / "packages/contracts/schemas/skillsmap.schema.json").read_text(
        encoding="utf-8"
    )
)


def validate(value, definition):
    Draft202012Validator(
        {"$ref": "#/$defs/" + definition, "$defs": SCHEMA["$defs"]},
        format_checker=FormatChecker(),
    ).validate(value)


def validate_graph(graph):
    validate(graph, "SkillGraph")
    nodes = [n["node_id"] for n in graph["nodes"]]
    edges = [e["edge_id"] for e in graph["edges"]]
    sources = [s["source_id"] for s in graph["sources"]]
    for values, label in [(nodes, "node"), (edges, "edge"), (sources, "source")]:
        if len(values) != len(set(values)):
            raise ValueError("duplicate " + label + " id")
    for edge in graph["edges"]:
        if edge["source_id"] not in nodes or edge["target_id"] not in nodes:
            raise ValueError("dangling edge")
        if edge["source_id"] == edge["target_id"]:
            raise ValueError("self edge")
    for item in graph["nodes"] + graph["edges"]:
        if any(ref not in sources for ref in item["evidence_refs"]):
            raise ValueError("missing source reference")
    # Grouped/conditional prerequisites require member B semantic validation.
    for relation in ("composition", "prerequisite"):
        adjacency = {n: [] for n in nodes}
        for edge in graph["edges"]:
            if (
                edge["relation"] == relation
                and edge["prerequisite_group"] is None
                and (relation == "composition" or edge["requirement"] == "required")
            ):
                adjacency[edge["source_id"]].append(edge["target_id"])
        visiting = set()
        done = set()

        # A valid 1,000-node chain must not depend on Python's recursion limit.
        for start in nodes:
            if start in done:
                continue
            visiting.add(start)
            stack = [(start, iter(adjacency[start]))]
            while stack:
                node, targets = stack[-1]
                target = next(targets, None)
                if target is None:
                    stack.pop()
                    visiting.remove(node)
                    done.add(node)
                elif target in visiting:
                    raise ValueError("unconditional " + relation + " cycle")
                elif target not in done:
                    visiting.add(target)
                    stack.append((target, iter(adjacency[target])))
