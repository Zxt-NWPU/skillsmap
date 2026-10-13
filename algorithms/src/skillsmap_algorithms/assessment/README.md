# assessment

`review.review_plan(feedback, now=...)` computes `bound-feedback-spacing-v2`
over server-authorized current-scope Agent feedback. Regrades replace the same
question, distinct UTC days extend the interval (1/3/7 days), mistakes reset it,
and assistance/uncertain feedback prompt clarification. The latest complete grading
batch replaces an older grade for the same question. Item feedback retains the
original item and coverage; a correct item cannot erase a weak item sharing that
coverage. Legacy aggregate feedback remains readable. Separate coverage groups
cannot erase one another. Each node exposes its most urgent range; all outputs
remain unverified. The method is a heuristic, with no calibrated recall probability
or measured learning benefit. The API handles owner/version/scope filtering.
Frozen policy comparison: `python algorithms/evaluation/run_review_benchmark.py`.

Fixed-rule frontend checks, schema-shaped `AssessmentOutcome` values and
rule-backed diagnostic candidates for REQ-011 and REQ-012. Check definitions
and private scoring patterns live in `algorithms/configs/assessment-frontend.json`.

## Entry points

```python
from skillsmap_algorithms.assessment import get_public_checks, grade_business_answer, propose_checks

public_checks = get_public_checks()  # answer keys and rubrics are stripped
outcome = grade_business_answer(check, answer_request,
                                server_observation=trusted_server_observation)
candidates = propose_checks({"issue_id": "button-no-response", "goal_ids": ["goal-1"]})
```

`grade_answer` returns exactly the fields defined by `AssessmentOutcome`. A
partial compound response is `inconclusive`; the current contract has no
criterion-level result field. `help_used=none_reported` is not trusted telemetry.
Code submissions are parsed with a controlled JS/CSS grammar and never executed.
CSS dimensions, function names, at-keywords and class selectors retain token
boundaries: `12 px`, `f lex`, `repeat (2, 1fr)` and `@ media` cannot be joined
into valid code. Unsupported syntax stays inconclusive rather than verified.

`propose_checks` is an internal candidate generator. It does not decide whether
to invite a check or add one to a learning route. See
[`能力记忆与检查算法交接.md`](../../../../docs/算法设计/能力记忆与检查算法交接.md).

The business adapter copies only the formal `AnswerRequest` fields. Browser
fields cannot supply trusted observations; help telemetry and private rubrics
must come through separate server-side arguments. `help_used=none_reported`
alone leaves independence unknown.

`get_practice_checks()` exposes 16 authored practice templates: the original 12 code-subset checks and four objective questions in `assessment-objective.json`. The legacy default `get_public_checks()` still returns 12; explicit IDs can retrieve objective templates. Exact-choice and finite decimal comparison are deterministic; executable or unsupported text stays inconclusive. Private criteria remain server-side. Ordinary practice is persisted separately by the API, without claiming independent mastery.
