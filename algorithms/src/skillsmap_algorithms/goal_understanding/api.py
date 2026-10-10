"""Transparent goal clarification against the shared SkillsMap contract."""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import importlib.util
from pathlib import Path
import re
from typing import Any, Mapping


METHOD_VERSION = "goal-clarification-evidence-draft-v2.2.0"
MAX_QUESTIONS = 3
_UNKNOWN_VALUES = {"", "unknown", "unspecified", "尚未说明", "未说明", "未知"}
_CAPABILITY_CLAIM = re.compile(
    r"熟练掌握|掌握|不熟悉|不懂|不会|不能|会使用|会用|会|能|了解|熟悉|"
    r"用过|做过|学过|零基础|初学|尚未|还没|没学过|未学过|没有|"
    r"\b(?:proficient|familiar|beginner|novice|know|understand|can|"
    r"used|learned|haven't|don't know|not familiar|no experience|unknown|unspecified)\b",
    re.IGNORECASE,
)
_NEGATION_CUE = re.compile(
    r"(?:并不|并非|不是|不再|不曾|不太|不会|不能|无法|不熟悉|不懂|不需要|不包括|不包含|不纳入|"
    r"不涉及|不学习|不要|无需|尚未|还没|没学过|未学过|没有|未|无|排除|"
    r"\b(?:not|no|never|don't|doesn't|didn't|haven't|hasn't|hadn't|"
    r"isn't|aren't|wasn't|weren't|can't|cannot|exclude|excluded|"
    r"excluding|without|avoid)\b)",
    re.IGNORECASE,
)
_CAPABILITY_NEGATION_PREFIX = re.compile(
    r"(?:并不|不太|不|没怎么|没|未|尚未|还没|没有|"
    r"\b(?:not|never|don't|doesn't|didn't|haven't|hasn't|hadn't|"
    r"isn't|aren't|wasn't|weren't|can't|cannot)\s*)$",
    re.IGNORECASE,
)
_EXPLICIT_NO_EXCLUSIONS = re.compile(
    r"(?:无排除(?:项|内容)?|没有排除(?:项|内容)?|暂无排除(?:项|内容)?|"
    r"没有需要排除的内容|nothing excluded|no exclusions|no excluded topics)",
    re.IGNORECASE,
)
_SCOPE_EXCLUSION_CUE = re.compile(
    r"(?:排除|不包括|不包含|不需要|无需|不要|不涉及|不纳入|不学习|跳过|"
    r"\b(?:exclude|excluded|excluding|skip|omit|not include|do not include|"
    r"don't include|not needed|no need|avoid)\b)",
    re.IGNORECASE,
)
_SCOPE_INCLUSION_CUE = re.compile(
    r"(?:范围|包括|包含|涵盖|覆盖|纳入|要学|学习内容|"
    r"\b(?:scope|include|includes|included|cover|covers|learn|study)\b)",
    re.IGNORECASE,
)
_CLAUSE_BOUNDARY = re.compile(
    r"[，,。.;；！？!?\n]|但是|不过|然而|但|\b(?:but|however|yet)\b",
    re.IGNORECASE,
)
_SCOPE_CLAUSE_BOUNDARY = re.compile(
    r"[。.;；！？!?\n]|但是|不过|然而|但|\b(?:but|however|yet)\b",
    re.IGNORECASE,
)
_SCOPE_CUE_NEGATION_PREFIX = re.compile(
    r"(?:并不|并非|不是|不|没|未|不要|无需|"
    r"\b(?:not|never|don't|doesn't|didn't|cannot)\s*)$",
    re.IGNORECASE,
)
_NO_EXCLUSIONS_DENIAL_SUFFIX = re.compile(
    r"(?:不(?:对|正确|准确|成立|是事实)|错误|"
    r"\b(?:is|are|was|were)?\s*not\s+(?:true|correct|accurate)\b)",
    re.IGNORECASE,
)


def clarify_goal(
    request: Mapping[str, Any], *, provider: Any | None = None
) -> dict[str, Any]:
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
    if provider is not None:
        result = _apply_model_clarification(result, request, provider, spec, message)
    _validate_clarification(result)
    return result


