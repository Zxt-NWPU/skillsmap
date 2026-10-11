"""Authored fixed-rule checks and rule-based diagnosis candidates.

The public Check objects intentionally omit the private answer and rubric.
Answers are compared against a small reviewed template bank; submitted code is
never executed by this module.
"""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import unicodedata
from typing import Any, Literal, Mapping, TypedDict


class AssessmentOutcome(TypedDict):
    check_id: str
    rubric_version: str
    result: Literal["passed", "failed", "inconclusive"]
    grading_mode: Literal["mock", "deterministic", "model_reviewed"]
    independence: Literal["unknown", "assisted", "independent"]
    coverage: list[str]


_CONFIG_PATH = Path(__file__).resolve().parents[4] / "algorithms" / "configs" / "assessment-frontend.json"
with _CONFIG_PATH.open(encoding="utf-8") as _stream:
    _CONFIG = json.load(_stream)
_CHECKS: dict[str, dict[str, Any]] = {item["check_id"]: item for item in _CONFIG["checks"]}
with _CONFIG_PATH.with_name("assessment-objective.json").open(encoding="utf-8") as _stream:
    _OBJECTIVE = json.load(_stream)
_OBJECTIVE_CHECKS = {item["check_id"]: item for item in _OBJECTIVE["checks"]}


def _public_check(template: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "check_id": template["check_id"],
        "scope": deepcopy(template["scope"]),
        "question": template["question"],
        "choices": list(template["choices"]),
        "rubric_version": template["rubric_version"],
        "status": "offered",
        "grading_mode": "deterministic",
    }


def get_public_checks(check_id: str | None = None) -> list[dict[str, Any]]:
    """Return contract-shaped checks, with no answer or private rubric fields."""
    if check_id is not None:
        template = _CHECKS.get(check_id) or _OBJECTIVE_CHECKS.get(check_id)
        return [_public_check(template)] if template else []
    return [_public_check(template) for template in _CONFIG["checks"]]


def get_practice_checks() -> list[dict[str, Any]]:
    """Return the authored objective and code-subset practice bank, without keys."""
    return [_public_check(template) for template in [*_OBJECTIVE["checks"], *_CONFIG["checks"]]]


