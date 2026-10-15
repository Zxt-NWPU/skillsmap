import type {
  AgentAction,
  GraphPatch,
} from "../../../../../packages/contracts/api/contracts";
import { GitBranch, Check, ChevronDown } from "lucide-react";

/** Read-only account outcomes, never an approval or another model request. */
export default function RoundChanges({
  action,
  patch,
}: {
  action: AgentAction;
  patch?: GraphPatch;
}) {
  const replan = action.data.local_replan as { reason?: string } | undefined;
  if (action.status !== "completed") return null;
  if (Array.isArray(action.data.memories) && action.data.memories.length) return (
    <details className="agent-round-changes agent-action-card"><summary><Check size={15}/><strong>本轮变更</strong><small>记住 {action.data.memories.length} 条信息</small><ChevronDown size={13}/></summary>
      {(action.data.memories as {memory_id:string;content:string}[]).map(item => <p key={item.memory_id}>{item.content}</p>)}
      {replan?.reason && <p>{replan.reason}</p>}
      {Boolean(action.data.learning_plan) && <p>学习安排已更新。</p>}
      {patch && <p>地图已更新：{(action.data.round_operations as GraphPatch["operations"] | undefined ?? patch.operations).filter(op => op.op === "add_node").length} 个新增节点，{(action.data.round_operations as GraphPatch["operations"] | undefined ?? patch.operations).filter(op => op.op === "add_edge" || op.op === "remove_edge").length} 项关系调整。</p>}
    </details>
  );
  if (!patch && action.data.ability_observations && !action.data.learning_plan && !action.data.practice && action.kind !== "learning_report") return (
    <details className="agent-round-changes agent-action-card"><summary><Check size={15}/><strong>本轮变更</strong><small>更新能力记录</small><ChevronDown size={13}/></summary>
      {(action.data.ability_observations as {quote:string}[]).map((item,i)=><p key={i}>{item.quote}</p>)}
    </details>
  );
  if (!patch && (action.data.learning_plan || action.data.practice)) {
    const practice = action.data.practice as { stage?: string; activity?: string } | undefined;
    return (
      <details className="agent-round-changes agent-action-card">
        <summary>
          <Check size={15} />
          <strong>本轮变更</strong>
          <small>
            {practice
              ? practice.activity === "project" ? practice.stage === "question" ? "新增项目任务" : "保存作品反馈" : practice.stage === "question"
                ? "新增练习"
                : "保存练习反馈"
              : "更新学习安排"}
          </small>
          <ChevronDown size={13} className="agent-fold-glyph" />
        </summary>
      </details>
    );
  }
  if (
    action.kind === "learning_report" &&
    typeof action.data.event_id === "string"
  )
    return (
      <details className="agent-round-changes agent-action-card">
        <summary>
          <Check size={15} />
          <strong>本轮变更</strong>
          <small>新增学习记录</small>
          <ChevronDown size={13} className="agent-fold-glyph" />
        </summary>
        <p>已记录：{action.instruction}</p>
        <small>学习自述 · 尚未核验</small>
      </details>
    );
  if (!patch && action.data.learning_sprint) {
    const sprint=action.data.learning_sprint as {constraints:{daily_minutes:number;days:number;focus_minutes:number}};
    return <details className="agent-round-changes agent-action-card"><summary><Check size={15}/><strong>本轮变更</strong><small>更新冲刺节奏</small><ChevronDown size={13}/></summary>
      <p>每天 {sprint.constraints.daily_minutes} 分钟 · 本轮 {sprint.constraints.days} 天 · 每次专注 {sprint.constraints.focus_minutes} 分钟</p></details>;
  }
  if (!patch || patch.patch_id !== action.patch_id) return null;
  const operations = (action.data.round_operations ??
    patch.operations) as GraphPatch["operations"];
  const added = operations.filter((op) => op.op === "add_node");
  const updated = operations.filter((op) => op.op === "update_node");
  const removed = operations.filter((op) => op.op === "remove_node");
  const relations = operations.filter(
    (op) => op.op === "add_edge" || op.op === "remove_edge",
  );
  const published = patch.status === "accepted";
  const label = published
    ? "地图已更新"
    : patch.status === "proposed"
      ? "地图已更新"
      : "未采用";
  const counts = [
    added.length && `新增 ${added.length} 个节点`,
    updated.length && `调整 ${updated.length} 个节点`,
    removed.length && `移除 ${removed.length} 个节点`,
    relations.length && `${relations.length} 项关系调整`,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <details
      className="agent-round-changes agent-action-card"
      data-published={published}
    >
      <summary>
        <GitBranch size={15} />
        <strong>本轮变更</strong>
        <small>{label}</small>
        <ChevronDown size={13} className="agent-fold-glyph" />
      </summary>
      <p>{counts || "没有节点或关系变化"}</p>
      {replan?.reason && <p>{replan.reason}</p>}
      {Boolean(action.data.learning_plan) && <p>学习安排已更新。</p>}
      {Boolean(added.length || updated.length) && (
        <ul>
          {[...added, ...updated].slice(0, 12).map((op, i) => (
            <li key={i}>
              <span>{op.op === "add_node" ? "+" : "~"}</span>
              {"value" in op ? op.value.title : ""}
            </li>
          ))}
        </ul>
      )}
      {added.length + updated.length > 12 && (
        <small>另有 {added.length + updated.length - 12} 个节点</small>
      )}
    </details>
  );
}