def _apply_model_clarification(
    baseline: dict[str, Any],
    request: Mapping[str, Any],
    provider: Any,
    spec: Mapping[str, Any] | None,
    message: str,
) -> dict[str, Any]:
    """Use the model only for evidence-anchored draft fields and questions.

    The model does not confirm a goal. Proposed values for fields already
    supplied in a structured spec are ignored. New values are accepted into an
    internal draft only when the provider points to an exact quote in the user's
    current message; the assembled value must still pass GoalInput and the
    deterministic gap checks before it is exposed as suggested_spec.
    """
    try:
        from skillsmap_algorithms.graph_generation.provider import redact_secrets

        safe_request = {
            "message": redact_secrets(message),
            "base_goal_version": request.get("base_goal_version"),
            "spec": redact_secrets(_model_safe_goal_spec(spec)) if spec is not None else None,
        }
        if hasattr(provider, "clarify"):
            raw = provider.clarify(safe_request)
        elif callable(provider):
            raw = provider(safe_request)
        else:
            raise TypeError("provider must be callable or implement clarify(request)")
        if not isinstance(raw, Mapping):
            raise ValueError("model clarification must be an object")
        allowed = {"questions", "draft_spec", "field_evidence", "warnings"}
        if set(raw) - allowed:
            raise ValueError("model clarification contains unknown fields")
        draft = raw.get("draft_spec")
        evidence = raw.get("field_evidence", {})
        if draft is not None and not isinstance(draft, Mapping):
            raise ValueError("draft_spec must be an object or null")
        if not isinstance(evidence, Mapping):
            raise ValueError("field_evidence must be an object")
        questions = _validated_model_questions(raw.get("questions", []))
        model_warnings = _validated_model_warnings(raw.get("warnings", []))

        merged = deepcopy(dict(spec)) if spec is not None else {}
        if isinstance(draft, Mapping):
            _merge_evidence_anchored_draft(merged, draft, evidence, message)

        complete = _valid_goal_input(merged) and not _find_gaps(merged, message)
        baseline["suggested_spec"] = deepcopy(merged) if complete else None
        baseline["ready_to_confirm"] = bool(complete)
        if complete:
            baseline["questions"] = []
            # A valid draft can be reviewed by the user. It is never marked
            # confirmed here; confirmation remains a business action.
            baseline["warnings"] = [
                warning for warning in baseline["warnings"]
                if "尚不完整" not in warning and "未生成 GoalInput" not in warning
            ]
        else:
            if questions:
                # Model wording can supplement the deterministic priorities,
                # but cannot exceed the existing short-turn question budget.
                baseline["questions"] = list(dict.fromkeys(questions + baseline["questions"]))[:MAX_QUESTIONS]
            if not any("未补写未知内容" in warning for warning in baseline["warnings"]):
                baseline["warnings"].append("目标仍不完整；未补写没有用户原文依据的字段。")
        baseline["warnings"].extend(model_warnings)
        baseline["warnings"] = list(dict.fromkeys(baseline["warnings"]))
        return baseline
    except Exception as error:
        # A provider outage or malformed model draft does not block the
        # deterministic clarification path or turn a draft into confirmation.
        fallback = deepcopy(baseline)
        fallback["warnings"].append(
            "模型澄清不可用或输出无效（" + type(error).__name__ + "）；已保留确定性澄清结果。"
        )
        fallback["warnings"] = list(dict.fromkeys(fallback["warnings"]))
        return fallback


