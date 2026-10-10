import { CONTRACT_VERSION } from "../../../../../packages/contracts/api/contracts.ts";
import { projectContract } from "../../../../../packages/contracts/api/export-projection.ts";
import type {
  AccountGoalExport,
  LearnerEvent,
  RulePractice,
} from "../../../../../packages/contracts/api/contracts";
import type { AccountTree } from "./account-workspace";

export function buildAccountExport(
  tree: AccountTree,
  events: LearnerEvent[],
  options: {
    includeEvents: boolean;
    viewDirty?: boolean;
    exportedAt?: string;
    practices?: RulePractice[];
  },
): AccountGoalExport {
  const { goal, graph } = tree;
  if (
    (graph &&
      (graph.goal_id !== goal.goal_id ||
        graph.graph_version !== goal.graph_version ||
        graph.goal_version > goal.goal_version)) ||
    (!graph && goal.graph_version !== 0)
  )
    throw new Error("目标和地图版本不一致，请刷新后再导出。");
  const warnings = [
    "仅包含当前已加载目标；版本列表是索引，不含历史版本实体；不支持恢复导入。",
  ];
  if (options.viewDirty)
    warnings.push("当前视图未保存；文件仅包含服务器已保存视图。");
  if (graph && graph.goal_version < goal.goal_version)
    warnings.push("地图基于较早目标版本，尚未按当前边界更新。");
  const records = options.includeEvents
    ? events.filter((e) => e.goal_id === goal.goal_id)
    : [];
  if (new Set(records.map((e) => e.event_id)).size !== records.length)
    throw new Error("学习记录重复，请刷新后再导出。");
  const exportedAt = options.exportedAt ?? new Date().toISOString();
  if (!Number.isFinite(Date.parse(exportedAt)))
    throw new Error("导出时间无效。");
  const practices =
    options.includeEvents && options.practices
      ? options.practices.filter((r) => r.goal_id === goal.goal_id)
      : undefined;
  if (practices)
    warnings.push(
      "规则练习仅包含当前已加载的最近20条；保留原范围/图版本与独立性，不认定节点掌握。",
    );
  // Never spread the session, AccountTree, local storage or raw transport extras.
  return projectContract("AccountGoalExport", {
    export_format: "skillsmap.account-goal",
    export_version: practices ? "1.1" : "1.0",
    contract_version: CONTRACT_VERSION,
    exported_at: exportedAt,
    snapshot_basis: "client_loaded",
    learning_records_included: options.includeEvents,
    goal,
    graph,
    view_state: tree.view,
    learner_events: records,
    graph_versions: tree.versions,
    warnings,
    ...(practices ? { rule_practices: practices } : {}),
  }) as AccountGoalExport;
}
const literal = (value: string) =>
  value.replace(/[\\`*_{}\[\]()<>#+.!|~-]/g, "\\$&").replace(/\r?\n/g, "\n> ");
/** Readable outline plus complete JSON; fence length prevents user text breaking out. */
export function accountExportMarkdown(data: AccountGoalExport) {
  const json = JSON.stringify(data, null, 2);
  let fenceLength = 3;
  for (const match of json.matchAll(/`+/g))
    fenceLength = Math.max(fenceLength, match[0].length + 1);
  const fence = "`".repeat(fenceLength);
  const lines = [
    `# ${literal(data.goal.spec.title)}`,
    "",
    `账号目标 · ${literal(data.goal.goal_id)}`,
    `导出格式 ${data.export_version} · 契约 ${data.contract_version}`,
    "数据来源：当前已加载账号数据；已保存视图。",
    "",
    `用途：${literal(data.goal.spec.purpose)}`,
    `边界：${literal(data.goal.spec.boundary.notes)}`,
    "",
    "## 学习节点",
  ];
  for (const node of data.graph?.nodes ?? [])
    lines.push(
      `- ${literal(node.title)} (${literal(node.node_id)})：${literal(node.description)}`,
    );
  lines.push("", "## 学习记录");
  if (!data.learning_records_included) lines.push("本次未包含学习记录。");
  for (const event of data.learner_events)
    lines.push(
      `- ${literal(event.event_id)} · ${event.kind === "self_report" ? "自述未验证" : `检查：${event.assessment?.result} / ${event.assessment?.grading_mode} / ${event.assessment?.independence}`} · ${literal(event.scope.coverage.join("、"))} · ${literal(event.occurred_at)}${event.supersedes_event_id ? ` · 更正 ${literal(event.supersedes_event_id)}` : ""}：${literal(event.note)}`,
    );
  if (data.rule_practices) {
    lines.push("", "## 规则练习");
    for (const r of data.rule_practices)
      lines.push(
        `- ${literal(r.practice_id)} · ${literal(r.check.scope.coverage.join("、"))} · ${r.outcome?.result ?? "未完成"} / ${r.outcome?.independence ?? "unknown"} · ${literal(r.answer?.answer ?? "尚未作答")}`,
      );
  }
  lines.push(
    "",
    "## 导出说明",
    ...data.warnings.map((w) => `- ${literal(w)}`),
    "",
    "## 完整结构 JSON",
    "",
    fence + "json",
    json,
    fence,
    "",
  );
  return lines.join("\n");
}
