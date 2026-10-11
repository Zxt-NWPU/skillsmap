# goal_understanding

2026-10-10：字段规则版本 `goal-field-proposals-rules-v1.0.3`。范围短语可从“范围包含……”分离出标题；后续明确排除会对唯一匹配的既有纳入项给出带双轮证据的 `remove` 提案，多个匹配仍待澄清。冻结案例文件保持不变。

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
skillsmap_algorithms.graph_generation.provider. The adapter keeps the legacy
`clarify(request)` method and adds `propose_fields(request)` with its own
`goal-field-proposals.md` prompt. Field suggestions use the same opt-in
transport, JSON parsing, redaction, timeout and call budget as graph requests.
They are allow-listed and remain `suggested`; the adapter rejects unknown
paths, current-level claims and empty inferred exclusion lists. Offline tests
use an injected transport and never call a model. Acceptance criteria have no
dedicated contract field and remain in purpose or boundary.notes; a contract
change is a main-owner decision.

## Multi-turn field proposals

`api.propose_goal_fields(request, provider=None)` accepts `base_conversation_version`, `draft_spec`, raw `turns[].message`, `current_message`, and `field_state`. It returns `GoalFieldProposalResult`: `clarification` has the legacy four fields plus optional `field_proposals`, and `field_state_updates` carries the cumulative statuses for A to merge into the conversation. The old `clarify_goal` entry point is unchanged.

Explicit proposals are set/clear/add/remove operations with exact evidence and a version binding. Model inference is `suggested`, has no user evidence, and cannot supply current_level. A cleared state prevents earlier turns from restoring a value. Same-turn conflicts ask a question. A later explicit exclusion can remove a uniquely matched earlier included topic; the remove proposal points to both the original inclusion and later correction. Ambiguous matches are not silently applied. Questions remain capped at three. This algorithm does not persist, confirm, certify skills, or emit learning events.

Evidence uses zero-based half-open Unicode code-point offsets into the raw turn message; the current message index is `len(turns)`. Browser code that uses UTF-16 offsets must translate indices before highlighting. The API owner checks the conversation version before persistence.

Persist `field_state_updates` with the turn result. Only merge proposal values into `draft_spec` after user adoption or editing. When an accepted suggestion or manual edit changes a saved field, set `source_turn_index` to the last raw turn already considered (including the current message index) so replay does not overwrite the saved value. For a clear, retain `cleared_through_turn_index` as a tombstone. A same-turn conflict emits `needs_clarification`; unknown fields stay `unknown`.

Field providers share `content/prompts/goal-field-proposals.md`. The provider receives redacted raw user turns, the accepted draft and saved field_state; suggestions remain advisory. The fields task performs one network attempt with timeout capped at eight seconds and bounded output, independent of graph retry settings. The algorithm wait remains bounded; an already-issued network call is not assumed revoked. API business persistence/adoption is still owned by A.

2026-10-09：完成条件声明识别允许“完成一个CSV整理脚本”“能够独立解释一个案例”等普通结果表达，无需特殊验收前缀，保留原文；泛泛意愿仍需补充。这是规则声明识别，不证明可行性、模型理解或实际学习结果。
