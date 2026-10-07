import { useState } from "react";
import type { GoalDraft } from "../../../../../packages/contracts/api/contracts";
import {
  adoptFields,
  displayField,
  draftChanges,
  fieldValue,
  type DraftPath,
} from "./goal-draft";

export default function GoalSuggestionReview({
  draft,
  proposed,
  disabled,
  onAdopt,
  title = "选择要采纳的建议",
}: {
  draft: GoalDraft;
  proposed: GoalDraft;
  disabled: boolean;
  onAdopt: (draft: GoalDraft) => void;
  title?: string;
}) {
  const [chosen, setChosen] = useState<DraftPath[]>([]);
  const changes = draftChanges(draft, proposed);
  const selected = chosen.filter((path) =>
    changes.some((change) => change.path === path),
  );
  if (!changes.length) return null;
  return (
    <section className="goal-suggestion-review" aria-label="逐项审阅目标建议">
      <h3>{title}</h3>
      <p>仅改动你勾选的字段，采纳后再保存草稿。</p>
      <fieldset disabled={disabled}>
        {changes.map(({ path, label }) => (
          <label key={path} className="goal-suggestion-item">
            <input
              type="checkbox"
              aria-label={"采纳建议：" + label}
              checked={selected.includes(path)}
              onChange={(e) =>
                setChosen((previous) =>
                  e.target.checked
                    ? [...previous, path]
                    : previous.filter((p) => p !== path),
                )
              }
            />
            <span>
              <strong>{label}</strong>
              <small>当前：{displayField(fieldValue(draft, path), path)}</small>
              <span>
                建议：{displayField(fieldValue(proposed, path), path)}
              </span>
            </span>
          </label>
        ))}
      </fieldset>
      <button
        className="secondary"
        disabled={disabled || !selected.length}
        onClick={() => {
          onAdopt(adoptFields(draft, proposed, selected));
          setChosen([]);
        }}
      >
        采纳所选建议
      </button>
    </section>
  );
}
