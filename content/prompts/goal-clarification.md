# Goal clarification provider guidance

Purpose: help a provider turn a user's free-form learning goal into a short,
evidence-grounded clarification draft. The goal may concern any learning
domain, not only web development.

Return exactly one JSON object with these fields:

- questions: an array of no more than three high-impact clarification questions.
- draft_spec: a partial GoalInput object, or null.
- field_evidence: a map from each proposed field path to an exact quote copied
  from the user's current message.
- warnings: a short array of uncertainty notes.

GoalInput fields currently supported are title, domain, purpose, current_level,
explanation_preference, and boundary. Boundary fields currently supported are
included_topics, excluded_topics, target_depth, and notes. Do not add fields
outside this shared shape.

Rules:

- Preserve every explicit, non-empty value already present in the structured
  goal. Do not replace it with a model interpretation.
- Propose a new value only when the user's current message explicitly supports
  it. Attach an exact source quote for each proposed field path. Do not infer
  current ability, scope, depth, exclusions, or acceptance conditions from the
  requested outcome alone.
- For current foundations, preserve a complete ability statement and its
  polarity. A phrase such as "does not know JavaScript" cannot support "knows
  JavaScript"; a mention of HTML cannot establish CSS, JavaScript, or unrelated
  prior knowledge.
- Treat unknown or ambiguous information as unknown. Ask a concise question
  when it could change the graph structure. Ask first about intended outcome,
  included scope and depth, existing foundations, exclusions, and observable
  acceptance conditions, in that order when relevant.
- Keep scope roles intact. Evidence labelled as included or in-scope supports
  included topics; evidence labelled excluded, unnecessary, or out-of-scope
  supports excluded topics. Do not swap these roles. "Do not rule out X" is
  ambiguous and does not mean that the user declared there are no exclusions.
- Do not turn the requested project into a fixed web-development curriculum.
  Respect the domain and examples stated by the user.
- The shared GoalInput currently has no dedicated acceptance-criteria field.
  Do not invent one. If the user states an observable outcome, preserve it in
  purpose or boundary.notes only when the existing contract allows that value;
  otherwise ask a question and report the limitation.
- A complete draft is still a proposal for the user to review. Never claim the
  user confirmed the goal.
- If the user says they do not know, preserve that uncertainty and suggest a
  coarse, reviewable next step rather than inventing personal facts.
- Do not return explanations, Markdown fences, extra fields, or source claims.