def _validated_model_questions(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > 10:
        raise ValueError("questions must be a short list")
    if any(not isinstance(item, str) or not item.strip() or len(item) > 500 for item in value):
        raise ValueError("questions contain an invalid item")
    return list(dict.fromkeys(item.strip() for item in value))[:MAX_QUESTIONS]


def _validated_model_warnings(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > 10:
        raise ValueError("warnings must be a short list")
    if any(not isinstance(item, str) or not item.strip() or len(item) > 500 for item in value):
        raise ValueError("warnings contain an invalid item")
    return [item.strip() for item in value]


def _merge_evidence_anchored_draft(
    merged: dict[str, Any],
    draft: Mapping[str, Any],
    evidence: Mapping[str, Any],
    message: str,
) -> None:
    top_fields = {
        "title", "domain", "purpose", "current_level", "explanation_preference"
    }
    if set(draft) - (top_fields | {"boundary"}):
        raise ValueError("draft_spec contains unknown GoalInput fields")
    if not set(evidence).issubset(top_fields | {
        "boundary.included_topics", "boundary.excluded_topics",
        "boundary.target_depth", "boundary.notes",
    }):
        raise ValueError("field_evidence contains unknown field paths")
    original_boundary = merged.get("boundary")
    if not isinstance(original_boundary, Mapping):
        original_boundary = {}
    boundary = deepcopy(dict(original_boundary))
    proposed_boundary = draft.get("boundary", {})
    if proposed_boundary is None:
        proposed_boundary = {}
    if not isinstance(proposed_boundary, Mapping):
        raise ValueError("draft boundary must be an object")
    boundary_fields = {"included_topics", "excluded_topics", "target_depth", "notes"}
    if set(proposed_boundary) - boundary_fields:
        raise ValueError("draft boundary contains unknown fields")

    for key in top_fields:
        if key not in draft or (key in merged and not _is_missing(merged[key])):
            continue
        value = draft[key]
        if _evidence_supports(evidence.get(key), value, message, field_path=key):
            merged[key] = deepcopy(value)

    for key, value in proposed_boundary.items():
        path = "boundary." + key
        if key in boundary and not _is_missing(boundary[key]) and not (
            key == "included_topics" and not boundary[key]
        ) and not (key == "excluded_topics" and not boundary[key]):
            continue
        if _evidence_supports(evidence.get(path), value, message, field_path=path):
            boundary[key] = deepcopy(value)
    if boundary:
        merged["boundary"] = boundary


def _model_safe_goal_spec(spec: Mapping[str, Any]) -> dict[str, Any]:
    allowed = {
        "title", "domain", "purpose", "current_level",
        "boundary", "explanation_preference",
    }
    result = {key: deepcopy(spec[key]) for key in allowed if key in spec}
    boundary = result.get("boundary")
    if isinstance(boundary, Mapping):
        result["boundary"] = {
            key: deepcopy(boundary[key])
            for key in ("included_topics", "excluded_topics", "target_depth", "notes")
            if key in boundary
        }
    return result


def _evidence_supports(
    evidence: Any,
    proposed_value: Any,
    message: str,
    *,
    field_path: str | None = None,
) -> bool:
    if isinstance(evidence, str):
        quotes = [evidence]
    elif isinstance(evidence, list) and all(isinstance(item, str) for item in evidence):
        quotes = evidence
    else:
        return False
    if not quotes or any(not quote.strip() or quote not in message for quote in quotes):
        return False
    if isinstance(proposed_value, list):
        if not proposed_value:
            return (
                field_path == "boundary.excluded_topics"
                and any(_EXPLICIT_NO_EXCLUSIONS.search(quote) for quote in quotes)
                and _has_explicit_no_exclusions(message)
            )
        if any(not isinstance(item, str) or not item.strip() for item in proposed_value):
            return False
        if field_path not in {"boundary.included_topics", "boundary.excluded_topics"}:
            return False
        expected_role = "included" if field_path.endswith("included_topics") else "excluded"
        return all(
            _scope_item_has_role(message, item, expected_role, quotes=quotes)
            for item in proposed_value
        )
    if isinstance(proposed_value, str):
        if not proposed_value.strip():
            return False
        positions = _evidence_positions(message, quotes, proposed_value)
        if not positions:
            return False
        if field_path == "current_level":
            return (
                all(
                    _current_level_claim_is_supported(proposed_value, message, start)
                    for start in positions
                )
                and _current_level_assertions_are_consistent(proposed_value, message)
            )
        proposed_negative = _assertion_is_negated(proposed_value, 0, len(proposed_value))
        return all(
            proposed_negative == _assertion_is_negated(
                message, start, start + len(proposed_value)
            )
            for start in positions
        )
    return False


def _evidence_positions(message: str, quotes: list[str], value: str) -> list[int]:
    """Locate every quoted occurrence in the original message, not a clipped quote.

    Evidence has no trusted offset. A repeated quote therefore cannot choose
    only the occurrence whose surrounding words favor the proposed field.
    """
    return sorted({
        quote_start + value_start
        for quote in quotes
        for quote_start in _literal_occurrences(message, quote)
        for value_start in _literal_occurrences(quote, value)
    })


def _clause_bounds(text: str, start: int, end: int, *, scope: bool = False) -> tuple[int, int]:
    pattern = _SCOPE_CLAUSE_BOUNDARY if scope else _CLAUSE_BOUNDARY
    boundaries = list(pattern.finditer(text))
    clause_start = max((match.end() for match in boundaries if match.end() <= start), default=0)
    clause_end = min((match.start() for match in boundaries if match.start() >= end), default=len(text))
    return clause_start, clause_end


def _has_explicit_no_exclusions(text: str) -> bool:
    declarations = list(_EXPLICIT_NO_EXCLUSIONS.finditer(text))
    if not declarations:
        return False
    for declaration in declarations:
        clause_start, clause_end = _clause_bounds(text, declaration.start(), declaration.end())
        prefix = text[clause_start:declaration.start()]
        # A field label introduces the statement; it does not negate it.
        prefix = re.sub(r"(?:排除(?:项|内容)?|exclusions?)\s*[:：]\s*", "", prefix, flags=re.IGNORECASE)
        suffix = text[declaration.end():clause_end]
        if (
            _NEGATION_CUE.search(prefix)
            or _SCOPE_CUE_NEGATION_PREFIX.search(prefix.rstrip())
            or _NO_EXCLUSIONS_DENIAL_SUFFIX.search(suffix)
        ):
            return False
    return True


def _scope_item_has_role(
    message: str, item: str, expected_role: str, *, quotes: list[str]
) -> bool:
    positions = _evidence_positions(message, quotes, item)
    if not positions or any(
        _scope_role_at(message, start, start + len(item)) != expected_role
        for start in positions
    ):
        return False
    # An unquoted, explicit opposite boundary in the same message is still a
    # conflict. Mere mentions (for example in a title) need not establish a role.
    return all(
        _scope_role_at(message, start, start + len(item)) in {None, expected_role}
        for start in _literal_occurrences(message, item)
    )


def _scope_role_at(text: str, start: int, end: int) -> str | None:
    clause_start, clause_end = _clause_bounds(text, start, end, scope=True)
    clause = text[clause_start:clause_end]
    local_start, local_end = start - clause_start, end - clause_start
    exclusions = list(_SCOPE_EXCLUSION_CUE.finditer(clause))
    cues: list[tuple[int, str | None]] = []
    for role, pattern in (("excluded", _SCOPE_EXCLUSION_CUE), ("included", _SCOPE_INCLUSION_CUE)):
        for cue in pattern.finditer(clause):
            if role == "included" and any(
                cue.start() < exclusion.end() and exclusion.start() < cue.end()
                for exclusion in exclusions
            ):
                continue
            prefix = re.split(r"[，,]", clause[:cue.start()])[-1].rstrip()
            contextual_role = None if _SCOPE_CUE_NEGATION_PREFIX.search(prefix) else role
            if cue.end() <= local_start:
                distance = local_start - cue.end()
            elif cue.start() >= local_end:
                distance = cue.start() - local_end + 2
            else:
                distance = 0
            cues.append((distance, contextual_role))
    if not cues:
        return None
    distance = min(candidate[0] for candidate in cues)
    roles = {role for candidate_distance, role in cues if candidate_distance == distance}
    return roles.pop() if len(roles) == 1 else None


def _literal_occurrences(text: str, value: str) -> list[int]:
    positions: list[int] = []
    offset = 0
    while value and (index := text.find(value, offset)) >= 0:
        end = index + len(value)
        left_word = bool(value[0].isascii() and value[0].isalnum())
        right_word = bool(value[-1].isascii() and value[-1].isalnum())
        left_ok = not left_word or index == 0 or not (
            text[index - 1].isascii() and text[index - 1].isalnum()
        )
        right_ok = not right_word or end == len(text) or not (
            text[end].isascii() and text[end].isalnum()
        )
        if left_ok and right_ok:
            positions.append(index)
        offset = index + 1
    return positions


def _current_level_claim_is_supported(value: str, quote: str, quote_start: int) -> bool:
    proposed_claims = list(_CAPABILITY_CLAIM.finditer(value))
    if not proposed_claims:
        return False
    quoted_claims = list(_CAPABILITY_CLAIM.finditer(quote[quote_start:quote_start + len(value)]))
    if len(proposed_claims) != len(quoted_claims):
        return False
    for proposed, quoted in zip(proposed_claims, quoted_claims):
        proposed_negative = _capability_is_negated(value, proposed.start(), proposed.group())
        quote_negative = _capability_is_negated(
            quote, quote_start + quoted.start(), quoted.group()
        )
        if proposed_negative != quote_negative:
            return False
    return True


def _current_level_assertions_are_consistent(value: str, message: str) -> bool:
    positive_markers = {
        "不会": "会", "不能": "能", "不熟悉": "熟悉", "不懂": "懂",
        "don't know": "know", "not familiar": "familiar", "no experience": "experience",
    }
    for claim in _CAPABILITY_CLAIM.finditer(value):
        marker = claim.group()
        # Standalone temporal negators are checked with the capability verb
        # that follows them, rather than inventing a positive counterpart.
        if marker.casefold() in {"尚未", "还没", "没有", "haven't", "unknown", "unspecified"}:
            continue
        marker = positive_markers.get(marker.casefold(), marker)
        _, clause_end = _clause_bounds(value, claim.start(), claim.end())
        assertion = marker + value[claim.end():clause_end]
        proposed_negative = _capability_is_negated(value, claim.start(), claim.group())
        for start in _literal_occurrences(message, assertion):
            if _capability_is_negated(message, start, marker) != proposed_negative:
                return False
    return True


def _capability_is_negated(text: str, start: int, marker: str) -> bool:
    lowered = marker.casefold()
    intrinsically_negative = any(
        token in lowered
        for token in ("不", "没", "未", "can't", "cannot", "don't", "not familiar", "no experience", "haven't", "unknown", "unspecified")
    )
    clause_start, _ = _clause_bounds(text, start, start + len(marker))
    prefix = text[clause_start:start]
    return intrinsically_negative or bool(
        _CAPABILITY_NEGATION_PREFIX.search(prefix) or _NEGATION_CUE.search(prefix)
    )


def _assertion_is_negated(text: str, start: int, end: int) -> bool:
    clause_start, _ = _clause_bounds(text, start, end)
    prefix = text[clause_start:start]
    span = text[start:end]
    return bool(_NEGATION_CUE.search(prefix) or _NEGATION_CUE.search(span))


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
        exclusion_text = text + "\n" + (notes.casefold() if isinstance(notes, str) else "")
        explicit_no_exclusions = _has_explicit_no_exclusions(exclusion_text)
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
    explicit_marker = any(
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
    # Ordinary result statements need no magic "acceptance" prefix. This only
    # recognizes a user-declared result, never verifies feasibility or mastery.
    if explicit_marker:
        return True
    import re
    return bool(re.search(
        r"完成(?:一个|一份|一张|一段|一组|一次|[一二三四五六七八九十\d]+个).+"
        r"|(?:能够|可以|能)独立(?:编写|写出|写|做出|做|拍出|拍|搭建|运行|实现|制作|解释|演示|解决|完成|提交).+",
        value,
    ))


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


def propose_goal_fields(
    request: Mapping[str, Any],
    *,
    provider: Any | None = None,
    provider_timeout_seconds: float = 8.0,
) -> dict[str, Any]:
    """Return version-bound field proposals for a multi-turn goal draft.

    This is a separate protocol from :func:`clarify_goal`: the legacy
    ``Clarification`` shape and ``suggested_spec`` semantics remain unchanged.
    The implementation lives separately to keep this adapter small.
    """
    from .field_proposals import propose_goal_fields as _propose_goal_fields

    return _propose_goal_fields(
        request,
        provider=provider,
        provider_timeout_seconds=provider_timeout_seconds,
    )


@lru_cache(maxsize=1)
def _shared_contracts():
    path = Path(__file__).resolve().parents[4] / "packages" / "contracts" / "api" / "validation.py"
    spec = importlib.util.spec_from_file_location("skillsmap_goal_contract_validation", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("shared contract validator is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
