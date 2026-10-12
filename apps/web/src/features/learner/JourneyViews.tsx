import { useState } from "react";
import {
  ArrowUpRight,
  BookOpen,
  Check,
  CircleDot,
  Compass,
  Fingerprint,
  GitBranch,
  History,
  RotateCcw,
  Search,
} from "lucide-react";
import type {
  Goal,
  LearnerEvent,
  Skill,
  Workspace,
} from "../skill-map/skill-graph";
import GameIcon from "../../shared/components/GameIcon";
import { effectiveEvents } from "./evidence-state";
import { prerequisiteSections, routeOrder } from "./prerequisites";
import type {
  LearningWorkspace,
  RulePractice,
} from "../../../../../packages/contracts/api/contracts";
import {
  currentTargetEvidence,
  currentTargetLabel,
} from "./learning-evidence";

type State = "new" | "reported" | "checked";
type Props = {
  view: "route" | "nodes" | "memory" | "history";
  workspace: Workspace;
  goal: Goal;
  selectedId: string;
  stateFor: (skill: Skill) => State;
  recommendedNodeIds?: string[];
  planningReason?: string;
  onSelect: (id: string) => void;
  onContinue: (id: string) => void;
  onMap: () => void;
  onRollback: () => void;
  onCorrect?: (event: LearnerEvent) => void;
  onReport?: () => void;
  canRecord?: boolean;
  learning?: LearningWorkspace | null;
  learningError?: string;
  learningLoading?: boolean;
  onRetryLearning?: () => void;
  practices?: RulePractice[];
  practiceError?: string;
};
const stateLabels: Record<State, string> = {
  new: "能力未知",
  reported: "自述未验证",
  checked: "局部检查通过",
};
const eventLabel = (e: LearnerEvent) =>
  e.type === "self-report"
    ? "自述 · 未独立验证"
    : e.result
      ? e.gradingMode && e.gradingMode !== "mock"
        ? "检查 · 局部通过"
        : "模拟检查 · 本题通过"
      : e.gradingMode && e.gradingMode !== "mock"
        ? "检查 · 未验证"
        : "模拟检查 · 需要回顾";
const date = (at: string) =>
  new Date(at).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });

