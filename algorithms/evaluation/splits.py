"""Group-aware fixture and longitudinal data splits."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable, Mapping


SPLITS = {"development", "validation", "frozen_test"}


def split_case_families(cases: Iterable[Mapping[str, Any]], family_assignments: Mapping[str, str]) -> dict[str, list[Mapping[str, Any]]]:
    """Assign all cases from a family to exactly one explicit split."""
    normalized: dict[str, str] = {}
    for family, split in family_assignments.items():
        if split not in SPLITS:
            raise ValueError(f"invalid split for case family {family}: {split}")
        if family in normalized:
            raise ValueError(f"duplicate assignment for family {family}")
        normalized[str(family)] = str(split)
    result: dict[str, list[Mapping[str, Any]]] = {name: [] for name in sorted(SPLITS)}
    seen_case_ids: set[str] = set()
    unassigned: set[str] = set()
    for case in cases:
        if not isinstance(case, Mapping):
            raise ValueError("all cases must be objects")
        case_id = str(case.get("case_id", ""))
        family = str(case.get("case_family", ""))
        if not case_id or not family:
            raise ValueError("every case requires case_id and case_family")
        if case_id in seen_case_ids:
            raise ValueError(f"duplicate case_id: {case_id}")
        seen_case_ids.add(case_id)
        split = normalized.get(family)
        if split is None:
            unassigned.add(family)
        else:
            result[split].append(case)
    if unassigned:
        raise ValueError("unassigned case families: " + ", ".join(sorted(unassigned)))
    return result


def _parse_time(value: Any) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError("recorded_at must be an ISO-8601 timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("recorded_at must include a timezone")
    return parsed.astimezone(timezone.utc)


def split_longitudinal_records(
    records: Iterable[Mapping[str, Any]],
    user_assignments: Mapping[str, str],
    task_family_assignments: Mapping[str, str],
    time_windows: Mapping[str, Mapping[str, str | None]],
) -> dict[str, Any]:
    """Split by explicit user and task-family holdouts, then enforce disjoint time windows.

    A record whose user and task-family mappings disagree is rejected rather than reassigned.
    Time windows are half-open [start, end); omit a bound with null. The caller pre-registers
    IDs and cutoffs; this helper does not infer real-user identities or time thresholds.
    """
    for key, assignments in (("user", user_assignments), ("task family", task_family_assignments)):
        invalid = {value for value in assignments.values() if value not in SPLITS}
        if invalid:
            raise ValueError(f"invalid {key} split values: {sorted(invalid)}")
    windows: dict[str, tuple[datetime | None, datetime | None]] = {}
    for split in SPLITS:
        if split not in time_windows:
            raise ValueError(f"time window missing for {split}")
        window = time_windows[split]
        start = _parse_time(window["start"]) if window.get("start") else None
        end = _parse_time(window["end"]) if window.get("end") else None
        if start and end and start >= end:
            raise ValueError(f"invalid time window for {split}")
        windows[split] = (start, end)
    train_end = windows["development"][1]
    validation_start, validation_end = windows["validation"]
    test_start = windows["frozen_test"][0]
    if not all((train_end, validation_start, validation_end, test_start)):
        raise ValueError("development end, validation start/end, and frozen_test start are required for time isolation")
    if train_end > validation_start or validation_start >= validation_end or validation_end > test_start:
        raise ValueError("development, validation, and frozen_test windows must be ordered and non-overlapping")

    partitions: dict[str, list[Mapping[str, Any]]] = {split: [] for split in sorted(SPLITS)}
    rejected: list[dict[str, Any]] = []
    seen_users: dict[str, set[str]] = {split: set() for split in SPLITS}
    seen_families: dict[str, set[str]] = {split: set() for split in SPLITS}
    for index, record in enumerate(records):
        if not isinstance(record, Mapping):
            rejected.append({"record_index": index, "reason": "record_not_object"})
            continue
        user_id = str(record.get("user_id", ""))
        family = str(record.get("task_family", ""))
        try:
            recorded_at = _parse_time(record.get("recorded_at"))
        except (TypeError, ValueError):
            rejected.append({"record_id": record.get("event_id"), "reason": "missing_or_invalid_recorded_at"})
            continue
        if not user_id or not family or user_id not in user_assignments or family not in task_family_assignments:
            rejected.append({"record_id": record.get("event_id"), "reason": "missing_or_unassigned_user_or_task_family"})
            continue
        user_split = user_assignments[user_id]
        family_split = task_family_assignments[family]
        if user_split != family_split:
            rejected.append({"record_id": record.get("event_id"), "reason": "user_and_task_family_assignments_conflict"})
            continue
        split = user_split
        start, end = windows[split]
        if (start and recorded_at < start) or (end and recorded_at >= end):
            rejected.append({"record_id": record.get("event_id"), "reason": "outside_predeclared_time_window", "split": split})
            continue
        partitions[split].append(record)
        seen_users[split].add(user_id)
        seen_families[split].add(family)

    all_user_sets = [seen_users[name] for name in sorted(SPLITS)]
    all_family_sets = [seen_families[name] for name in sorted(SPLITS)]
    names = sorted(SPLITS)
    for left in range(len(names)):
        for right in range(left + 1, len(names)):
            if all_user_sets[left] & all_user_sets[right]:
                raise AssertionError("user leakage across longitudinal splits")
            if all_family_sets[left] & all_family_sets[right]:
                raise AssertionError("task-family leakage across longitudinal splits")
    return {
        "partitions": partitions,
        "rejected": rejected,
        "counts": {split: len(items) for split, items in partitions.items()},
        "user_counts": {split: len(seen_users[split]) for split in sorted(SPLITS)},
        "task_family_counts": {split: len(seen_families[split]) for split in sorted(SPLITS)},
        "disjointness": {"users": True, "task_families": True, "time_windows_predeclared": True},
    }