def adapt_business_assessment_input(
    public_check: Mapping[str, Any],
    answer_request: Mapping[str, Any],
    *,
    server_observation: Mapping[str, Any] | None = None,
    private_rubric: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the internal grading context from contract input and server sidecars.

    ``answer_request`` is client supplied and is limited to its two contract
    fields. Help telemetry is accepted only through the separate
    ``server_observation`` parameter; similarly, rubrics are never copied from
    the answer request. The caller must pass an observation read from its
    server-side event/telemetry store, not values echoed by a browser.
    """
    raw_answer = answer_request.get("answer") if isinstance(answer_request, Mapping) else None
    help_used = answer_request.get("help_used") if isinstance(answer_request, Mapping) else None
    safe_answer = {"answer": raw_answer, "help_used": help_used}
    safe_observation: dict[str, bool] = {}
    if isinstance(server_observation, Mapping):
        for key in ("help_capture_complete", "help_seen", "isolated_check"):
            value = server_observation.get(key)
            if isinstance(value, bool):
                safe_observation[key] = value
    context: dict[str, Any] = {
        "check": deepcopy(dict(public_check)) if isinstance(public_check, Mapping) else {},
        "answer": safe_answer,
        "trusted_observation": safe_observation,
    }
    if isinstance(private_rubric, Mapping):
        context["private_rubric"] = deepcopy(dict(private_rubric))
    return context


def grade_business_answer(
    public_check: Mapping[str, Any],
    answer_request: Mapping[str, Any],
    *,
    server_observation: Mapping[str, Any] | None = None,
    private_rubric: Mapping[str, Any] | None = None,
) -> AssessmentOutcome:
    """Business adapter entry point; never derives trusted facts from the request."""
    return grade_answer(adapt_business_assessment_input(
        public_check,
        answer_request,
        server_observation=server_observation,
        private_rubric=private_rubric,
    ))


def _safe_coverage(check: Mapping[str, Any]) -> list[str]:
    scope = check.get("scope")
    if isinstance(scope, Mapping):
        coverage = scope.get("coverage")
        if isinstance(coverage, list):
            valid = [item for item in coverage if isinstance(item, str) and item.strip()]
            if valid:
                return list(dict.fromkeys(valid))
    return ["unknown scope"]


def _independence(answer: Mapping[str, Any], observation: Mapping[str, Any]) -> str:
    help_used = answer.get("help_used")
    if help_used in {"tutor", "external"} or observation.get("help_seen") is True:
        return "assisted"
    if help_used != "none_reported":
        return "unknown"
    if (
        observation.get("help_capture_complete") is True
        and observation.get("help_seen") is False
        and observation.get("isolated_check") is True
    ):
        return "independent"
    return "unknown"


Token = tuple[str, str]


def _normalise_answer(answer: str) -> str:
    """Remove an optional Markdown fence without flattening source lines."""
    value = answer.strip()
    if value.startswith("```") and value.endswith("```"):
        lines = value.splitlines()
        value = "\n".join(lines[1:-1])
    return value.strip()


def _lex_source(source: str, *, css: bool = False) -> list[Token] | None:
    """Tokenize the supported JS/CSS subset; discard comments, retain strings.

    This is deliberately a small lexer, not a JavaScript/CSS runtime. Unknown
    characters, malformed literals, template interpolation and unbalanced
    delimiters make the answer inconclusive rather than partially matching it.
    """
    tokens: list[Token] = []
    pairs = {"(": ")", "[": "]", "{": "}"}
    stack: list[str] = []
    i = 0
    multi_ops = ("===", "!==", "=>", "==", "!=", "<=", ">=", "&&", "||", "?.", "++", "--")
    punctuation = set(".(){}[];,:=!?+-*/%@#<>")

    while i < len(source):
        ch = source[i]
        if ch.isspace():
            i += 1
            continue
        if source.startswith("//", i):
            if css:
                return None  # CSS has block comments, not JavaScript line comments.
            newline = source.find("\n", i + 2)
            i = len(source) if newline < 0 else newline + 1
            continue
        if source.startswith("/*", i):
            end = source.find("*/", i + 2)
            if end < 0:
                return None
            i = end + 2
            continue
        if css and ch in {"@", "."} and i + 1 < len(source) and (source[i + 1].isalpha() or source[i + 1] in "_-"):
            prefix = ch
            i += 1
            start = i
            while i < len(source) and (source[i].isalnum() or source[i] in "_-"):
                i += 1
            tokens.append(("at_keyword" if prefix == "@" else "class_selector", source[start:i]))
            continue
        if ch in {'"', "'", "`"}:
            quote = ch
            i += 1
            value: list[str] = []
            while i < len(source) and source[i] != quote:
                current = source[i]
                if current in "\r\n" and quote != "`":
                    return None
                if current == "\\":
                    if i + 1 >= len(source):
                        return None
                    escaped = source[i + 1]
                    if escaped not in {"\\", "'", '"', "`"}:
                        return None
                    value.append(escaped)
                    i += 2
                    continue
                value.append(current)
                i += 1
            if i >= len(source):
                return None
            literal = "".join(value)
            if quote == "`" and "${" in literal:
                return None
            tokens.append(("string", literal))
            i += 1
            continue
        if ch.isalpha() or ch in "_$":
            start = i
            i += 1
            while i < len(source) and (source[i].isalnum() or source[i] in "_$-"):
                # Hyphens are retained for CSS identifiers such as max-width.
                i += 1
            kind = "identifier"
            if css and i < len(source) and source[i] == "(" and (not tokens or tokens[-1] != _p("@")):
                # CSS functions require '(' immediately after their name.
                kind = "function"
            tokens.append((kind, source[start:i]))
            continue
        if ch.isdigit():
            start = i
            i += 1
            while i < len(source) and (source[i].isdigit() or source[i] == "."):
                i += 1
            kind = "number"
            if css and i < len(source) and (source[i].isalpha() or source[i] in "_-"):
                # Keep dimensions as one token. '12 px' and '12/**/px' are
                # a number plus an identifier, and cannot become '12px'.
                kind = "dimension"
                while i < len(source) and (source[i].isalnum() or source[i] in "_-"):
                    i += 1
            tokens.append((kind, source[start:i]))
            continue
        operator = next((op for op in multi_ops if source.startswith(op, i)), None)
        if operator is not None:
            tokens.append(("punct", operator))
            i += len(operator)
            continue
        if ch not in punctuation:
            return None
        tokens.append(("punct", ch))
        if ch in pairs:
            stack.append(pairs[ch])
        elif ch in pairs.values():
            if not stack or stack.pop() != ch:
                return None
        i += 1
    return None if stack else tokens


def _p(value: str) -> Token:
    return ("punct", value)


def _i(value: str) -> Token:
    return ("identifier", value)


def _s(value: str) -> Token:
    return ("string", value)


def _n(value: str) -> Token:
    return ("number", value)


def _without_one_semicolon(tokens: list[Token]) -> list[Token]:
    return tokens[:-1] if tokens and tokens[-1] == _p(";") else tokens


def _find_close(tokens: list[Token], start: int) -> int | None:
    opening = tokens[start] if 0 <= start < len(tokens) else None
    closing = {_p("("): _p(")"), _p("{"): _p("}"), _p("["): _p("]")}.get(opening)
    if closing is None:
        return None
    depth = 0
    for index in range(start, len(tokens)):
        if tokens[index] == opening:
            depth += 1
        elif tokens[index] == closing:
            depth -= 1
            if depth == 0:
                return index
    return None


def _split_top_level(tokens: list[Token], separator: Token) -> list[list[Token]]:
    groups: list[list[Token]] = []
    start = 0
    stack: list[Token] = []
    closers = {_p(")"): _p("("), _p("]"): _p("["), _p("}"): _p("{")}
    openers = set(closers.values())
    for index, token in enumerate(tokens):
        if token in openers:
            stack.append(token)
        elif token in closers:
            if not stack or stack.pop() != closers[token]:
                return []
        elif token == separator and not stack:
            groups.append(tokens[start:index])
            start = index + 1
    if stack:
        return []
    groups.append(tokens[start:])
    return groups


def _parse_dom_lookup(tokens: list[Token], criterion: Mapping[str, Any]) -> bool | None:
    body = _without_one_semicolon(tokens)
    variable = criterion.get("variable")
    if len(body) != 9 or body[0] not in {_i("const"), _i("let"), _i("var")} or body[2] != _p("="):
        return None
    if body[3:5] != [_i("document"), _p(".")] or body[6] != _p("(") or body[-1] != _p(")"):
        return None
    if body[1][0] != "identifier" or body[5][0] != "identifier":
        return None
    argument = body[7:-1]
    if len(argument) != 1 or argument[0][0] != "string":
        return None
    forms = criterion.get("forms")
    if not isinstance(forms, list) or not forms:
        return None
    actual = {"method": body[5][1], "argument": argument[0][1]}
    recognized_method = actual["method"] in {item.get("method") for item in forms if isinstance(item, Mapping)}
    if not recognized_method:
        return None
    return body[1][1] == variable and actual in forms


def _parse_click_binding(tokens: list[Token], criterion: Mapping[str, Any]) -> bool | None:
    body = _without_one_semicolon(tokens)
    receiver = criterion.get("receiver")
    handler = criterion.get("handler")
    if len(body) >= 7 and body[0][0] == "identifier" and body[1:4] == [_p("."), _i("addEventListener"), _p("(")]:
        close = _find_close(body, 3)
        if close != len(body) - 1:
            return None
        arguments = _split_top_level(body[4:close], _p(","))
        if len(arguments) != 2 or len(arguments[0]) != 1:
            return None
        if arguments[0][0][0] != "string":
            return None
        callback = arguments[1]
        if len(callback) == 1 and callback[0][0] == "identifier":
            correct_handler = callback[0][1] == handler
        elif len(callback) == 3 and callback[0][0] == "identifier" and callback[1:] == [_p("("), _p(")")]:
            # A call expression runs immediately; it is a recognized mistake.
            correct_handler = False
        else:
            return None
        return body[0][1] == receiver and arguments[0][0][1] == "click" and correct_handler

    if len(body) >= 5 and body[0][0] == "identifier" and body[1:4] == [_p("."), _i("onclick"), _p("=")]:
        if len(body) == 5 and body[4][0] == "identifier":
            return body[0][1] == receiver and body[4][1] == handler
        if len(body) == 7 and body[4][0] == "identifier" and body[5:] == [_p("("), _p(")")]:
            return False
    return None


def _parse_simple_method(tokens: list[Token], allowed_methods: set[str], expected_receivers: set[str]) -> bool | None:
    body = _without_one_semicolon(tokens)
    if len(body) != 5 or body[0][0] != "identifier" or body[1] != _p("."):
        return None
    if body[2][0] != "identifier" or body[3] != _p("(") or body[4] != _p(")"):
        return None
    method, receiver = body[2][1], body[0][1]
    if method not in allowed_methods:
        return None
    return receiver in expected_receivers and method == "preventDefault"


def _parse_if_return(tokens: list[Token]) -> list[Token] | None:
    body = tokens
    if len(body) < 5 or body[0] != _i("if") or body[1] != _p("("):
        return None
    condition_end = _find_close(body, 1)
    if condition_end is None:
        return None
    condition = body[2:condition_end]
    consequent = body[condition_end + 1:]
    if consequent and consequent[0] == _p("{"):
        close = _find_close(consequent, 0)
        if close != len(consequent) - 1:
            return None
        consequent = consequent[1:-1]
    if consequent not in ([_i("return")], [_i("return"), _p(";")]):
        return None
    return condition


def _score_null_guard(tokens: list[Token]) -> bool | None:
    body = _without_one_semicolon(tokens)
    condition = _parse_if_return(body)
    if condition is None:
        return None
    if condition == [_p("!"), _i("input")]:
        return True
    if condition == [_i("input")]:
        return False
    if len(condition) == 3:
        left, operator, right = condition
        if left == _i("input") and right == _i("null") and operator in {_p("=="), _p("==="), _p("!="), _p("!==")}:
            return operator in {_p("=="), _p("===")}
        if left == _i("null") and right == _i("input") and operator in {_p("=="), _p("==="), _p("!="), _p("!==")}:
            return operator in {_p("=="), _p("===")}
    return None


def _score_empty_expression(tokens: list[Token]) -> bool | None:
    body = _without_one_semicolon(tokens)
    if len(body) >= 2 and body[0] == _p("(") and _find_close(body, 0) == len(body) - 1:
        body = body[1:-1]
    trimmed = [_i("input"), _p("."), _i("value"), _p("."), _i("trim"), _p("("), _p(")")]
    untrimmed = [_i("input"), _p("."), _i("value")]
    if body and body[0] == _p("!"):
        candidate = body[1:]
        if candidate == trimmed:
            return True
        if candidate == untrimmed:
            return False
        return None
    if len(body) == len(trimmed) + 2 and body[:len(trimmed)] == trimmed and body[len(trimmed)] in {_p("=="), _p("===")} and body[-1] == _s(""):
        return True
    if len(body) == len(trimmed) + 2 and body[0] == _s("") and body[1] in {_p("=="), _p("===")} and body[2:] == trimmed:
        return True
    if len(body) == len(untrimmed) + 2 and body[:len(untrimmed)] == untrimmed and body[len(untrimmed)] in {_p("=="), _p("===")} and body[-1] == _s(""):
        return False
    if len(body) == len(trimmed) + 4 and body[:len(trimmed) + 2] == trimmed + [_p("."), _i("length")] and body[-2] in {_p("=="), _p("===")} and body[-1] == _n("0"):
        return True
    return None


def _css_single_declaration(tokens: list[Token]) -> tuple[str, list[Token]] | None:
    pieces = _split_top_level(tokens, _p(";"))
    if not pieces:
        return None
    if pieces[-1] == []:
        pieces.pop()
    if len(pieces) != 1 or len(pieces[0]) < 3:
        return None
    declaration = pieces[0]
    if declaration[0][0] != "identifier" or declaration[1] != _p(":"):
        return None
    return declaration[0][1].lower(), declaration[2:]


def _css_value_text(value: list[Token]) -> str | None:
    if len(value) == 1 and value[0][0] in {"identifier", "number", "dimension"}:
        return value[0][1].lower()
    return None


def _score_css_declaration(tokens: list[Token], property_names: set[str], accepted_values: set[str]) -> bool | None:
    declaration = _css_single_declaration(tokens)
    if declaration is None:
        return None
    prop, value = declaration
    if prop not in property_names:
        known_wrong_properties = {"padding", "margin", "display", "grid-gap", "gap"}
        return False if prop in known_wrong_properties else None
    value_text = _css_value_text(value)
    if value_text is None:
        return None
    return value_text in accepted_values


def _score_flex_center(tokens: list[Token]) -> bool | None:
    pieces = _split_top_level(tokens, _p(";"))
    if not pieces:
        return None
    declarations: dict[str, str] = {}
    for piece in pieces:
        if not piece:
            continue
        if len(piece) != 3 or piece[0][0] != "identifier" or piece[1] != _p(":") or piece[2][0] != "identifier":
            return None
        prop, value = piece[0][1].lower(), piece[2][1].lower()
        if prop in declarations:
            return None
        declarations[prop] = value
    if not declarations or any(key not in {"justify-content", "align-items"} for key in declarations):
        return None
    if len(declarations) < 2:
        return False
    return declarations.get("justify-content") == "center" and declarations.get("align-items") == "center"


def _grid_tracks(value: list[Token]) -> list[str] | None:
    """Parse simple grid tracks and the repeat(count, size) form only."""
    if len(value) == 6 and value[0][0] == "function" and value[0][1].lower() == "repeat" and value[1] == _p("(") and value[3] == _p(",") and value[-1] == _p(")"):
        count_token, size = value[2], value[4]
        if count_token[0] != "number" or not count_token[1].isdigit():
            return None
        count = int(count_token[1])
        if count < 1 or count > 100 or size[0] != "dimension":
            return None
        return [size[1].lower()] * count

    tracks: list[str] = []
    index = 0
    keywords = {"auto", "min-content", "max-content"}
    while index < len(value):
        token = value[index]
        if token[0] == "identifier" and token[1].lower() in keywords:
            tracks.append(token[1].lower())
            index += 1
            continue
        if token[0] == "dimension":
            tracks.append(token[1].lower())
            index += 1
            continue
        return None
    return tracks or None


def _score_grid_columns(tokens: list[Token]) -> bool | None:
    declaration = _css_single_declaration(tokens)
    if declaration is None:
        return None
    prop, value = declaration
    if prop != "grid-template-columns":
        return False if prop in {"grid-template-rows", "grid-auto-columns", "grid-auto-flow"} else None
    tracks = _grid_tracks(value)
    return None if tracks is None else tracks == ["1fr", "1fr"]


def _parse_prevent_default_statement(tokens: list[Token], expected_parameter: str | None = None) -> bool | None:
    body = _without_one_semicolon(tokens)
    if len(body) != 5 or body[0][0] != "identifier" or body[1] != _p(".") or body[3:] != [_p("("), _p(")")]:
        return None
    method = body[2][1] if body[2][0] == "identifier" else ""
    if method not in {"preventDefault", "stopPropagation"}:
        return None
    receiver_ok = body[0][1] in {"event", "e", expected_parameter}
    return receiver_ok and method == "preventDefault"


def _parse_listener_call(tokens: list[Token], expected_receiver: str, expected_event: str) -> tuple[bool, list[Token] | None] | None:
    body = _without_one_semicolon(tokens)
    if len(body) < 8 or body[0][0] != "identifier" or body[1:4] != [_p("."), _i("addEventListener"), _p("(")]:
        return None
    close = _find_close(body, 3)
    if close != len(body) - 1:
        return None
    arguments = _split_top_level(body[4:close], _p(","))
    if len(arguments) != 2 or len(arguments[0]) != 1 or arguments[0][0][0] != "string":
        return None
    callback = arguments[1]
    receiver_event_correct = body[0][1] == expected_receiver and arguments[0][0][1] == expected_event
    if len(callback) == 1 and callback[0][0] == "identifier":
        return (receiver_event_correct, None)
    # Controlled inline callback: (event) => { supported statements }
    if len(callback) < 6 or callback[:1] != [_p("(")] or callback[1][0] != "identifier" or callback[2:5] != [_p(")"), _p("=>"), _p("{")]:
        return None
    block_close = _find_close(callback, 4)
    if block_close != len(callback) - 1:
        return None
    parameter = callback[1][1]
    body_tokens = callback[5:block_close]
    statements = _split_top_level(body_tokens, _p(";"))
    if not statements or any(not statement for statement in statements[:-1]):
        return None
    if statements and not statements[-1]:
        statements.pop()
    facts = {"prevent_default": False, "empty_guard": False}
    for statement in statements:
        prevention = _parse_prevent_default_statement(statement, parameter)
        if prevention is not None:
            if prevention is False:
                return (False, None)
            if facts["prevent_default"]:
                return None
            facts["prevent_default"] = True
            continue
        condition = _parse_if_return(statement)
        if condition is not None:
            guard = _score_empty_expression(condition)
            if guard is not True or facts["empty_guard"]:
                return (False, None) if guard is False else None
            facts["empty_guard"] = True
            continue
        return None
    # Return a tiny fact vector for the compound-check analyzers.
    return (receiver_event_correct, [facts["prevent_default"], facts["empty_guard"]])


def _analyze_submit_answer(tokens: list[Token]) -> dict[str, bool] | None:
    registration = _parse_listener_call(tokens, "form", "submit")
    if registration is not None:
        binding, facts = registration
        if facts is None:
            return {"bind-submit-event": binding, "prevent-default-submit": None, "reject-empty-trimmed-value": None}
        return {
            "bind-submit-event": binding,
            "prevent-default-submit": facts[0],
            "reject-empty-trimmed-value": facts[1],
        }
    prevent = _parse_prevent_default_statement(tokens)
    if prevent is not None:
        return {"bind-submit-event": False, "prevent-default-submit": prevent, "reject-empty-trimmed-value": False}
    guard = _parse_if_return(tokens)
    if guard is not None:
        scored = _score_empty_expression(guard)
        if scored is not None:
            return {"bind-submit-event": False, "prevent-default-submit": False, "reject-empty-trimmed-value": scored}
    return None


def _score_media_query(tokens: list[Token]) -> bool | None:
    body = tokens
    # Parse one complete @media block; nothing before or after it is accepted.
    if len(body) < 13 or body[0][0] != "at_keyword" or body[0][1].lower() != "media" or body[1] != _p("("):
        return None
    condition_close = _find_close(body, 1)
    if condition_close is None or condition_close + 1 >= len(body) or body[condition_close + 1] != _p("{"):
        return None
    media_condition = body[2:condition_close]
    outer_close = _find_close(body, condition_close + 1)
    if outer_close != len(body) - 1:
        return None
    inner = body[condition_close + 2:outer_close]
    if len(inner) < 6 or inner[:2] != [("class_selector", "layout"), _p("{")]:
        return None
    inner_close = _find_close(inner, 1)
    if inner_close != len(inner) - 1:
        return None
    declaration = _css_single_declaration(inner[2:inner_close])
    known_condition = (
        len(media_condition) == 3
        and media_condition[0][0] == "identifier"
        and media_condition[0][1].lower() in {"max-width", "min-width"}
        and media_condition[1] == _p(":")
        and media_condition[2][0] == "dimension"
        and media_condition[2][1].lower() == "600px"
    )
    if not known_condition or declaration is None or declaration[0] != "grid-template-columns":
        return None
    is_max = media_condition[0][1].lower() == "max-width"
    tracks = _grid_tracks(declaration[1])
    if tracks is None:
        return None
    return is_max and tracks == ["1fr"]


def _evaluate_criterion(tokens: list[Token], criterion: Mapping[str, Any]) -> bool | None:
    grammar = criterion.get("grammar")
    if grammar == "js_dom_lookup":
        return _parse_dom_lookup(tokens, criterion)
    if grammar == "js_click_binding":
        return _parse_click_binding(tokens, criterion)
    if grammar == "js_prevent_default":
        return _parse_simple_method(tokens, {"preventDefault", "stopPropagation"}, {"event", "e"})
    if grammar == "js_null_guard":
        return _score_null_guard(tokens)
    if grammar == "js_empty_value":
        return _score_empty_expression(tokens)
    if grammar.startswith("js_submit_"):
        analysis = _analyze_submit_answer(tokens)
        return analysis.get(criterion.get("coverage")) if analysis is not None else None
    if grammar == "css_declaration":
        prop = criterion.get("property")
        props = criterion.get("properties", [prop])
        values = criterion.get("accepted_values")
        if not isinstance(props, list) or not props or any(not isinstance(item, str) for item in props) or not isinstance(values, list):
            return None
        return _score_css_declaration(tokens, set(props), {value for value in values if isinstance(value, str)})
    if grammar == "css_flex_center":
        return _score_flex_center(tokens)
    if grammar == "css_grid_columns":
        return _score_grid_columns(tokens)
    if grammar == "css_media_query":
        return _score_media_query(tokens)
    return None


def _criteria_results(answer: str, rubric: Mapping[str, Any]) -> list[bool | None] | None:
    criteria = rubric.get("criteria")
    if not isinstance(criteria, list) or not criteria:
        return None
    if any(
        not isinstance(criterion, Mapping)
        or not isinstance(criterion.get("coverage"), str)
        or not criterion.get("coverage", "").strip()
        or not isinstance(criterion.get("grammar"), str)
        for criterion in criteria
    ):
        return None
    if all(criterion["grammar"] in {"exact_choice", "decimal_number"} for criterion in criteria):
        normalized = unicodedata.normalize("NFKC", answer).strip()
        results = []
        for criterion in criteria:
            if criterion["grammar"] == "exact_choice":
                if normalized not in rubric.get("choices", []):
                    return None
                results.append(normalized in criterion["accepted_answers"])
            else:
                if len(normalized) > 100 or not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,3})?", normalized):
                    return None
                try:
                    number = Decimal(normalized)
                    if not number.is_finite():
                        return None
                    results.append(number == Decimal(criterion["expected"]))
                except InvalidOperation:
                    return None
        return results
    tokens = _lex_source(answer, css=all(criterion["grammar"].startswith("css_") for criterion in criteria))
    if not tokens:
        return None
    return [_evaluate_criterion(tokens, criterion) for criterion in criteria]


def _inconclusive_outcome(
    check: Mapping[str, Any], answer: Mapping[str, Any], observation: Mapping[str, Any], rubric_version: str | None = None
) -> AssessmentOutcome:
    raw_id = check.get("check_id")
    grading_mode = check.get("grading_mode")
    if grading_mode not in {"mock", "deterministic", "model_reviewed"}:
        grading_mode = "deterministic"
    return {
        "check_id": raw_id if isinstance(raw_id, str) and raw_id else "unknown-check",
        "rubric_version": rubric_version or (check.get("rubric_version") if isinstance(check.get("rubric_version"), str) else "unknown"),
        "result": "inconclusive",
        "grading_mode": grading_mode,
        "independence": _independence(answer, observation),
        "coverage": _safe_coverage(check),
    }


def grade_answer(context: Mapping[str, Any]) -> AssessmentOutcome:
    """Grade one answer and return exactly the fields in AssessmentOutcome.

    ``context`` contains the public ``check``, an ``answer`` shaped like
    AnswerRequest, optional server-only ``private_rubric``, and optional
    ``trusted_observation``. ``help_used=none_reported`` is only a user report;
    independence remains unknown unless complete trusted telemetry confirms
    no help and an isolated check. ``passed`` means only that this answer
    matched this check's authored coverage at its exact scope/depth/context and
    rubric version; it is not a claim that the learner masters the surrounding
    skill or any untested part of a broader node.
    """
    if not isinstance(context, Mapping):
        return _inconclusive_outcome({}, {}, {})
    check = context.get("check") if isinstance(context.get("check"), Mapping) else {}
    answer = context.get("answer") if isinstance(context.get("answer"), Mapping) else {}
    observation = context.get("trusted_observation") if isinstance(context.get("trusted_observation"), Mapping) else {}
    check_id = check.get("check_id")
    template = (_CHECKS.get(check_id) or _OBJECTIVE_CHECKS.get(check_id)) if isinstance(check_id, str) else None
    if template is None:
        return _inconclusive_outcome(check, answer, observation)

    public_version = check.get("rubric_version")
    expected_version = template["rubric_version"]
    expected_public = _public_check(template)
    trusted_check = dict(check)
    trusted_check["scope"] = expected_public["scope"]
    private_rubric = context.get("private_rubric")
    rubric: Mapping[str, Any] = private_rubric if isinstance(private_rubric, Mapping) else template
    rubric_check_id = rubric.get("check_id", check_id)
    rubric_version = rubric.get("rubric_version")
    if (
        check.get("status") != "offered"
        or public_version != expected_version
        or check.get("scope") != expected_public["scope"]
        or check.get("question") != expected_public["question"]
        or check.get("choices") != expected_public["choices"]
        or rubric_check_id != check_id
        or rubric_version != expected_version
        or rubric.get("criteria") != template.get("criteria")
    ):
        return _inconclusive_outcome(trusted_check, answer, observation, public_version if isinstance(public_version, str) else expected_version)

    if check.get("grading_mode") == "mock":
        return {
            "check_id": check_id,
            "rubric_version": expected_version,
            "result": "inconclusive",
            "grading_mode": "mock",
            "independence": _independence(answer, observation),
            "coverage": _safe_coverage(check),
        }
    if check.get("grading_mode") not in {"deterministic", None}:
        return _inconclusive_outcome(trusted_check, answer, observation, expected_version)

    raw_answer = answer.get("answer")
    if not isinstance(raw_answer, str) or not raw_answer.strip() or answer.get("help_used") not in {"none_reported", "tutor", "external", "unknown"}:
        return _inconclusive_outcome(trusted_check, answer, observation, expected_version)
    results = _criteria_results(_normalise_answer(raw_answer), rubric)
    if results is None:
        return _inconclusive_outcome(trusted_check, answer, observation, expected_version)
    if all(result is True for result in results):
        result: Literal["passed", "failed", "inconclusive"] = "passed"
    elif all(result is False for result in results):
        result = "failed"
    else:
        # The public contract has no criterion-level outcome field. A partial
        # compound answer is inconclusive rather than a failure of every skill.
        result = "inconclusive"
    return {
        "check_id": check_id,
        "rubric_version": expected_version,
        "result": result,
        "grading_mode": "deterministic",
        "independence": _independence(answer, observation),
        "coverage": _safe_coverage(check),
    }


def propose_checks(context: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return rule-backed diagnostic candidates; route planning stays elsewhere."""
    if not isinstance(context, Mapping):
        return []
    issue_id = context.get("issue_id")
    definitions = _CONFIG.get("diagnostic_sets", {}).get(issue_id)
    if not isinstance(definitions, list):
        return []
    requested_causes = context.get("possible_causes")
    cause_filter = {item for item in requested_causes if isinstance(item, str)} if isinstance(requested_causes, list) else None
    goals = context.get("goal_ids", [])
    goal_ids = [item for item in goals if isinstance(item, str)] if isinstance(goals, list) else []
    evidence_refs = context.get("evidence_refs", [])
    refs = [item for item in evidence_refs if isinstance(item, str)] if isinstance(evidence_refs, list) else []

    candidates: list[dict[str, Any]] = []
    for definition in definitions:
        if cause_filter is not None and definition["cause"] not in cause_filter:
            continue
        check = _CHECKS.get(definition["check_id"])
        if check is None:
            continue
        candidates.append({
            "candidate_id": f"diagnosis:{issue_id}:{definition['check_id']}",
            "check_id": definition["check_id"],
            "coverage": list(check["scope"]["coverage"]),
            "distinguishes_causes": [definition["cause"]],
            "related_goal_ids": goal_ids,
            "expected_burden": {"level": "low" if definition["minutes"] <= 1 else "medium", "minutes": definition["minutes"]},
            "basis": {
                "issue_id": issue_id,
                "evidence_refs": refs,
                "rule_version": _CONFIG["config_version"],
                "rationale": definition["rationale"],
            },
            "candidate_version": _CONFIG["config_version"],
        })
    return candidates