function Metrics({
  items,
}: {
  items: { value: number | string; label: string }[];
}) {
  return (
    <div className="journey-metrics">
      {items.map((m) => (
        <div key={m.label}>
          <strong>{m.value}</strong>
          <span>{m.label}</span>
        </div>
      ))}
    </div>
  );
}
function Empty({ title, onMap }: { title: string; onMap: () => void }) {
  return (
    <div className="journey-empty">
      <Compass size={32} />
      <h3>{title}</h3>
      <button className="journey-link" onClick={onMap}>
        去地图探索 <ArrowUpRight size={14} />
      </button>
    </div>
  );
}
export default function JourneyViews(p: Props) {
  const [filter, setFilter] = useState("all"),
    [query, setQuery] = useState("");
  const { view, goal, workspace } = p;
  const agentWorkspace = Boolean(p.learning && "agent_plan" in p.learning);
  const agentPlan = p.learning?.agent_plan;
  const agentPlanCurrent = agentPlan && !p.learning?.agent_plan_stale ? agentPlan : null;
  const staleReasons = (p.learning as (LearningWorkspace & { agent_plan_stale_reasons?: unknown }) | null | undefined)
    ?.agent_plan_stale_reasons;
  const displayedStaleReasons = Array.isArray(staleReasons)
    ? staleReasons.filter((reason): reason is string => typeof reason === "string" && reason.trim().length > 0)
    : [];
  const learningUnavailable = p.learningLoading || Boolean(p.learningError);
  const routes = agentWorkspace ? goal.skills : routeOrder(goal);
  const serverPlan = p.learning?.plan as
    | { selected_action?: { target_node_id?: string; kind?: string; reason?: string } | null }
    | undefined;
  const algorithmAction = serverPlan?.selected_action;
  const algorithmNext=goal.skills.find(s=>s.id===serverPlan?.selected_action?.target_node_id);
  const next = algorithmNext ?? (agentWorkspace
    ? goal.skills.find((s) => s.id === agentPlanCurrent?.steps[0]?.node_id)
    : p.learning
      ? undefined
      : learningUnavailable
        ? undefined
        : routes.find((s) => p.stateFor(s) === "new"));
  const ledgerTargets = (p.learning?.ledger.current_graph_targets ?? []) as {
    node_id: string;
    evidence_status: string;
    event_refs: string[];
  }[];
  const ledgerLabels: Record<string, string> = {
    verified_independent: "独立证据",
    self_reported: "自述未验证",
    assessment_unknown_independence: "独立性未知",
    assisted_performance: "帮助下作答",
    mock_only: "模拟记录",
    unknown: "待验证",
  };
  const auditEvents = workspace.events
    .slice()
    .sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
  const events = effectiveEvents(auditEvents);
  const activeEventIds = new Set(events.map((event) => event.id));
  const history = [
    ...(p.learning?.agent_practices ?? []).map((r) => ({
      id: `agent-practice-${r.record_id}`,
      at: r.created_at,
      kind: "practice",
      label: r.stage === "question" ? "AI练习" : "AI反馈",
      title: r.question,
      note: [
        r.answer && `作答：${r.answer}`,
        r.feedback,
        "AI反馈 · 尚未独立核验",
      ]
        .filter(Boolean)
        .join(" · "),
    })),
    ...(p.practices ?? [])
      .filter((r) => r.goal_id === goal.id)
      .map((r) => ({
        id: `practice-${r.practice_id}`,
        at: r.updated_at,
        kind: "practice",
        label: "规则练习",
        title: r.check.question,
        note: `${r.outcome?.result === "passed" ? "本题通过" : r.outcome?.result === "failed" ? "本题未通过" : "未完成"} · ${r.outcome?.independence === "assisted" ? "帮助下作答" : "独立性未核验"} · ${r.check.scope.coverage.join("、")}`,
      })),
    ...workspace.history
      .filter((h) => h.goalId === goal.id)
      .map((h) => ({
        ...h,
        id: `graph-${h.id}`,
        kind: "graph",
        label: "地图调整",
        title: h.text,
        note: "",
      })),
    ...auditEvents
      .filter((e) => e.goalId === goal.id)
      .map((e) => ({
        id: `learning-${e.id}`,
        at: e.at,
        kind: "learning",
        label:
          e.type === "self-report"
            ? "学习自述"
            : e.evidenceKey
              ? "检查证据"
              : "模拟检查",
        title: e.title,
        note: `${e.scope} · ${e.note}${activeEventIds.has(e.id) ? "" : " · 已被更正"}`,
      })),
  ].sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
  const titles = {
    route: ["LEARNING JOURNEY", "你的学习路线", "沿着先修，走向应用"],
    nodes: ["KNOWLEDGE INDEX", "知识节点列表", "每个知识点，都有自己的入口"],
    memory: ["CAPABILITY ARCHIVE", "个人能力与证据", "记录你已走过的路"],
    history: ["JOURNEY CHRONICLE", "学习与图调整历史", "每一步，皆有迹可循"],
  };
  const [eyebrow, title, subtitle] = titles[view];
  const groups = new Map<string, LearnerEvent[]>();
  for (const e of events) {
    if (filter === "reported" && e.type !== "self-report") continue;
    if (filter === "check" && e.type !== "check") continue;
    if (filter === "review" && (e.type !== "check" || e.result !== false))
      continue;
    if (
      !`${e.title} ${e.scope}`
        .toLocaleLowerCase()
        .includes(query.trim().toLocaleLowerCase())
    )
      continue;
    const key = e.evidenceKey ?? JSON.stringify([e.title, e.scope]);
    groups.set(key, [...(groups.get(key) ?? []), e]);
  }
  const stages =
    view === "nodes"
      ? [
          {
            label: "全部知识节点",
            caption: "展开你的知识索引",
            skills: goal.skills,
          },
        ]
      : [
          {
            label: "夯实起点",
            caption: "基础与先修",
            skills: routes.filter((s) => s.kind === "foundation"),
          },
          {
            label: "走向目标",
            caption: "核心学习",
            skills: routes.filter((s) => s.kind !== "foundation"),
          },
          {
            label: "探索可能",
            caption: "可选发展与应用",
            skills: goal.skills.filter((s) => s.kind === "application"),
          },
        ];
  return (
    <div className={`list-view journey-view journey-${view}`}>
      {view === "route" && p.planningReason && <p className="subtle">{p.planningReason}</p>}
      <header className="journey-heading">
        <div>
          <span className="journey-eyebrow">{eyebrow}</span>
          <h2>{title}</h2>
          <p>{subtitle}</p>
        </div>
        <button className="journey-link" onClick={p.onMap}>
          返回地图 <ArrowUpRight size={15} />
        </button>
      </header>
      {(p.learningError || p.learningLoading) && (
        <div className="journey-learning-status" role="status">
          <span>{p.learningError || "正在读取当前学习状态…"}</span>
          {p.learningError && p.onRetryLearning && (
            <button className="journey-link" onClick={p.onRetryLearning}>
              重试读取
            </button>
          )}
        </div>
      )}
      {view === "history" && p.practiceError && (
        <p role="status">{p.practiceError}</p>
      )}
      {view === "memory" && p.learning && (
        <section className="journey-ledger" aria-label="服务端能力账本">
          <h3>能力与起点</h3>
          {(p.learning.agent_abilities ?? []).slice(0,20).map(item => (
            <div key={item.observation_id} className="journey-ability-observation">
              <strong>{item.coverage.join("、")}</strong>
              <span>{({self_reported:"已接触",needs_help:"需要加强",exploring:"正在了解"})[item.status]} · 来自你的描述</span>
              <p>{item.quote}</p>
            </div>
          ))}
          {agentPlan?.capability_notes.length ? (
            <div>
              <strong>
                {p.learning?.agent_plan_stale
                  ? "上次 AI 安排（已过期，仅供回看）"
                  : "当前 AI 安排说明"}
              </strong>
              {agentPlan.capability_notes.map((note, index) => (
                <p key={index}>{note}</p>
              ))}
            </div>
          ) : null}
          {ledgerTargets.map((target) => (
            <div key={target.node_id}>
              <strong>
                {(p.learning?.node_titles[target.node_id] as string) ??
                  target.node_id}
              </strong>
              <span>
                {ledgerLabels[target.evidence_status] ?? "待核实"} ·{" "}
                {target.event_refs.length} 条关联记录
              </span>
            </div>
          ))}
          {!agentWorkspace && p.learning.unmapped_events.length > 0 && (
            <p>{p.learning.unmapped_events.length} 条自述尚未对齐范围</p>
          )}
        </section>
      )}
      {(view === "route" || view === "nodes") && (
        <>
          <Metrics
            items={[
              {
                value: goal.skills.filter(
                  (s) => s.kind !== "detail" && s.kind !== "application",
                ).length,
                label: "路线节点",
              },
              {
                value: goal.skills.filter((s) => s.kind === "detail").length,
                label: "组成知识点",
              },
              {
                value: goal.skills.filter((s) => s.kind === "application")
                  .length,
                label: "应用方向",
              },
            ]}
          />
          {view === "route" && (
            <div
              className="journey-next"
              data-decision-basis-id={p.learning?.decision_basis_id ?? undefined}
            >
              <span className="journey-emblem">
                <GameIcon skill={next ?? { title: goal.title, kind: "goal" }} />
              </span>
              <div>
                <small>
                  继续你的旅程{" "}
                  <span className="journey-badge">
                      {algorithmNext
                        ? "规则建议"
                        : agentPlanCurrent
                          ? "学习安排"
                          : p.learning
                            ? "规则建议"
                            : "界面路线"}
                  </span>
                </small>
                <h3>
                  {(algorithmNext&&algorithmNext.id!==agentPlanCurrent?.steps[0]?.node_id ? algorithmNext.title : agentPlanCurrent?.steps[0]?.title) ??
                    next?.title ??
                    (learningUnavailable
                      ? "正在读取最新建议"
                      : p.learning?.plan?.status === "needs_input"
                      ? "暂时没有可执行下一步"
                      : p.learning
                        ? "等待规则建议"
                        : "探索新的应用方向")}
                </h3>
                <p>
                  {algorithmAction?.reason ?? agentPlanCurrent?.summary ??
                    next?.subtitle ??
                    (learningUnavailable
                      ? "当前状态读取完成前，暂不显示旧建议。"
                      : p.learning?.plan?.status === "needs_input"
                      ? "当前规则建议需要补充信息或满足前置条件。"
                      : "按你的目标，继续扩展地图")}
                </p>
                {p.learning?.agent_plan_stale && (
                  <div className="journey-stale-plan" role="status">
                    <small>学习记录已更新，原安排保留在历史中，待重新调整。</small>
                    {displayedStaleReasons.map((reason) => <small key={reason}>{reason}</small>)}
                  </div>
                )}
              </div>
              {next && (
                <button onClick={() => p.onContinue(next.id)}>
                  查看学习资料 <ArrowUpRight size={15} />
                </button>
              )}
            </div>
          )}
          {view === "route" && agentPlanCurrent && (
            <div className="journey-agent-plan">
              {agentPlanCurrent.steps.map((step, index) => (
                <section
                  key={`${index}-${step.title}`}
                  className="journey-stage"
                >
                  <header>
                    <span className="journey-stage-number">
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <h3>{step.title}</h3>
                  </header>
                  <p>{step.activity}</p>
                  <small>{step.reason}</small>
                  {step.node_id &&
                    goal.skills.some((s) => s.id === step.node_id) && (
                      <button
                        className="journey-link"
                        onClick={() => p.onContinue(step.node_id!)}
                      >
                        查看节点 <ArrowUpRight size={14} />
                      </button>
                    )}
                </section>
              ))}
            </div>
          )}
          <div
            className="journey-stages"
            hidden={view === "route" && agentWorkspace && !p.learning?.agent_plan_stale}
          >
            {stages
              .filter((s) => s.skills.length)
              .map((stage, index) => (
                <section className="journey-stage" key={stage.label}>
                  <header>
                    <span className="journey-stage-number">
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <div>
                      <h3>{stage.label}</h3>
                      <small>{stage.caption}</small>
                    </div>
                    <span>{stage.skills.length} 节点</span>
                  </header>
                  <div className="journey-stage-items">
                    {stage.skills.map((s) => (
                      <button
                        className={`route-item journey-route-item ${p.selectedId === s.id ? "active" : ""}`}
                        key={s.id}
                        onClick={() => p.onSelect(s.id)}
                      >
                        <span className="journey-node-icon">
                          <GameIcon skill={s} />
                        </span>
                        <span className="journey-route-copy">
                          <strong>{s.title}</strong>
                          <small>
                            {s.kind === "application"
                              ? "可选发展，不是额外必修"
                              : s.subtitle}
                            {prerequisiteSections(goal.links, s.id).map(
                              (group) => (
                                <span
                                  className="journey-prerequisite-group"
                                  key={group.key}
                                >
                                  {group.label}：
                                  {group.links
                                    .map(
                                      (link) =>
                                        goal.skills.find(
                                          (node) => node.id === link.source,
                                        )?.title ?? link.source,
                                    )
                                    .join(
                                      group.links[0].prerequisite_group
                                        ?.rule === "any" && group.required
                                        ? " 或 "
                                        : "、",
                                    )}
                                </span>
                              ),
                            )}
                          </small>
                        </span>
                        <span className={`state-tag ${p.stateFor(s)}`}>
                          {p.learningLoading
                            ? "正在读取状态…"
                            : p.learning
                              ? currentTargetLabel(
                                currentTargetEvidence(p.learning, s.id),
                                workspace.events.some((e) => e.nodeId === s.id),
                              )
                              : p.learningError
                                ? "状态暂不可用"
                                : stateLabels[p.stateFor(s)]}
                        </span>
                        <ArrowUpRight size={15} />
                      </button>
                    ))}
                  </div>
                </section>
              ))}
          </div>
        </>
      )}
      {view === "memory" && (
        <>
          <Metrics
            items={[
              { value: workspace.goals.length, label: "共享学习目标" },
              {
                value: events.filter((e) => e.type === "self-report").length,
                label: "自述记录",
              },
              {
                value: events.filter((e) => e.type === "check").length,
                label: "检查记录",
              },
            ]}
          />
          <div className="journey-filterbar">
            <div className="journey-filters" aria-label="能力证据筛选">
              {[
                ["all", "全部"],
                ["reported", "学习自述"],
                ["check", "检查证据"],
                ["review", "待回顾"],
              ].map(([id, label]) => (
                <button
                  key={id}
                  aria-pressed={filter === id}
                  className={filter === id ? "active" : ""}
                  onClick={() => setFilter(id)}
                >
                  {label}
                </button>
              ))}
            </div>
            <label className="journey-search">
              <Search size={14} />
              <input
                aria-label="搜索能力记录"
                placeholder="寻找一项能力…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
          </div>
          <p className="journey-footnote">
            跨目标共享记录 · 自述与检查分别保留
          </p>
          {p.onReport && (
            <button
              className="journey-link"
              disabled={!p.canRecord}
              onClick={p.onReport}
            >
              记录其他学习
            </button>
          )}
          <div className="journey-evidence-grid">
            {[...groups.entries()].map(([key, records]) => {
              const latest = records[0];
              return (
                <article className="journey-evidence" key={key}>
                  <header>
                    <span className="journey-emblem">
                      <GameIcon
                        skill={{ title: latest.title, kind: "topic" }}
                      />
                    </span>
                    <div>
                      <h3>{latest.title}</h3>
                      <small>{latest.scope}</small>
                    </div>
                    <Fingerprint size={16} />
                  </header>
                  <span
                    className={`journey-proof ${latest.type === "check" ? (latest.result ? "passed" : "review") : "reported"}`}
                  >
                    {latest.type === "check" && latest.result ? (
                      <Check size={12} />
                    ) : (
                      <CircleDot size={12} />
                    )}
                    {eventLabel(latest)}
                  </span>
                  <p>{latest.note}</p>
                  <div className="journey-coverage">
                    <BookOpen size={13} />
                    <span>覆盖：{latest.coverage ?? latest.scope}</span>
                  </div>
                  <div className="journey-origins">
                    {[...new Set(records.map((e) => e.goalId))].map((id) => (
                      <span key={id}>
                        {workspace.goals.find((g) => g.id === id)?.title ??
                          "历史学习目标"}
                      </span>
                    ))}
                  </div>
                  <details>
                    <summary>
                      {records.length} 条证据{" "}
                      <time dateTime={latest.at}>{date(latest.at)}</time>
                    </summary>
                    <ol>
                      {records.map((e) => (
                        <li key={e.id}>
                          <strong>{eventLabel(e)}</strong>
                          <p>{e.note}</p>
                          <time dateTime={e.at}>
                            {new Date(e.at).toLocaleString("zh-CN")}
                          </time>
                          {e.type === "self-report" && p.onCorrect && (
                            <button
                              className="journey-link report-correct"
                              disabled={!p.canRecord}
                              onClick={() => p.onCorrect?.(e)}
                            >
                              更正这条自述
                            </button>
                          )}
                        </li>
                      ))}
                    </ol>
                  </details>
                </article>
              );
            })}
          </div>
          {!groups.size && (
            <Empty
              title={
                events.length ? "没有匹配的能力记录" : "从一次学习记录开始"
              }
              onMap={p.onMap}
            />
          )}
        </>
      )}
      {view === "history" && (
        <>
          <div className="journey-version">
            <span className="journey-emblem">
              <GitBranch size={26} />
            </span>
            <div>
              <small>当前地图版本</small>
              <h3>
                V{goal.version} <span>{goal.title}</span>
              </h3>
              <p>回退结构，保留学习记录</p>
            </div>
            <button onClick={p.onRollback}>
              <RotateCcw size={14} />
              预览回退上一版
            </button>
          </div>
          <Metrics
            items={[
              {
                value: history.filter((h) => h.kind === "graph").length,
                label: "地图调整",
              },
              {
                value: history.filter((h) => h.kind === "learning").length,
                label: "学习记录",
              },
              { value: goal.snapshots.length, label: "结构快照" },
            ]}
          />
          <div className="journey-filters" aria-label="历史筛选">
            {[
              ["all", "全部记录"],
              ["learning", "学习记录"],
              ["graph", "地图调整"],
              ["practice", "规则练习"],
            ].map(([id, label]) => (
              <button
                key={id}
                aria-pressed={filter === id}
                className={filter === id ? "active" : ""}
                onClick={() => setFilter(id)}
              >
                {label}
              </button>
            ))}
          </div>
          <div className="journey-timeline">
            {history
              .filter((h) => filter === "all" || h.kind === filter)
              .map((h, index, all) => {
                const day = new Date(h.at).toLocaleDateString("zh-CN", {
                  year: "numeric",
                  month: "long",
                  day: "numeric",
                });
                const previous = index
                  ? new Date(all[index - 1].at).toLocaleDateString("zh-CN", {
                      year: "numeric",
                      month: "long",
                      day: "numeric",
                    })
                  : "";
                return (
                  <div className="journey-timeline-entry" key={h.id}>
                    {day !== previous && <h3 className="journey-day">{day}</h3>}
                    <article className={`journey-history-row ${h.kind}`}>
                      <span className="journey-timeline-icon">
                        {h.kind === "graph" ? (
                          <GitBranch size={16} />
                        ) : (
                          <History size={16} />
                        )}
                      </span>
                      <div>
                        <header>
                          <span>{h.label}</span>
                          <time dateTime={h.at}>{date(h.at)}</time>
                        </header>
                        <strong>{h.title}</strong>
                        {h.note && <p>{h.note}</p>}
                      </div>
                    </article>
                  </div>
                );
              })}
          </div>
          {!history.some((h) => filter === "all" || h.kind === filter) && (
            <Empty title="这段旅程，等待你的第一笔记录" onMap={p.onMap} />
          )}
        </>
      )}
    </div>
  );
}
