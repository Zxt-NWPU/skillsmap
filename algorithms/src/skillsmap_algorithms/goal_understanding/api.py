"""Transparent goal clarification against the shared SkillsMap contract."""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import importlib.util
from pathlib import Path
from typing import Any, Mapping


METHOD_VERSION = "goal-clarification-rules-v1.0.0"
MAX_QUESTIONS = 3
_UNKNOWN_VALUES = {"", "unknown", "unspecified", "尚未说明", "未说明", "未知"}


def clarify_goal(request: Mapping[str, Any]) -> dict[str, Any]:
    """Return a contract-shaped Clarification without filling unknown facts.

    Accepted inputs include an AlgorithmRequest-like ``goal.spec`` snapshot,
    a standalone ``spec``, and the business clarification request containing a
    free-text ``message``. A complete spec is echoed as a suggestion; partial
    free text is never promoted to a fabricated GoalInput.
    """
    if not isinstance(request, Mapping):
        raise TypeError("request must be a mapping")

    goal = request.get("goal")
    if not isinstance(goal, Mapping):
        goal = {}
    spec = request.get("spec")
    if not isinstance(spec, Mapping):
        spec = goal.get("spec")
    if not isinstance(spec, Mapping):
        spec = None

    message = _first_text(
        request.get("message"),
        request.get("instruction"),
        request.get("user_message"),
    )
    gaps = _find_gaps(spec, message)
    questions = _prioritized_questions(gaps)

    spec_is_valid = spec is not None and not _schema_gaps(spec) and _valid_goal_input(spec)
    suggested_spec = deepcopy(dict(spec)) if spec_is_valid else None
    ready = suggested_spec is not None and not gaps

    warnings: list[str] = []
    if suggested_spec is None:
        warnings.append("目标信息尚不完整；未生成 GoalInput，也未补写未知内容。")
        if spec is not None and not _schema_gaps(spec) and not _valid_goal_input(spec):
            warnings.append("收到的结构化目标不符合 GoalInput schema；请修正后再确认。")
    if "acceptance" in gaps:
        warnings.append(
            "共享 GoalInput 当前没有独立验收条件字段；可暂记入 boundary.notes，需主控评估契约变更。"
        )
    if not questions and not ready:
        questions = ["请补充目标名称、用途、范围与希望达到的深度。"]

    result = {
        "questions": questions[:MAX_QUESTIONS],
        "suggested_spec": suggested_spec,
        "ready_to_confirm": ready,
        "warnings": warnings,
    }
    _validate_clarification(result)
    return result


def _first_text(*values: Any) -> str:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().casefold() in _UNKNOWN_VALUES
    return False


def _schema_gaps(spec: Mapping[str, Any]) -> list[str]:
    required = (
        "title",
        "domain",
        "purpose",
        "current_level",
        "boundary",
        "explanation_preference",
    )
    missing = [key for key in required if key not in spec or _is_missing(spec.get(key))]
    boundary = spec.get("boundary")
    if not isinstance(boundary, Mapping):
        missing.append("boundary")
    else:
        for key in ("included_topics", "excluded_topics", "target_depth", "notes"):
            if key not in boundary:
                missing.append("boundary." + key)
    return missing


def _find_gaps(spec: Mapping[str, Any] | None, message: str) -> list[str]:
    text = message.casefold()
    gaps: list[str] = []
    if spec is None:
        # The free-text message may express purpose, but does not reliably tell
        # us a domain, learning boundary, current ability or acceptance test.
        gaps.extend(("domain", "scope", "depth", "current_level", "exclusions", "acceptance"))
        if not text:
            gaps.insert(0, "purpose")
        return gaps

    missing = set(_schema_gaps(spec))
    if "title" in missing:
        gaps.append("purpose")
    if "domain" in missing:
        gaps.append("domain")
    if "purpose" in missing:
        gaps.append("purpose")
    if "current_level" in missing:
        gaps.append("current_level")

    boundary = spec.get("boundary")
    if isinstance(boundary, Mapping):
        depth = boundary.get("target_depth")
        if depth in (None, "unspecified"):
            gaps.append("depth")
        included = boundary.get("included_topics")
        if not isinstance(included, list) or not included:
            gaps.append("scope")
        excluded = boundary.get("excluded_topics")
        # Structured notes are also an explicit user statement. Requiring the
        # same declaration again in a chat message prevents complete specs
        # from reaching confirmation through the structured API.
        notes = boundary.get("notes", "")
        exclusion_text = text + " " + (notes.casefold() if isinstance(notes, str) else "")
        explicit_no_exclusions = any(
            marker in exclusion_text for marker in ("无排除", "没有排除", "不排除", "nothing excluded", "no exclusions")
        )
        if not excluded and not explicit_no_exclusions:
            gaps.append("exclusions")
        has_acceptance = _mentions_acceptance(notes) or _mentions_acceptance(spec.get("purpose", "")) or _mentions_acceptance(message)
        if not has_acceptance:
            gaps.append("acceptance")

    if "explanation_preference" in missing:
        gaps.append("explanation_preference")
    # Preserve order while removing repeated gap labels.
    return list(dict.fromkeys(gaps))


def _mentions_acceptance(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    lowered = value.casefold()
    return any(
        marker in lowered
        for marker in (
            "验收",
            "完成标准",
            "算完成",
            "验收条件",
            "acceptance",
            "done when",
            "completion criteria",
        )
    )


def _prioritized_questions(gaps: list[str]) -> list[str]:
    questions: list[str] = []
    if "purpose" in gaps:
        questions.append("你想用这个目标完成什么具体事情？")
    if "domain" in gaps:
        questions.append("这个目标属于什么领域或工作场景？")
    if "scope" in gaps or "depth" in gaps:
        questions.append("这次希望覆盖哪些部分、做到什么深度（了解、能独立完成，还是深入优化）？")
    if "current_level" in gaps:
        questions.append("你已经学过或能独立完成哪些相关内容？")
    if "exclusions" in gaps:
        questions.append("有哪些内容明确不需要纳入这张地图？如果没有，也可以直接说“无”。")
    if "acceptance" in gaps:
        questions.append("做到什么可观察的结果时，你会认为目标完成？")
    if "explanation_preference" in gaps:
        questions.append("你偏好怎样的讲解方式？")
    return questions[:MAX_QUESTIONS]


def _validate_clarification(value: dict[str, Any]) -> None:
    _shared_contracts().validate(value, "Clarification")
    if value["suggested_spec"] is not None:
        _shared_contracts().validate(value["suggested_spec"], "GoalInput")


def _valid_goal_input(spec: Mapping[str, Any]) -> bool:
    try:
        _shared_contracts().validate(dict(spec), "GoalInput")
    except Exception:
        return False
    return True


@lru_cache(maxsize=1)
def _shared_contracts():
    path = Path(__file__).resolve().parents[4] / "packages" / "contracts" / "api" / "validation.py"
    spec = importlib.util.spec_from_file_location("skillsmap_goal_contract_validation", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("shared contract validator is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
