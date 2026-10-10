"""Version-bound multi-turn field proposals for SkillsMap goals.

This module proposes draft edits only. It never persists, confirms, creates a
goal, certifies capability, or emits a learning event.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import re
import threading
from typing import Any, Mapping


METHOD_VERSION = "goal-field-proposals-rules-v1.0.2"
MAX_QUESTIONS = 3
OFFSET_UNIT = "unicode_code_point"

_FIELDS = (
    "spec.title",
    "spec.domain",
    "spec.purpose",
    "spec.current_level",
    "spec.boundary.included_topics",
    "spec.boundary.excluded_topics",
    "spec.boundary.target_depth",
    "spec.boundary.notes",
    "spec.explanation_preference",
)
_TOP_FIELDS = {
    "spec.title": "title",
    "spec.domain": "domain",
    "spec.purpose": "purpose",
    "spec.current_level": "current_level",
    "spec.explanation_preference": "explanation_preference",
}
_BOUNDARY_FIELDS = {
    "spec.boundary.included_topics": "included_topics",
    "spec.boundary.excluded_topics": "excluded_topics",
    "spec.boundary.target_depth": "target_depth",
    "spec.boundary.notes": "notes",
}
_FIELD_LABELS = {
    "spec.title": r"\u76ee\u6807\u540d\u79f0|\u76ee\u6807|\u6807\u9898",
    "spec.domain": r"\u9886\u57df|\u573a\u666f",
    "spec.purpose": r"\u7528\u9014|\u76ee\u7684",
    "spec.current_level": r"\u5df2\u6709\u57fa\u7840|\u5f53\u524d\u6c34\u5e73|\u57fa\u7840",
    "spec.boundary.included_topics": r"\u5b66\u4e60\u5185\u5bb9|\u7eb3\u5165\u8303\u56f4|\u8303\u56f4",
    "spec.boundary.target_depth": r"\u76ee\u6807\u6df1\u5ea6|\u6df1\u5ea6",
    "spec.boundary.notes": r"\u9a8c\u6536\u6761\u4ef6|\u5b8c\u6210\u6807\u51c6|\u9a8c\u6536",
    "spec.explanation_preference": r"\u8bb2\u89e3\u504f\u597d|\u504f\u597d",
}
_NEXT_LABEL = re.compile(
    r"(?:\u76ee\u6807\u540d\u79f0|\u76ee\u6807|\u6807\u9898|\u9886\u57df|\u573a\u666f|"
    r"\u7528\u9014|\u76ee\u7684|\u5df2\u6709\u57fa\u7840|\u5f53\u524d\u6c34\u5e73|\u57fa\u7840|"
    r"\u5b66\u4e60\u5185\u5bb9|\u7eb3\u5165\u8303\u56f4|\u8303\u56f4|\u76ee\u6807\u6df1\u5ea6|"
    r"\u6df1\u5ea6|\u9a8c\u6536\u6761\u4ef6|\u5b8c\u6210\u6807\u51c6|\u9a8c\u6536|"
    r"\u8bb2\u89e3\u504f\u597d|\u504f\u597d|\u6392\u9664\u9879?)\s*[:\uff1a]"
)
_VALUE_END = re.compile(r"[\u3002\uff1b;\uff01\uff1f!?\n]")
_SENTENCE_BOUNDARY = re.compile(
    r"[\uff0c,\u3002\uff1b;\uff01\uff1f!?\n]|\u4f46\u662f|\u4e0d\u8fc7|\u7136\u800c|\u4f46|\b(?:but|however|yet)\b",
    re.IGNORECASE,
)
_LIST_SPLIT = re.compile(r"[\u3001\uff0c,]")
_NO_EXCLUSIONS_INLINE = re.compile(r"[\uff0c,]\s*(?=(?:\u65e0\u6392\u9664|\u6ca1\u6709\u6392\u9664|\u6682\u65e0\u6392\u9664))")
_SCOPE_INLINE = re.compile(r"[\uff0c,]\s*(?=(?:\u4e0d\u5305\u62ec|\u4e0d\u5305\u542b|\u6392\u9664|\u65e0\u6392\u9664|\u6e05\u7a7a|\u6e05\u9664|\u5220\u9664|\u5fd8\u6389))")
_EXPLICIT_NO_EXCLUSIONS = re.compile(
    r"\u65e0\u6392\u9664(?:\u9879|\u5185\u5bb9)?|\u6ca1\u6709\u6392\u9664(?:\u9879|\u5185\u5bb9)?|"
    r"\u6682\u65e0\u6392\u9664(?:\u9879|\u5185\u5bb9)?|\u6ca1\u6709\u9700\u8981\u6392\u9664\u7684\u5185\u5bb9|"
    r"nothing excluded|no exclusions|no excluded topics",
    re.IGNORECASE,
)
_NO_EXCLUSIONS_NEGATION = re.compile(
    r"(?:\u5e76\u4e0d|\u5e76\u975e|\u4e0d\u662f|\u4e0d|\u6ca1|\u672a|\b(?:not|never|don't|doesn't|didn't)\s*)$",
    re.IGNORECASE,
)
_NO_EXCLUSIONS_DENIAL_SUFFIX = re.compile(
    r"(?:\u4e0d(?:\u5bf9|\u6b63\u786e|\u51c6\u786e|\u6210\u7acb|\u662f\u4e8b\u5b9e)|\u9519\u8bef|"
    r"\b(?:is|are|was|were)?\s*not\s+(?:true|correct|accurate)\b)",
    re.IGNORECASE,
)
_CLEAR_WORD = r"\u6e05\u7a7a|\u6e05\u9664|\u5220\u9664|\u79fb\u9664|\u5fd8\u6389"
_CLEAR_NEGATION_PREFIX = re.compile(
    r"(?:\u5e76\u4e0d\u60f3|\u4e0d\u60f3|\u4e0d\u6253\u7b97|\u4e0d\u5e0c\u671b|"
    r"\u5e76\u4e0d\u662f|\u4e0d\u662f|\u5e76\u4e0d|\u5e76\u975e|"
    r"\u4e0d\u9700\u8981|\u65e0\u9700|\u4e0d\u5fc5|\u4e0d\u7528|\u4e0d\u8981|\u522b|"
    r"\u8fd8\u6ca1\u6709|\u6ca1\u6709|\u8fd8\u6ca1|\u5c1a\u672a|\u6682\u65f6\u4e0d|\u6682\u4e0d|\u5148\u4e0d|"
    r"\u4e0d|\u6ca1|\u672a|\b(?:not|never|don't|doesn't|didn't|won't|wouldn't)\s*)$",
    re.IGNORECASE,
)
_NESTED_SCOPE_SUFFIX = re.compile(
    r"\s*(?:\u4e2d\u7684|\u91cc\u7684|\u5185\u7684|\u4e2d|\u91cc|\u5185|\u91cc\u9762|\u91cc\u8fb9)\s*\S"
)
_SCOPE_EXCLUSION_IN_VALUE = re.compile(
    r"(?:[,\uff0c]\s*)?(?:(?:\u4f46\u662f|\u4e0d\u8fc7|\u7136\u800c|\u4f46)\s*)?"
    r"(?:\u4e0d\u5305\u62ec|\u4e0d\u5305\u542b|\u4e0d\u9700\u8981\u7eb3\u5165|\u4e0d\u6d89\u53ca|"
    r"\u4e0d\u7eb3\u5165|\u4e0d\u5b66\u4e60|\u65e0\u9700|\u4e0d\u9700\u8981|\u8df3\u8fc7|"
    r"\u6392\u9664(?!\u9879|\u5185\u5bb9)|exclude(?:d|s|ing)?|skip|omit|without|"
    r"do\s+not\s+include|don't\s+include|not\s+include)",
    re.IGNORECASE,
)
_CLEAR_ALIASES = {
    "spec.title": r"\u76ee\u6807\u540d\u79f0|\u76ee\u6807|\u6807\u9898",
    "spec.domain": r"\u9886\u57df|\u573a\u666f",
    "spec.purpose": r"\u7528\u9014|\u76ee\u7684",
    "spec.current_level": r"\u5df2\u6709\u57fa\u7840|\u5f53\u524d\u6c34\u5e73|\u57fa\u7840",
    "spec.boundary.included_topics": r"\u5b66\u4e60\u5185\u5bb9|\u7eb3\u5165\u8303\u56f4|\u8303\u56f4",
    "spec.boundary.excluded_topics": r"\u6392\u9664\u9879|\u6392\u9664\u5185\u5bb9|\u6392\u9664",
    "spec.boundary.target_depth": r"\u76ee\u6807\u6df1\u5ea6|\u6df1\u5ea6",
    "spec.boundary.notes": r"\u9a8c\u6536\u6761\u4ef6|\u5b8c\u6210\u6807\u51c6|\u9a8c\u6536|\u5907\u6ce8",
    "spec.explanation_preference": r"\u8bb2\u89e3\u504f\u597d|\u504f\u597d",
}
_CAPABILITY_SELF_REPORT = re.compile(
    r"(?:\u6211\u76ee\u524d|\u6211|\u672c\u4eba)?\s*(?:\u719f\u7ec3\u638c\u63e1|\u638c\u63e1|"
    r"\u4e0d\u719f\u6089|\u4e0d\u61c2|\u4e0d\u4f1a|\u4e0d\u80fd|\u4f1a\u4f7f\u7528|\u4f1a\u7528|"
    r"\u4f1a|\u80fd|\u4e86\u89e3|\u719f\u6089|\u7528\u8fc7|\u505a\u8fc7|\u5b66\u8fc7|\u96f6\u57fa\u7840|"
    r"\u521d\u5b66|\u5c1a\u672a|\u8fd8\u6ca1|\u6ca1\u5b66\u8fc7|\u672a\u5b66\u8fc7|\u6ca1\u6709)"
    r"\s*[^\uff0c,\u3002\uff1b;\uff01\uff1f!?\n]+"
)
_NEGATED_FIELD_ACTION = re.compile(
    r"(?:\u4e0d\u60f3|\u4e0d\u9700\u8981|\u4e0d\u8981|\u6ca1\u6709|\u8fd8\u6ca1\u6709|"
    r"\u8fd8\u6ca1|\u5c1a\u672a|\u4e0d|\u6ca1|\u672a|\b(?:not|never|don't|doesn't|didn't)\s*)"
    r"(?:\u6e05\u7a7a|\u6e05\u9664|\u5220\u9664|\u79fb\u9664|\u5fd8\u6389)",
    re.IGNORECASE,
)
_DEPTH_VALUES = {
    "basic": "basic", "application": "application", "deep": "deep", "unspecified": "unspecified",
    "\u57fa\u7840": "basic", "\u5165\u95e8": "basic", "\u4e86\u89e3": "basic", "\u80fd\u89e3\u91ca": "basic",
    "\u5e94\u7528": "application", "\u5b9e\u8df5": "application", "\u80fd\u5b8c\u6210": "application", "\u72ec\u7acb\u5b8c\u6210": "application",
    "\u6df1\u5165": "deep", "\u6df1\u5ea6": "deep", "\u4f18\u5316": "deep",
}


@dataclass
class _Candidate:
    value: Any
    operation: str = "set"
    evidence: list[dict[str, Any]] = field(default_factory=list)
    invalid: bool = False


def propose_goal_fields(
    request: Mapping[str, Any],
    *,
    provider: Any | None = None,
    provider_timeout_seconds: float = 8.0,
) -> dict[str, Any]:
    """Return a legacy Clarification plus optional field_proposals.

    ``turns[].message`` is the only historical text considered; assistant
    clarification content and private turn metadata are never used as evidence.
    Offsets are zero-based, half-open Unicode code-point positions in the exact
    original message. JavaScript consumers need a code-point to UTF-16 map.
    """
    if not isinstance(request, Mapping):
        raise TypeError("request must be a mapping")
    base_version = request.get("base_conversation_version")
    if isinstance(base_version, bool) or not isinstance(base_version, int) or base_version < 0:
        raise ValueError("base_conversation_version must be a non-negative integer")
    current_version = request.get("conversation_version")
    if current_version is not None:
        if isinstance(current_version, bool) or not isinstance(current_version, int) or current_version < 0:
            raise ValueError("conversation_version must be a non-negative integer")
        if current_version != base_version:
            raise ValueError("stale base_conversation_version; proposals were not generated")

    draft = request.get("draft_spec", {})
    if not isinstance(draft, Mapping):
        raise ValueError("draft_spec must be an object")
    _shared_contracts().validate(dict(draft), "GoalDraft")
    turns = request.get("turns", [])
    if not isinstance(turns, list) or len(turns) > 20:
        raise ValueError("turns must contain at most 20 stored turns")
    messages: list[str] = []
    for turn in turns:
        if not isinstance(turn, Mapping):
            raise ValueError("each turn must be an object")
        message = turn.get("message")
        if not isinstance(message, str) or not message.strip() or len(message) > 2000:
            raise ValueError("each turn needs a non-empty message of at most 2000 characters")
        messages.append(message)
    current_message = request.get("current_message", "")
    if not isinstance(current_message, str) or len(current_message) > 2000:
        raise ValueError("current_message must be a string of at most 2000 characters")
    messages.append(current_message)

    field_states = request.get("field_state", request.get("field_states", {}))
    if not isinstance(field_states, Mapping) or set(field_states) - set(_FIELDS):
        raise ValueError("field_state must map known GoalInput field paths")
    normalized_states = {path: _normalize_field_state(state, path) for path, state in field_states.items()}
    _shared_contracts().validate(dict(request), "GoalFieldProposalRequest")
    proposals = _build_proposals(draft, messages, normalized_states, base_version)
    model_result = {"field_proposals": proposals, "questions": _questions_for(proposals), "warnings": []}
    if provider is not None:
        _apply_provider_suggestions(model_result, request, draft, messages, provider, provider_timeout_seconds)

    # The old four fields retain their old meaning; field proposals never
    # mutate draft_spec or make a partial target look ready to confirm.
    from skillsmap_algorithms.goal_understanding.api import clarify_goal

    clarification = clarify_goal({"spec": dict(draft) if draft else None, "message": current_message})
    clarification["questions"] = list(dict.fromkeys(
        [*model_result["questions"], *clarification["questions"]]
    ))[:MAX_QUESTIONS]
    field_proposals = _public_proposals(proposals)
    if field_proposals:
        _validate_public_evidence(field_proposals, messages, base_version)
        clarification["field_proposals"] = field_proposals
    clarification["warnings"] = list(dict.fromkeys([
        *clarification["warnings"], *model_result["warnings"]
    ]))
    _shared_contracts().validate(clarification, "Clarification")
    result = {
        "clarification": clarification,
        "field_state_updates": _field_state_updates(proposals, normalized_states, base_version),
    }
    _shared_contracts().validate(result, "GoalFieldProposalResult")
    return result


def _normalize_field_state(value: Any, path: str) -> dict[str, Any]:
    state = {"status": value} if isinstance(value, str) else dict(value) if isinstance(value, Mapping) else None
    if state is None:
        raise ValueError(f"field state for {path} must be a string or object")
    allowed = {"unknown", "needs_clarification", "explicit", "user_provided", "suggested", "cleared"}
    if state.get("status") not in allowed:
        raise ValueError(f"field state for {path} has an unsupported status")
    if state["status"] == "explicit":
        state["status"] = "user_provided"
    for key in ("cleared_through_turn_index", "source_turn_index"):
        if key in state and (isinstance(state[key], bool) or not isinstance(state[key], int) or state[key] < -1):
            raise ValueError(f"{key} for {path} must be an integer >= -1")
    return state


def _build_proposals(draft: Mapping[str, Any], messages: list[str], field_states: Mapping[str, Any], base_version: int) -> list[dict[str, Any]]:
    parsed = [_parse_turn(message, index) for index, message in enumerate(messages)]
    proposals: list[dict[str, Any]] = []
    for path in _FIELDS:
        state = field_states.get(path, {})
        status = state.get("status", "unknown")
        draft_value = _draft_value(draft, path)
        has_draft = _has_value(draft_value)
        value = deepcopy(draft_value) if has_draft else None
        evidence: list[dict[str, Any]] = []
        operation = "none"
        explicit_event = False
        effective_status = status
        if status == "cleared":
            cutoff = state.get("cleared_through_turn_index", len(messages) - 2)
            value = None
            start_at = max(0, cutoff + 1)
        else:
            start_at = (
                max(0, state.get("source_turn_index", -1) + 1)
                if has_draft and "source_turn_index" in state
                else 0
            )

        for turn_index in range(start_at, len(parsed)):
            candidates = parsed[turn_index].get(path, [])
            if not candidates:
                continue
            distinct = {(item.operation, _value_key(item.value)) for item in candidates}
            if len(distinct) > 1 or any(item.invalid for item in candidates):
                effective_status, value, operation = "needs_clarification", None, "ask"
                evidence = _combine_evidence(candidates)
                explicit_event = False
                continue
            winner = candidates[-1]
            value, operation, effective_status = deepcopy(winner.value), winner.operation, "user_provided"
            evidence = _combine_evidence(candidates)
            explicit_event = True

        if effective_status == "needs_clarification":
            operation, value = "ask", None
        elif effective_status == "cleared" and not explicit_event:
            operation, value, evidence = "none", None, []
        elif effective_status == "suggested" and not explicit_event:
            operation, value = "none", deepcopy(draft_value)
        elif effective_status == "user_provided" and not explicit_event:
            operation, value = "none", deepcopy(draft_value)
        elif effective_status == "unknown" and not explicit_event:
            operation, value = "none", deepcopy(draft_value) if has_draft else None
        proposals.append({
            "field": path,
            "status": effective_status,
            "operation": operation,
            "value": value,
            "evidence": evidence,
            "base_conversation_version": base_version,
            "method_version": METHOD_VERSION,
        })
    return proposals


def _parse_turn(message: str, turn_index: int) -> dict[str, list[_Candidate]]:
    result: dict[str, list[_Candidate]] = {}

    def add(path: str, value: Any, start: int, end: int, *, invalid: bool = False, operation: str = "set") -> None:
        if end <= start:
            return
        if operation != "clear" and not _valid_field_value(path, value, operation):
            invalid = True
        result.setdefault(path, []).append(_Candidate(
            value=value,
            operation=operation,
            evidence=[{
                "turn_index": turn_index,
                "quote": message[start:end],
                "start": start,
                "end": end,
                "offset_unit": OFFSET_UNIT,
            }],
            invalid=invalid,
        ))

    for path, labels in _FIELD_LABELS.items():
        pattern = re.compile(
            rf"(?P<label>{labels})\s*(?:\u6539\u6210|\u6539\u4e3a|\u66f4\u65b0\u4e3a|\u8bbe\u7f6e\u4e3a|\u8bbe\u4e3a|\u662f|\u4e3a|[:\uff1a])\s*"
            rf"(?P<value>[^\u3002\uff1b;\uff01\uff1f!?\n]+?)(?=$|[\u3002\uff1b;\uff01\uff1f!?\n]|[,\uff0c]\s*{_NEXT_LABEL.pattern})",
            re.IGNORECASE,
        )
        for match in pattern.finditer(message):
            captured = match.group("value")
            if path == "spec.boundary.included_topics":
                captured = _included_scope_prefix(captured)
            raw = _trim_capture(captured)
            if not raw:
                continue
            if path.endswith("included_topics"):
                items = _split_items(raw)
                if items:
                    end = match.start("value") + len(captured.rstrip())
                    add(path, items, match.start(), end)
            elif path.endswith("target_depth"):
                depth = _normalize_depth(raw)
                end = match.start("value") + len(raw)
                add(path, depth, match.start(), end, invalid=depth is None)
            else:
                end = match.start("value") + len(raw)
                add(path, raw, match.start(), end)

    if not result.get("spec.current_level"):
        for match in _CAPABILITY_SELF_REPORT.finditer(message):
            raw = match.group(0).strip()
            if _NEGATED_FIELD_ACTION.search(raw):
                continue
            # Available study time and desired outcomes are not present ability.
            # Keep the original offsets; never rewrite future goals as mastery.
            boundaries = list(_SENTENCE_BOUNDARY.finditer(message[:match.start()]))
            clause_start = boundaries[-1].end() if boundaries else 0
            prefix = message[clause_start:match.start()]
            if re.search(r'希望|想要|想|打算|计划|目标|每周|每天|每月|以后|将来|如果|假如|假设|比如|例如|朋友|同学|他说|她说', prefix):
                continue
            start = match.start() + len(match.group(0)) - len(match.group(0).lstrip())
            add("spec.current_level", raw, start, start + len(raw))

    _parse_array_deltas(message, add)
    _parse_exclusions(message, add)
    _parse_clears(message, add)
    return result


def _parse_exclusions(message: str, add: Any) -> None:
    for match in _EXPLICIT_NO_EXCLUSIONS.finditer(message):
        if _no_exclusion_is_positive(message, match.start(), match.end()):
            add("spec.boundary.excluded_topics", [], match.start(), match.end())
    labels = re.compile(r"\u6392\u9664(?:\u9879|\u5185\u5bb9)?\s*[:\uff1a]\s*(?P<value>[^\u3002\uff1b;\uff01\uff1f!?\n]+)")
    for match in labels.finditer(message):
        raw = _trim_capture(match.group("value"))
        if raw and not _EXPLICIT_NO_EXCLUSIONS.search(raw):
            items = _split_items(raw)
            if items:
                add("spec.boundary.excluded_topics", items, match.start(), match.start("value") + len(raw))
    cues = re.compile(
        r"(?P<cue>\u4e0d\u5305\u62ec|\u4e0d\u5305\u542b|\u4e0d\u9700\u8981\u7eb3\u5165|\u4e0d\u6d89\u53ca|"
        r"\u4e0d\u7eb3\u5165|\u4e0d\u5b66\u4e60|\u65e0\u9700|\u4e0d\u9700\u8981|\u8df3\u8fc7|"
        r"\u6392\u9664(?!\u9879|\u5185\u5bb9)|exclude(?:d|s|ing)?|skip|omit|without)\s*[:\uff1a]?\s*"
        r"(?P<value>[^\u3002\uff1b;\uff01\uff1f!?\n]+)",
        re.IGNORECASE,
    )
    for match in cues.finditer(message):
        if _cue_is_negated(message, match.start("cue")):
            continue
        raw = _trim_capture(match.group("value"))
        if not raw or re.match(r"^(?:\u6392\u9664|\u4e0d\u5305\u62ec|exclude\b|skip\b|omit\b)", raw, re.IGNORECASE):
            continue
        items = _split_items(raw)
        if items:
            add("spec.boundary.excluded_topics", items, match.start(), match.start("value") + len(raw))


def _parse_array_deltas(message: str, add: Any) -> None:
    additions = re.compile(
        r"(?P<phrase>(?:(?:\u8303\u56f4|\u5b66\u4e60\u5185\u5bb9|\u6392\u9664\u9879|\u6392\u9664\u5185\u5bb9)\s*)?"
        r"(?:\u65b0\u589e|\u589e\u52a0|\u6dfb\u52a0|\u52a0\u5165|\u8865\u5145)\s*[:\uff1a]?\s*"
        r"(?P<value>[^\u3002\uff1b;\uff01\uff1f!?\n]+?)\s*(?:\u5230|\u8fdb)(?P<field>\u8303\u56f4|\u5b66\u4e60\u5185\u5bb9|\u6392\u9664\u9879|\u6392\u9664\u5185\u5bb9))"
    )
    removals = re.compile(
        r"(?P<phrase>(?:\u4ece)?(?P<field>\u8303\u56f4|\u5b66\u4e60\u5185\u5bb9|\u6392\u9664\u9879|\u6392\u9664\u5185\u5bb9)(?:\u4e2d|\u91cc)?\s*"
        r"(?:\u79fb\u9664|\u5220\u9664|\u53bb\u6389)\s*[:\uff1a]?\s*(?P<value>[^\u3002\uff1b;\uff01\uff1f!?\n]+))"
    )
    for pattern, operation in ((additions, "add"), (removals, "remove")):
        for match in pattern.finditer(message):
            path = "spec.boundary.excluded_topics" if "\u6392\u9664" in match.group("field") else "spec.boundary.included_topics"
            items = _split_items(_trim_capture(match.group("value")))
            if items:
                add(path, items, match.start("phrase"), match.end("phrase"), operation=operation)


def _parse_clears(message: str, add: Any) -> None:
    for path, aliases in _CLEAR_ALIASES.items():
        patterns = (
            re.compile(rf"(?P<phrase>(?:{_CLEAR_WORD})\s*(?:\u4e4b\u524d\u7684|\u539f\u6765\u7684|\u6240\u6709)?\s*(?:\u8fd9\u4e2a)?(?:{aliases}))"),
            re.compile(rf"(?P<phrase>(?:\u628a|\u5c06)?(?:{aliases})(?:\u5b57\u6bb5)?\s*(?:\u7ed9\u6211)?\s*(?:{_CLEAR_WORD}))"),
        )
        for pattern in patterns:
            for match in pattern.finditer(message):
                start, end = match.start("phrase"), match.end("phrase")
                if _clear_is_negated(message, start) or _clear_targets_nested_scope(message, end):
                    continue
                add(path, None, start, end, operation="clear")


def _clear_is_negated(message: str, start: int) -> bool:
    left = max((match.end() for match in _SENTENCE_BOUNDARY.finditer(message, 0, start)), default=0)
    return bool(_CLEAR_NEGATION_PREFIX.search(message[left:start].rstrip()))


def _clear_targets_nested_scope(message: str, end: int) -> bool:
    return bool(_NESTED_SCOPE_SUFFIX.match(message[end:]))


def _included_scope_prefix(value: str) -> str:
    match = _SCOPE_EXCLUSION_IN_VALUE.search(value)
    return value[:match.start()] if match else value


def _no_exclusion_is_positive(text: str, start: int, end: int) -> bool:
    left = max((m.end() for m in _SENTENCE_BOUNDARY.finditer(text, 0, start)), default=0)
    right = min((m.start() for m in _SENTENCE_BOUNDARY.finditer(text, end)), default=len(text))
    prefix = re.sub(r"(?:\u6392\u9664(?:\u9879|\u5185\u5bb9)?|exclusions?)\s*[:\uff1a]\s*", "", text[left:start], flags=re.IGNORECASE)
    suffix = text[end:right]
    return not _NO_EXCLUSIONS_NEGATION.search(prefix.rstrip()) and not _NO_EXCLUSIONS_DENIAL_SUFFIX.search(suffix)


def _cue_is_negated(text: str, start: int) -> bool:
    left = max((m.end() for m in _SENTENCE_BOUNDARY.finditer(text, 0, start)), default=0)
    return bool(re.search(r"(?:\u4e0d|\u6ca1|\u672a|\u4e0d\u8981|\u65e0\u9700|\u4e0d\u9700\u8981|not|never|don't|doesn't|didn't)\s*$", text[left:start], re.IGNORECASE))


def _trim_capture(value: str) -> str:
    value = value.strip().strip(" \t\u3000\uff1a:,\uff0c\u3001")
    inline_matches = [match for pattern in (_NO_EXCLUSIONS_INLINE, _SCOPE_INLINE) if (match := pattern.search(value))]
    inline = min(inline_matches, key=lambda match: match.start()) if inline_matches else None
    if inline:
        value = value[:inline.start()].strip()
    next_label = _NEXT_LABEL.search(value)
    if next_label:
        value = value[:next_label.start()].strip().strip(" \u3000\uff0c,\u3001")
    return value


def _split_items(value: str) -> list[str]:
    return list(dict.fromkeys(part.strip().strip(" \u3000\uff1a:") for part in _LIST_SPLIT.split(value) if part.strip().strip(" \u3000\uff1a:")))


def _normalize_depth(value: str) -> str | None:
    normalized = value.strip().casefold()
    if normalized in _DEPTH_VALUES:
        return _DEPTH_VALUES[normalized]
    for cue, depth in _DEPTH_VALUES.items():
        if cue.isascii() and cue in normalized:
            return depth
    return None


def _valid_field_value(path: str, value: Any, operation: str) -> bool:
    if path in {"spec.boundary.included_topics", "spec.boundary.excluded_topics"}:
        if not isinstance(value, list) or len(value) > 1000:
            return False
        if operation in {"add", "remove"} and not value:
            return False
        if path.endswith("included_topics") and not value:
            return False
        return all(isinstance(item, str) and 0 < len(item) <= 300 for item in value)
    if path == "spec.boundary.target_depth":
        return value in {"basic", "application", "deep", "unspecified"}
    maximum = {
        "spec.title": 120,
        "spec.domain": 160,
        "spec.purpose": 2000,
        "spec.current_level": 2000,
        "spec.boundary.notes": 2000,
        "spec.explanation_preference": 500,
    }.get(path, 0)
    return isinstance(value, str) and bool(value.strip()) and len(value) <= maximum


def _draft_value(draft: Mapping[str, Any], path: str) -> Any:
    if path in _TOP_FIELDS:
        return deepcopy(draft.get(_TOP_FIELDS[path]))
    boundary = draft.get("boundary")
    return deepcopy(boundary.get(_BOUNDARY_FIELDS[path])) if isinstance(boundary, Mapping) else None


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip()) and value.strip().casefold() not in {"unknown", "unspecified", "\u5c1a\u672a\u8bf4\u660e", "\u672a\u8bf4\u660e", "\u672a\u77e5"}
    if isinstance(value, list):
        return bool(value)
    return value != "unspecified"


def _value_key(value: Any) -> str:
    return repr(value)


def _combine_evidence(candidates: list[_Candidate]) -> list[dict[str, Any]]:
    combined = []
    seen = set()
    for candidate in candidates:
        for evidence in candidate.evidence:
            key = (evidence["turn_index"], evidence["start"], evidence["end"], evidence["quote"])
            if key not in seen:
                combined.append(deepcopy(evidence))
                seen.add(key)
    return combined


def _questions_for(proposals: list[dict[str, Any]]) -> list[str]:
    labels = {
        "spec.title": "\u76ee\u6807\u540d\u79f0\u662f\u4ec0\u4e48\uff1f",
        "spec.domain": "\u8fd9\u4e2a\u76ee\u6807\u5c5e\u4e8e\u4ec0\u4e48\u9886\u57df\u6216\u573a\u666f\uff1f",
        "spec.purpose": "\u4f60\u5e0c\u671b\u7528\u8fd9\u4e2a\u76ee\u6807\u5b8c\u6210\u4ec0\u4e48\uff1f",
        "spec.current_level": "\u4f60\u76ee\u524d\u6709\u54ea\u4e9b\u76f8\u5173\u57fa\u7840\uff1f\uff08\u81ea\u8ff0\u4ec5\u7528\u4e8e\u76ee\u6807\u8349\u7a3f\uff0c\u4e0d\u4f5c\u4e3a\u638c\u63e1\u8bc1\u660e\u3002\uff09",
        "spec.boundary.included_topics": "\u8fd9\u6b21\u5e0c\u671b\u8986\u76d6\u54ea\u4e9b\u5185\u5bb9\uff1f",
        "spec.boundary.excluded_topics": "\u6709\u54ea\u4e9b\u5185\u5bb9\u9700\u8981\u660e\u786e\u6392\u9664\uff1f\u5982\u679c\u6ca1\u6709\uff0c\u8bf7\u660e\u786e\u8bf4\u201c\u65e0\u6392\u9664\u9879\u201d\u3002",
        "spec.boundary.target_depth": "\u5e0c\u671b\u8fbe\u5230\u4ec0\u4e48\u6df1\u5ea6\uff1a\u57fa\u7840\u3001\u5e94\u7528\u8fd8\u662f\u6df1\u5165\uff1f",
        "spec.boundary.notes": "\u505a\u5230\u4ec0\u4e48\u53ef\u89c2\u5bdf\u7ed3\u679c\u65f6\u7b97\u5b8c\u6210\uff1f",
        "spec.explanation_preference": "\u4f60\u504f\u597d\u600e\u6837\u7684\u8bb2\u89e3\u65b9\u5f0f\uff1f",
    }
    questions = []
    for proposal in proposals:
        if proposal["status"] == "needs_clarification":
            questions.append(labels[proposal["field"]])
    for proposal in proposals:
        if proposal["status"] == "unknown" and not _has_value(proposal["value"]):
            questions.append(labels[proposal["field"]])
    return list(dict.fromkeys(questions))[:MAX_QUESTIONS]


def _public_proposals(proposals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    public = []
    for proposal in proposals:
        if proposal["status"] == "user_provided":
            operation = proposal["operation"]
            if operation not in {"set", "clear", "add", "remove"} or not proposal["evidence"]:
                continue
            item = {
                "field_path": proposal["field"],
                "operation": operation,
                "status": "explicit",
                "evidence": deepcopy(proposal["evidence"]),
                "base_conversation_version": proposal["base_conversation_version"],
                "method_version": METHOD_VERSION,
            }
            if operation != "clear":
                item["value"] = deepcopy(proposal["value"])
            public.append(item)
        elif proposal["status"] == "suggested" and proposal["operation"] == "suggest":
            public.append({
                "field_path": proposal["field"],
                "operation": "set",
                "status": "suggested",
                "value": deepcopy(proposal["value"]),
                "evidence": [],
                "base_conversation_version": proposal["base_conversation_version"],
                "method_version": METHOD_VERSION,
            })
    return public


def _validate_public_evidence(proposals: list[dict[str, Any]], messages: list[str], base_version: int) -> None:
    for proposal in proposals:
        if proposal["base_conversation_version"] != base_version:
            raise ValueError("field proposal version binding is inconsistent")
        for evidence in proposal["evidence"]:
            index, start, end = evidence["turn_index"], evidence["start"], evidence["end"]
            if not 0 <= index < len(messages) or not 0 <= start < end <= len(messages[index]):
                raise ValueError("field proposal evidence is outside its source turn")
            if messages[index][start:end] != evidence["quote"]:
                raise ValueError("field proposal evidence quote does not match its source turn")


def _field_state_updates(proposals: list[dict[str, Any]], old_states: Mapping[str, Any], base_version: int) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    status_map = {
        "user_provided": "explicit",
        "unknown": "unknown",
        "needs_clarification": "needs_clarification",
        "suggested": "suggested",
        "cleared": "cleared",
    }
    for proposal in proposals:
        path = proposal["field"]
        state: dict[str, Any] = {
            "status": "cleared" if proposal["operation"] == "clear" else status_map[proposal["status"]],
            "base_conversation_version": base_version,
        }
        previous = old_states.get(path, {})
        if state["status"] == "cleared":
            clear_turn = next((item["turn_index"] for item in reversed(proposal["evidence"])), None)
            cutoff = clear_turn if clear_turn is not None else previous.get("cleared_through_turn_index")
            if cutoff is not None:
                state["cleared_through_turn_index"] = cutoff
        else:
            source_turn = next((item["turn_index"] for item in reversed(proposal["evidence"])), None)
            if source_turn is None:
                source_turn = previous.get("source_turn_index")
            if source_turn is not None:
                state["source_turn_index"] = source_turn
        updates[path] = state
    return updates


def _apply_provider_suggestions(result: dict[str, Any], request: Mapping[str, Any], draft: Mapping[str, Any], messages: list[str], provider: Any, timeout_seconds: float) -> None:
    try:
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)) or timeout_seconds <= 0:
            raise ValueError("provider_timeout_seconds must be positive")
        from skillsmap_algorithms.graph_generation.provider import redact_secrets

        safe = {
            "base_conversation_version": request["base_conversation_version"],
            "draft_spec": redact_secrets(deepcopy(dict(draft))),
            "turns": [{"message": redact_secrets(message)} for message in messages[:-1]],
            "current_message": redact_secrets(messages[-1]),
            "field_state": redact_secrets(deepcopy(dict(request.get("field_state", {})))),
        }
        answer: list[Any] = []
        finished = threading.Event()

        def invoke() -> None:
            try:
                if hasattr(provider, "propose_fields"):
                    answer.append(provider.propose_fields(safe))
                elif callable(provider):
                    answer.append(provider(safe))
                else:
                    raise TypeError("provider must be callable or implement propose_fields(request)")
            except BaseException as error:
                answer.append(error)
            finally:
                finished.set()

        threading.Thread(target=invoke, name="goal-field-proposal-provider", daemon=True).start()
        if not finished.wait(float(timeout_seconds)):
            raise TimeoutError("goal field proposal provider timed out")
        raw = answer[0]
        if isinstance(raw, BaseException):
            raise raw
        if not isinstance(raw, Mapping) or set(raw) - {"suggestions", "questions"}:
            raise ValueError("provider output must contain only suggestions and questions")
        suggestions = raw.get("suggestions", {})
        questions = raw.get("questions", [])
        if not isinstance(suggestions, Mapping) or set(suggestions) - set(_FIELDS):
            raise ValueError("provider suggestions contain an unknown field")
        if not isinstance(questions, list) or len(questions) > 10 or any(not isinstance(q, str) or not q.strip() or len(q) > 500 for q in questions):
            raise ValueError("provider questions are invalid")
        by_field = {proposal["field"]: proposal for proposal in result["field_proposals"]}
        accepted_suggestions = []
        for path, value in suggestions.items():
            proposal = by_field[path]
            if proposal["status"] != "unknown" or _has_value(proposal["value"]):
                continue
            # The model cannot invent a user experience claim or an empty
            # exclusion declaration. Suggestions carry no original evidence.
            if path == "spec.current_level" or (path == "spec.boundary.excluded_topics" and value == []):
                continue
            if not _valid_suggestion(path, value):
                raise ValueError("provider suggestion has an invalid value")
            accepted_suggestions.append((proposal, value))
        for proposal, value in accepted_suggestions:
            proposal.update({"status": "suggested", "operation": "suggest", "value": deepcopy(value), "evidence": []})
        result["questions"] = list(dict.fromkeys([*questions, *result["questions"]]))[:MAX_QUESTIONS]
    except Exception as error:
        result["warnings"].append(
            "\u5b57\u6bb5\u63d0\u6848 provider \u4e0d\u53ef\u7528\u6216\u8f93\u51fa\u65e0\u6548\uff08"
            + type(error).__name__
            + "\uff09\uff1b\u5df2\u4fdd\u7559\u5df2\u6709\u8349\u7a3f\u548c\u89c4\u5219\u63d0\u6848\u3002"
        )


def _valid_suggestion(path: str, value: Any) -> bool:
    if path in {"spec.boundary.included_topics", "spec.boundary.excluded_topics"}:
        return bool(value) and isinstance(value, list) and all(isinstance(item, str) and item.strip() for item in value)
    if path == "spec.boundary.target_depth":
        return value in {"basic", "application", "deep", "unspecified"}
    max_length = {
        "spec.title": 120,
        "spec.domain": 160,
        "spec.purpose": 2000,
        "spec.boundary.notes": 2000,
        "spec.explanation_preference": 500,
    }.get(path, 0)
    return isinstance(value, str) and bool(value.strip()) and len(value) <= max_length


def _shared_contracts():
    from skillsmap_algorithms.goal_understanding.api import _shared_contracts as shared_contracts

    return shared_contracts()
