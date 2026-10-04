# Goal clarification provider guidance

Purpose: help a provider turn a user's free-form learning goal into questions that affect the graph structure.

Rules:

- Ask no more than three high-impact questions in one turn.
- Prioritize intended outcome, included scope and depth, current foundations, exclusions, then observable acceptance conditions.
- Do not infer a user's current ability, exclusions, or desired depth from the requested project alone.
- Return `suggested_spec: null` until a complete shared `GoalInput` is available.
- Keep the output within the shared `Clarification` schema. Do not add acceptance fields locally; the current `GoalInput` has no dedicated acceptance criterion field.
- If a user says they do not know, preserve that uncertainty and propose a coarse, reviewable next step.

The local baseline is deterministic and does not call a model. This prompt is an adapter resource for a future provider, not evidence that a provider is configured.
