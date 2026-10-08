import { useState } from "react";
import type {
  GoalDraft,
  GoalConversation,
} from "../../../../../packages/contracts/api/contracts";
import { draftFields, displayField } from "./goal-draft";
import {
  applyFieldProposals,
  proposalEvidence,
  proposalPath,
} from "./field-proposals";

export default function GoalFieldProposalReview({
  conversation,
  draft,
  disabled,
  onAdopt,
}: {
  conversation: GoalConversation;
  draft: GoalDraft;
  disabled: boolean;
  onAdopt: (draft: GoalDraft) => void;
}) {
  const proposals =
    conversation.turns.at(-1)?.clarification.field_proposals ?? [];
  const [chosen, setChosen] = useState<number[]>([]);
  if (!proposals.length) return null;
  const current = proposals.every(
    (p) =>
      p.base_conversation_version + 1 === conversation.conversation_version,
  );
  return (
    <section className="goal-suggestion-review" aria-label="字段提案审阅">
      <h3>本轮整理的字段</h3>
      {!current && <p>草稿已更新，旧提案仅供查看。继续交流可生成新提案。</p>}
      <fieldset disabled={disabled || !current}>
        {proposals.map((proposal, index) => {
          const path = proposalPath(proposal);
          if (!path) return null;
          const label = draftFields.find((f) => f.path === path)!.label;
          const evidence = proposalEvidence(conversation, proposal);
          const valid =
            proposal.status !== "explicit" ||
            (evidence.length > 0 && evidence.every(Boolean));
          return (
            <div className="goal-field-proposal" key={index}>
              <label className="goal-suggestion-item">
                <input
                  type="checkbox"
                  aria-label={"采纳字段：" + label}
                  disabled={!valid}
                  checked={chosen.includes(index)}
                  onChange={(e) =>
                    setChosen((previous) =>
                      e.target.checked
                        ? [...previous, index]
                        : previous.filter((i) => i !== index),
                    )
                  }
                />
                <span>
                  <strong>
                    {label} ·{" "}
                    {proposal.status === "explicit" ? "来自原句" : "模型建议"}
                  </strong>
                  <span>
                    {proposal.operation === "clear"
                      ? "清空此字段"
                      : `${proposal.operation === "add" ? "添加：" : proposal.operation === "remove" ? "移除：" : ""}${displayField(proposal.value, path)}`}
                  </span>
                </span>
              </label>
              {valid &&
                evidence.map(
                  (e, i) =>
                    e && (
                      <details key={i}>
                        <summary>第 {e.turn} 轮原句依据</summary>
                        <p>
                          {e.before}
                          <mark>{e.quote}</mark>
                          {e.after}
                        </p>
                      </details>
                    ),
                )}
              {!valid && <small>原句位置无法匹配，请手动核对草稿。</small>}
            </div>
          );
        })}
      </fieldset>
      <button
        className="secondary"
        disabled={disabled || !current || !chosen.length}
        onClick={() => {
          onAdopt(
            applyFieldProposals(
              draft,
              proposals.filter((_, i) => chosen.includes(i)),
            ),
          );
          setChosen([]);
        }}
      >
        采纳所选字段
      </button>
      <small>采纳后再保存草稿；尚未建立正式目标。</small>
    </section>
  );
}
