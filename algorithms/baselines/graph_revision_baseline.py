"""Offline rule baseline for validating an explicit SkillsMap graph revision.

This program audits a supplied candidate; it does not invent domain content.
The JSON input has ``base_graph``, ``candidate`` and ``goal`` keys. It emits an
internal impact report and exits 0 only when structural and semantic checks pass.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from skillsmap_algorithms.graph_evolution.api import analyze_revision


def run_case(value: dict[str, Any]) -> dict[str, Any]:
    required = {"base_graph", "candidate", "goal"}
    missing = required - value.keys()
    if missing:
        raise ValueError("input is missing keys: " + ", ".join(sorted(missing)))
    return analyze_revision(value["base_graph"], value["candidate"], value["goal"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON file with base_graph, candidate, and goal")
    args = parser.parse_args(argv)
    try:
        value = json.loads(args.input.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("input JSON root must be an object")
        report = run_case(value)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    validation = report["validation"]
    return 0 if validation["structural"] == "passed" and validation["semantic"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
