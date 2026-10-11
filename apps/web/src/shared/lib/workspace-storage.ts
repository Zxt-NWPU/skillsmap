import {
  seedWorkspace,
  type Workspace,
  type Goal,
} from "../../features/skill-map/skill-graph";
import { toContractPreview } from "../api/contract-adapter";
import { BRAND } from "./brand";
const KEY = "skillsmap.prototype.v1";
export function loadWorkspace(): {
  workspace: Workspace;
  warning?: string;
  readOnly?: boolean;
} {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return { workspace: seedWorkspace() };
    const data = JSON.parse(raw);
    if (
      data.schemaVersion !== 1 ||
      !Array.isArray(data.goals) ||
      !data.goals.length ||
      !Array.isArray(data.events) ||
      !Array.isArray(data.history) ||
      data.goals.some(
        (g: Goal) =>
          !g.id ||
          !Array.isArray(g.skills) ||
          g.skills.length < 6 ||
          !Array.isArray(g.links) ||
          !Array.isArray(g.snapshots) ||
          g.skills.some((s) => !s.id || !s.title || !s.scope || !s.position),
      )
    )
      throw new Error();
    return { workspace: data };
  } catch {
    return {
      workspace: seedWorkspace(),
      readOnly: true,
      warning:
        "本地记录格式异常，已加载临时演示图并暂停自动保存；原始存储未覆盖。请先备份原始存储，再处理异常。",
    };
  }
}
export function saveWorkspace(workspace: Workspace): boolean {
  try {
    localStorage.setItem(KEY, JSON.stringify(workspace));
    return true;
  } catch {
    return false;
  }
}
export function exportFile(workspace: Workspace, format: "json" | "markdown") {
  const goal = workspace.goals.find((g) => g.id === workspace.activeGoalId)!;
  const text =
    format === "json"
      ? JSON.stringify(
          {
            prototype: true,
            contract_preview: toContractPreview(goal),
            goal,
            events: workspace.events.filter((e) => e.goalId === goal.id),
          },
          null,
          2,
        )
      : `# ${goal.title}\n\n> ${BRAND.name} 本地原型导出，图与 AI 内容为模拟。\n\n用途：${goal.purpose}\n\n边界：${goal.boundary}\n\n图版本：${goal.version}\n\n## 学习节点\n${goal.skills.map((s) => `- ${s.title}：${s.description}`).join("\n")}\n\n## 学习证据\n${workspace.events
          .filter((e) => e.goalId === goal.id)
          .map(
            (e) =>
              `- ${e.title} / ${e.type === "self-report" ? "自述未验证" : "模拟检查"}：${e.note}`,
          )
          .join("\n")}`;
  const blob = new Blob([text], {
    type:
      format === "json" ? "application/json" : "text/markdown;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `zhituvia-${goal.id}.${format === "json" ? "json" : "md"}`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
