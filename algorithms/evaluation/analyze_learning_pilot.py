"""Prepare the frozen pilot collection packet or analyze operator-supplied rows.

No participant rows are created by default. Model outputs, simulated examples,
and unreviewed scores are never treated as learning outcomes.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import re
import shutil
import statistics
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[2]
MATERIALS_DIR = ROOT / "algorithms" / "evaluation" / "pilot_materials"
MATERIAL_VERSION = "learning-pilot-python-transfer-v1.0.0"
OBSERVATION_VERSION = "learning-pilot-observation-v2"
SCORE_MAX = 12
ARMS = ("skillsmap", "baseline")
MATERIAL_FILES = (
    "README.md",
    "protocol.md",
    "operator-script.md",
    "participant-information-and-consent.md",
    "assessment-forms.md",
    "blind-scoring-rubric.md",
    "observation-schema-v2.json",
    "materials-manifest.json",
)
CSV_FIELDS = (
    "schema_version", "participant_id", "consented", "consent_reference", "randomized",
    "randomization_block", "arm", "form_order", "pre_score_points", "post_score_points",
    "budget_minutes", "actual_minutes", "completed", "help_count", "system_call_attempts",
    "retry_count", "input_tokens", "output_tokens", "algorithm_elapsed_seconds", "failure_count",
    "degraded_attempt_count", "assessment_version", "reviewer_references", "independent_scoring",
    "scoring_blinded", "protocol_deviation",
)


def _is_nonnegative_int(value: Any) -> bool:
    return type(value) is int and value >= 0


def _is_nonnegative_number(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _cost_value(value: Any, field: str) -> None:
    if value == "not_measured":
        return
    if not _is_nonnegative_number(value):
        raise ValueError(f"{field} must be a nonnegative number or not_measured")
    if field.endswith("tokens") and not _is_nonnegative_int(value):
        raise ValueError(f"{field} must be a nonnegative integer or not_measured")


def _validate_rows(rows: Any) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int]]:
    if not isinstance(rows, list):
        raise ValueError("observations must be a JSON array")
    groups: dict[str, list[dict[str, Any]]] = {arm: [] for arm in ARMS}
    seen: set[str] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ValueError(f"observation {index + 1} must be an object")
        if row.get("schema_version") != OBSERVATION_VERSION:
            raise ValueError("observation schema_version is unsupported")
        participant_id = row.get("participant_id")
        if not isinstance(participant_id, str) or re.fullmatch(r"P-[A-Z0-9]{4,12}", participant_id) is None:
            raise ValueError("participant_id must be an opaque P- pseudonym, not contact information")
        if participant_id in seen:
            raise ValueError("Each randomized participant must appear once")
        seen.add(participant_id)
        if row.get("consented") is not True or not isinstance(row.get("consent_reference"), str) or not row["consent_reference"] or "@" in row["consent_reference"]:
            raise ValueError("Consent and a separate consent record reference are required")
        if row.get("randomized") is not True or not isinstance(row.get("randomization_block"), str) or not row["randomization_block"]:
            raise ValueError("Only consented, randomized participants belong in this analysis")
        arm = row.get("arm")
        if not isinstance(arm, str) or arm not in groups:
            raise ValueError("Unknown study arm")
        if not isinstance(row.get("form_order"), str) or row["form_order"] not in {"A_then_B", "B_then_A"}:
            raise ValueError("A counterbalanced task form order is required")
        if not _is_nonnegative_int(row.get("pre_score_points")) or row["pre_score_points"] > SCORE_MAX:
            raise ValueError("pre_score_points must be an integer from 0 to 12")
        post = row.get("post_score_points")
        if post is not None and (not _is_nonnegative_int(post) or post > SCORE_MAX):
            raise ValueError("post_score_points must be null or an integer from 0 to 12")
        if post is not None and (row.get("independent_scoring") is not True or row.get("scoring_blinded") is not True):
            raise ValueError("A post score requires independent blinded scoring")
        references = row.get("reviewer_references")
        if not isinstance(references, list) or not all(isinstance(ref, str) and ref for ref in references):
            raise ValueError("reviewer_references must be an array of opaque references")
        if post is not None and (
            len(references) < 2
            or len(set(references)) != len(references)
        ):
            raise ValueError("Two distinct blind reviewer references are required for a scored post-test")
        if post is None and row.get("independent_scoring") is True:
            raise ValueError("An unscored post-test cannot be marked independently scored")
        if row.get("assessment_version") != "python-transfer-rubric-v1.0.0":
            raise ValueError("Assessment rubric version must match the frozen pilot packet")
        if row.get("budget_minutes") != 50 or not _is_nonnegative_number(row.get("actual_minutes")) or row["actual_minutes"] > 50:
            raise ValueError("The shared 50-minute budget and valid actual_minutes are required")
        for field in ("completed", "independent_scoring", "scoring_blinded"):
            if type(row.get(field)) is not bool:
                raise ValueError(f"{field} must be boolean")
        for field in ("help_count", "system_call_attempts", "retry_count", "failure_count", "degraded_attempt_count"):
            if not _is_nonnegative_int(row.get(field)):
                raise ValueError(f"{field} must be a nonnegative integer")
        for field in ("input_tokens", "output_tokens", "algorithm_elapsed_seconds"):
            _cost_value(row.get(field), field)
        if row["retry_count"] > row["system_call_attempts"]:
            raise ValueError("retry_count cannot exceed system_call_attempts")
        groups[arm].append(dict(row))

    budgets = {row["budget_minutes"] for row in rows}
    rubric_versions = {row["assessment_version"] for row in rows}
    if len(budgets) > 1 or len(rubric_versions) > 1:
        raise ValueError("Shared time budget and assessment rubric are required")
    return groups, {arm: len(group) for arm, group in groups.items()}


def _sum_cost(rows: list[dict[str, Any]], field: str) -> dict[str, Any]:
    values = [row[field] for row in rows]
    if not values:
        return {"value": "not_applicable", "status": "not_applicable", "reason": "no randomized participants in this arm"}
    if any(value == "not_measured" for value in values):
        return {"value": "not_measured", "status": "not_measured", "unmeasured_count": sum(value == "not_measured" for value in values)}
    return {"value": sum(values), "status": "measured", "unmeasured_count": 0}


def _rate(numerator: int, denominator: int, reason: str) -> dict[str, Any]:
    if denominator == 0:
        return {"value": None, "status": "not_applicable", "numerator": 0, "denominator": 0, "reason": reason}
    return {"value": numerator / denominator, "status": "measured", "numerator": numerator, "denominator": denominator}


def _bootstrap_gain_difference(gains: Mapping[str, list[float]], seed: int = 17) -> list[float]:
    rng = random.Random(seed)
    samples: list[float] = []
    for _ in range(2000):
        means = {
            arm: statistics.mean(rng.choices(values, k=len(values)))
            for arm, values in gains.items()
        }
        samples.append(means["skillsmap"] - means["baseline"])
    samples.sort()
    return [samples[49], samples[1949]]


def analyze(rows: Any) -> dict[str, Any]:
    groups, randomized_counts = _validate_rows(rows)
    scored = {
        arm: [row for row in cohort if row["post_score_points"] is not None]
        for arm, cohort in groups.items()
    }
    scored_counts = {arm: len(cohort) for arm, cohort in scored.items()}
    completed_counts = {
        arm: sum(row["completed"] is True for row in cohort)
        for arm, cohort in groups.items()
    }
    output: dict[str, Any] = {
        "schema_version": OBSERVATION_VERSION,
        "participant_count": len(rows),
        "randomized_counts": randomized_counts,
        "scored_counts": scored_counts,
        "completed_counts": completed_counts,
        "score_scale": {"minimum": 0, "maximum": SCORE_MAX, "gain_normalization": "point difference divided by 12"},
        "completion_rate": {
            arm: _rate(completed_counts[arm], randomized_counts[arm], "no randomized participants in this arm")
            for arm in ARMS
        },
        "post_score_rate": {
            arm: _rate(scored_counts[arm], randomized_counts[arm], "no randomized participants in this arm")
            for arm in ARMS
        },
        "outcome_scoring_status": "complete" if scored_counts == randomized_counts else "pending_or_missing_scores",
        "randomization_status": "operator_supplied; allocation concealment is not machine-verifiable",
        "learning_effect": "not_measured",
        "costs_by_arm": {},
        "protocol_deviations": sum(bool(row.get("protocol_deviation")) for row in rows),
    }
    for arm, cohort in groups.items():
        output["costs_by_arm"][arm] = {
            "system_call_attempts": _sum_cost(cohort, "system_call_attempts"),
            "retry_count": _sum_cost(cohort, "retry_count"),
            "input_tokens": _sum_cost(cohort, "input_tokens"),
            "output_tokens": _sum_cost(cohort, "output_tokens"),
            "algorithm_elapsed_seconds": _sum_cost(cohort, "algorithm_elapsed_seconds"),
            "failure_count": _sum_cost(cohort, "failure_count"),
            "degraded_attempt_count": _sum_cost(cohort, "degraded_attempt_count"),
            "help_count": _sum_cost(cohort, "help_count"),
            "actual_minutes": _sum_cost(cohort, "actual_minutes"),
        }
    if not rows:
        output.update({
            "status": "not_measured",
            "reason": "No actual consented participants have been recorded.",
            "mean_gain": "not_measured",
            "mean_gain_difference": "not_measured",
            "bootstrap_95_percent_interval": "not_measured",
        })
        return output
    if not all(groups.values()):
        output.update({
            "status": "not_measured",
            "reason": "Both randomized study arms are required before calculating a between-arm difference.",
            "mean_gain": "not_measured",
            "mean_gain_difference": "not_measured",
            "bootstrap_95_percent_interval": "not_measured",
        })
        return output
    if not all(scored.values()):
        output.update({
            "status": "not_measured",
            "reason": "Both arms need at least one independently blind-scored post-test.",
            "mean_gain": "not_measured",
            "mean_gain_difference": "not_measured",
            "bootstrap_95_percent_interval": "not_measured",
        })
        return output

    gains = {
        arm: [
            (row["post_score_points"] - row["pre_score_points"]) / SCORE_MAX
            for row in scored[arm]
        ]
        for arm in ARMS
    }
    difference = statistics.mean(gains["skillsmap"]) - statistics.mean(gains["baseline"])
    incomplete = scored_counts != randomized_counts
    output.update({
        "status": "descriptive_observed_incomplete_followup" if incomplete else "descriptive_observed",
        "sample_sizes": {arm: len(gains[arm]) for arm in ARMS},
        "mean_gain": {arm: statistics.mean(values) for arm, values in gains.items()},
        "mean_gain_difference": difference,
        "bootstrap_95_percent_interval": _bootstrap_gain_difference(gains),
        "seed": 17,
        "learning_effect": "descriptive_only_not_causal",
        "limitations": [
            "Scores are operator-supplied and blind scoring references cannot be verified by this script.",
            "Complete-case summaries with missing follow-up may be biased; randomized participants and missing counts remain reported.",
            "A small feasibility sample and bootstrap interval do not establish causal learning improvement.",
            "Randomization and scoring blinding are recorded assertions, not cryptographically verified facts.",
        ],
    })
    return output


def _material_manifest() -> dict[str, Any]:
    files = {}
    for name in MATERIAL_FILES:
        path = MATERIALS_DIR / name
        data = path.read_bytes()
        files[name] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    return {"material_version": MATERIAL_VERSION, "observation_schema": OBSERVATION_VERSION, "files": files}


def _write_collection_packet(folder: Path) -> dict[str, Any]:
    packet_dir = folder / "pilot-materials"
    packet_dir.mkdir()
    for name in MATERIAL_FILES:
        shutil.copyfile(MATERIALS_DIR / name, packet_dir / name)
    manifest = _material_manifest()
    (packet_dir / "generated-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "collection-template.json").write_text(json.dumps({
        "schema_version": OBSERVATION_VERSION,
        "notice": "Empty collection template. Add actual consented randomized observations only; do not create synthetic participants.",
        "observations": [],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    with (folder / "collection-template.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerow(CSV_FIELDS)
    protocol = {
        "status": "ready_for_human_review_before_recruitment",
        "material_version": MATERIAL_VERSION,
        "observation_schema": OBSERVATION_VERSION,
        "arms": list(ARMS),
        "allocation": "1:1 individual randomized parallel arms, hidden blocks of four within pre-score strata 0-5 and 6-12; no participant assignment created by the tool.",
        "same_conditions": ["goal", "graph", "capability snapshot", "candidate actions/resources", "learning material", "model/system-call limits", "50-minute budget"],
        "scoring": "Two independent blind human raters; third blind adjudicator for a predeclared disagreement; no model self-evaluation.",
        "primary_outcome": "independently scored post-test minus pre-test on the 0-12 parallel transfer-task rubric.",
        "sample_size": {
            "status": "not_set",
            "recruitment_gate": "Before efficacy recruitment, preregister the minimum meaningful difference, variance/power assumptions, interval procedure, and resulting sample size. A small feasibility batch may only report actual counts and uncertainty.",
        },
        "eligibility": {
            "include": ["age 18 or older", "can read the Chinese task sheet", "can complete one session within 50 minutes", "consented", "no previous participation"],
            "exclude_before_randomization": ["formal Python course in the past 6 months", "paid Python development as primary work in the past 12 months", "cannot freeze identical candidate snapshots for both arms"],
        },
        "recruitment_gate": "No recruitment until local contact, retention policy, required ethics review, sample-size plan, and both arm input snapshots are frozen.",
        "privacy": "Use P- pseudonyms; store contact mapping and raw answers under restricted data/private; reports contain aggregates only.",
        "not_measured": "Participant outcomes remain not_measured until actual randomized participants and independent blind scores exist.",
        "materials_manifest": manifest,
    }
    (folder / "collection-protocol.json").write_text(json.dumps(protocol, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", type=Path, help="Operator-supplied learning-pilot-observation-v2 JSON array")
    args = parser.parse_args()
    run_id = "learning-pilot-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = ROOT / "artifacts" / "reports" / run_id
    folder.mkdir(parents=True, exist_ok=False)
    manifest = _write_collection_packet(folder)
    try:
        rows = json.loads(args.observations.read_text(encoding="utf-8-sig")) if args.observations else []
        result = analyze(rows)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        result = {
            "schema_version": OBSERVATION_VERSION,
            "status": "invalid_observations",
            "learning_effect": "not_measured",
            "reason": f"{type(exc).__name__}: {exc}",
            "participant_count": 0,
        }
        (folder / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print("invalid_observations")
        print(folder.relative_to(ROOT))
        return 2
    result["material_version"] = MATERIAL_VERSION
    result["material_manifest_sha256"] = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    result["observation_file_sha256"] = hashlib.sha256(args.observations.read_bytes()).hexdigest() if args.observations else "not_applicable_no_observation_file"
    result["analysis_runtime"] = {
        "python": __import__("platform").python_version(),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "bootstrap_seed": result.get("seed", 17),
        "bootstrap_replicates": 2000,
    }
    (folder / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(result["status"])
    print(folder.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
