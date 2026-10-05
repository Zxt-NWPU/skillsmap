# goal_understanding

api.clarify_goal(request, provider=None) keeps the deterministic checks for
purpose, domain, included scope, depth, current foundations, exclusions,
acceptance and explanation preference. Without a provider, incomplete free text
returns at most three questions and no fabricated GoalInput.

An optional provider implements clarify(request) or is callable. It may propose
draft fields only with exact quotes from the current user message. Current
foundation claims preserve ability and negation; a bare topic mention cannot
establish mastery. Each quote is located back in the original message, where
the complete clause supplies negation and scope roles. A clipped quote cannot
remove an original "not" or "不". Because provider quotes contain no trusted
offset, all occurrences of a repeated quote must agree; conflicting occurrences
leave the field open for clarification. Repeated literal capability assertions
also must agree even if the provider selects a longer, unique quote from one
of the occurrences. Included and excluded topics must be
supported by matching scope-role evidence, including checks for explicit
opposite boundaries elsewhere in the message. A negated exclusion does not
establish an excluded topic. Empty exclusions also require an affirmative
"no exclusions" declaration in its original clause; a denial of that phrase
in either the message or structured notes keeps clarification open. The module
does not infer which topics should be excluded from such a denial.
Structured values already supplied by the user cannot be
overwritten. The assembled object must pass the shared GoalInput schema and
deterministic gap checks before suggested_spec is populated. ready_to_confirm
means the proposal is ready for user review; this module never confirms the
goal.

For the shared HTTP model adapter, see
skillsmap_algorithms.graph_generation.provider. It is opt-in and never calls a
model in offline tests. Acceptance criteria have no dedicated contract field
and remain in purpose or boundary.notes; a contract change is a main-owner
decision.
