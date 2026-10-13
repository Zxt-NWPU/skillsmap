import type { PracticeReviewItem } from "../../../../../packages/contracts/api/contracts";
import "./agent-practice.css";

export default function PracticeReviewHint({item}: {item?: PracticeReviewItem}) {
  if (!item) return null;
  const date = new Date(item.due_at);
  const when = item.due ? "适合现在巩固" : `${date.toLocaleDateString("zh-CN", {month:"numeric",day:"numeric"})} 再练`;
  return <div className="practice-review-hint" role="note" aria-label="复习建议">
    <strong>{when}</strong><p>{item.reason}</p>
    <small>{item.coverage.join(" · ")}</small>
  </div>;
}
