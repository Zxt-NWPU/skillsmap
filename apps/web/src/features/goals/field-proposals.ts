import type {
  GoalDraft,
  GoalFieldProposal,
  GoalConversation,
} from "../../../../../packages/contracts/api/contracts";
import { draftFields, fieldValue, type DraftPath } from "./goal-draft";

export function proposalPath(value: GoalFieldProposal): DraftPath | null {
  const path = value.field_path.slice(5);
  return draftFields.some((f) => f.path === path) ? (path as DraftPath) : null;
}
export function proposalEvidence(
  conversation: GoalConversation,
  proposal: GoalFieldProposal,
) {
  return proposal.evidence.map((e) => {
    const message = conversation.turns[e.turn_index]?.message;
    if (typeof message !== "string") return null;
    const points = Array.from(message);
    if (
      e.offset_unit !== "unicode_code_point" ||
      e.start < 0 ||
      e.end <= e.start ||
      e.end > points.length ||
      points.slice(e.start, e.end).join("") !== e.quote
    )
      return null;
    return {
      before: points.slice(0, e.start).join(""),
      quote: e.quote,
      after: points.slice(e.end).join(""),
      turn: e.turn_index + 1,
    };
  });
}
export function applyFieldProposals(
  draft: GoalDraft,
  proposals: GoalFieldProposal[],
): GoalDraft {
  const next = structuredClone(draft);
  for (const proposal of proposals) {
    const path = proposalPath(proposal);
    if (!path) throw new Error("未知目标字段");
    const current = fieldValue(next, path);
    let value = proposal.value;
    if (proposal.operation === "clear")
      value =
        path === "boundary.target_depth"
          ? "unspecified"
          : path.endsWith("_topics")
            ? []
            : "";
    if (proposal.operation === "add" || proposal.operation === "remove") {
      if (!Array.isArray(value)) throw new Error("数组提案格式不正确");
      const existing = Array.isArray(current) ? current : [];
      value =
        proposal.operation === "add"
          ? [...new Set([...existing, ...value])]
          : existing.filter((v) => !(value as string[]).includes(v));
    }
    if (value === undefined) throw new Error("目标字段提案缺少值");
    if (path.startsWith("boundary."))
      next.boundary = { ...next.boundary, [path.slice(9)]: value };
    else Object.assign(next, { [path]: value });
  }
  return next;
}
