import type { ExecutionTrace } from "../../../../../packages/contracts/api/contracts";
import { ChevronDown } from "lucide-react";
import { useEffect, useState } from "react";

/** Streaming updates keep a manual fold; completing this round closes it once. */
function RoundReasoning({ step, active }: { step: ExecutionTrace["steps"][number]; active: boolean }) {
  const running = active && step.status === "running";
  const [open, setOpen] = useState(running);
  useEffect(() => setOpen(running), [running]);
  if (!step.reasoning_text) return null;
  return <details className="agent-round-reasoning" open={open}>
    <summary onClick={event => { event.preventDefault(); setOpen(value => !value); }}>
      {running ? "思考中" : "本轮思考"}<ChevronDown size={13}/></summary>
    <p aria-label="模型返回的思考内容">{step.reasoning_text}</p>
    {step.reasoning_truncated && <small>内容较长，展示前一部分。</small>}
  </details>;
}

const stages = {
  compression: "整理上下文",
  search: "联网查资料",
  planning: "规划行动",
  inspection: "读取当前状态",
  review: "复查行动",
  generation: "生成候选",
};
const checks: Record<string, string> = {
  schema: "输出格式",
  goal_title: "目标标题",
  coverage: "范围覆盖",
  excluded_topic: "排除内容",
  cycle: "关系循环",
  application: "应用关系",
  reference: "节点引用",
  scope: "能力范围",
  source: "资料来源",
  provider: "模型服务",
  no_goal: "缺少确认目标",
  no_graph: "缺少正式地图",
  no_node: "未选择节点",
  version: "地图状态",
  authorization: "操作授权",
  learning_scope: "自述超出原话",
};

export default function ExecutionProgress({
  value,
  active = false,
  compact = false,
}: {
  value?: ExecutionTrace | null;
  active?: boolean;
  compact?: boolean;
}) {
  const [open, setOpen] = useState(active);
  useEffect(() => setOpen(active), [active]);
  if (!value?.steps.length) return null;
  const latest = value.steps.at(-1)!;
  const label = (step: typeof latest) =>
    step.stage === "generation" && step.attempt > 1
      ? `修正候选 · 第 ${step.attempt} 轮`
      : stages[step.stage];
  if (compact) {
    const activity = {
      compression: "整理上下文",
      search: "查找学习资料",
      planning: "整理学习思路",
      inspection: "了解当前进度",
      review: "检查学习安排",
      generation: "构建学习地图",
    };
    const steps = [
      ...value.steps,
    ];
    const searches = steps.filter(step => step.stage === "search");
    const lastSearch = searches.at(-1);
    return (
      <>
      <details className="agent-execution agent-activity" open={open}
        onToggle={event => { if (event.target === event.currentTarget) setOpen(event.currentTarget.open); }}>
        <summary>
          {active && <i className="agent-activity-dot" />}
          {active ? `正在${activity[latest.stage]}` : "工作过程"}
          <ChevronDown size={13} className="agent-fold-glyph" />
        </summary>
        <ol>
          {steps.map((step, index) => (
            <li key={`${step.stage}-${step.attempt}-${index}`} data-status={step.status}>
              <span
                aria-label={
                  step.status === "passed"
                    ? "已完成"
                    : step.status === "running"
                      ? "进行中"
                      : "待调整"
                }
              >
                {step.status === "passed" ? "✓" : "·"}
              </span>
              <span>{activity[step.stage]}{step.attempt > 1 ? ` · 第 ${step.attempt} 轮` : ""}
                {step.status === "failed" && <small>待调整</small>}
                {step.summary && <small>{step.summary}</small>}
                <RoundReasoning step={step} active={active}/>
              </span>
            </li>
          ))}
        </ol>
      </details>
      {!active && lastSearch?.status === "failed" &&
        <p role="status">{searches.some(step => step.status === "passed")
          ? "部分资料检索未完成，已有内容已保留。"
          : "这次没有取得新资料，已有内容已保留。"}</p>}
      </>
    );
  }
  return (
    <details
      className="agent-execution"
      open={open}
      onToggle={event => { if (event.target === event.currentTarget) setOpen(event.currentTarget.open); }}
    >
      <summary>
        {active
          ? label(latest)
          : value.steps.some((s) => s.stage === "generation")
            ? "候选检查"
            : "行动记录"}
        <small>
          {value.model_calls} / {value.max_model_calls} 次模型请求
        </small>
      </summary>
      <ol>
        {value.steps.map((step, index) => (
          <li key={`${step.stage}-${step.attempt}-${index}`} data-status={step.status}>
            <span
              aria-label={
                step.status === "passed"
                  ? "通过"
                  : step.status === "failed"
                    ? "未通过"
                    : "进行中"
              }
            >
              {step.status === "passed"
                ? "✓"
                : step.status === "failed"
                  ? "!"
                  : "·"}
            </span>
            <span>
              {label(step)}
              {step.codes.length > 0 && (
                <small>
                  {step.codes
                    .map((code) => checks[code] ?? "检查未通过")
                    .join("、")}
                </small>
              )}
              {step.summary && <small>{step.summary}</small>}
              <RoundReasoning step={step} active={active}/>
            </span>
          </li>
        ))}
      </ol>
    </details>
  );
}
