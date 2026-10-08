# content/prompts

This directory contains the versioned prompt resources used by the opt-in
member B JSON provider:

- goal-clarification.md: evidence-anchored goal draft, ability-polarity and
  included/excluded scope checks, and short clarification.
- goal-field-proposals.md: partial multi-turn advisory fields and questions;
  no invented learner ability, user confirmation, or source evidence.
- graph-generation.md: structured three-relation graph candidate generation.
- graph-revision.md: structured local patch proposals and source boundaries.

The model is a candidate proposer. Prompt text does not provide independent
source review, user confirmation, or expert labels. The provider reports the
SHA-256 prompt fingerprints in its runtime metadata and the offline benchmark
report.

goal-field-proposals.md约束部分字段、原句码点与版本；建议不是用户能力证明，单轮文本/无搜索，不允许伪造依据。
