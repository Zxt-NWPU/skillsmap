import { visibleSkills } from "../skill-map/visible-skills";
import { BRAND } from "../../shared/lib/brand";
import useMapPerformance from "../../shared/hooks/useMapPerformance";
import { indexEvents } from "../learner/event-index";
import "../skill-map/map-performance.css";
import CandidateReview from "../graph-changes/CandidateReview";
import { reviewCandidate } from "../graph-changes/candidate-review";
import { getTheme } from "../../themes/registry";
import JobOutcome from "./JobOutcome";
import SelfReportDialog, {
  type ReportTarget,
} from "../learner/SelfReportDialog";
import { effectiveEvents } from "../learner/evidence-state";
import { displayWorkspace, evidenceKey } from "./account-workspace";
import { organicLayout } from "../skill-map/organic-layout";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ReactFlow,
  ReactFlowProvider,
  Controls,
  MarkerType,
  type Edge,
  type Viewport,
} from "@xyflow/react";
import {
  ArrowLeft,
  Plus,
  LogOut,
  RefreshCw,
  Check,
  X,
  Cloud,
  Layers3,
} from "lucide-react";
import type {
  AuthSession,
  GoalSpec,
  GoalInput,
  SkillGraph,
  GraphPatch,
  Job,
  EventPage,
  ViewState,
  GraphVersionBrief,
} from "../../../../../packages/contracts/api/contracts";
import {
  BusinessClient,
  BusinessError,
} from "../../shared/api/business-client";
import SkillNode, { type FlowSkillNode } from "../skill-map/SkillNode";
import ThemeBackdrop from "../skill-map/ThemeBackdrop";
import { useTheme, ThemeSwitcher } from "../../app/ThemeProvider";
import LuminousEdge from "../skill-map/LuminousEdge";
import { serverLayout } from "../skill-map/server-layout";
import "../../styles/server-workspace.css";
const nodeTypes = { skill: SkillNode },
  edgeTypes = { luminous: LuminousEdge };
const RELATIONS = {
  prerequisite: "先修",
  composition: "章节",
  application: "应用",
};
function Workspace({ onClose }: { onClose: () => void }) {
  const { theme } = useTheme();
  const themeDefinition = getTheme(theme);
  const skin = themeDefinition.base;
  const [api] = useState(() => new BusinessClient());
  const [session, setSession] = useState<AuthSession | null>(null),
    [goals, setGoals] = useState<GoalSpec[]>([]),
    [goal, setGoal] = useState<GoalSpec | null>(null);
  const [graph, setGraph] = useState<SkillGraph | null>(null),
    [patches, setPatches] = useState<GraphPatch[]>([]),
    [events, setEvents] = useState<EventPage["items"]>([]),
    [versions, setVersions] = useState<GraphVersionBrief[]>([]);
  const [view, setView] = useState<ViewState | null>(null),
    [selected, setSelected] = useState<string | null>(null),
    [zoom, setZoom] = useState(0.65);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [mode, setMode] = useState<"login" | "register">("register");
  const [username, setUsername] = useState(""),
    [password, setPassword] = useState(""),
    [creating, setCreating] = useState(false),
    [title, setTitle] = useState(""),
    [level, setLevel] = useState(""),
    [purpose, setPurpose] = useState(""),
    [boundary, setBoundary] = useState("");
  const [note, setNote] = useState(""),
    [instruction, setInstruction] = useState(""),
    [ack, setAck] = useState(false),
    [preview, setPreview] = useState<GraphPatch | null>(null),
    [history, setHistory] = useState(false),
    [job, setJob] = useState<Job | null>(null);
  const [positions, setPositions] = useState<
      Record<string, { x: number; y: number }>
    >({}),
    [reduced] = useState(
      () => matchMedia("(prefers-reduced-motion: reduce)").matches,
    );
  const [jobHistory, setJobHistory] = useState<Job[]>([]);
  const jobEpoch = useRef(0);
  const rendering = useMapPerformance(
    graph?.nodes.length ?? 0,
    graph?.edges.length ?? 0,
    reduced,
  );
  const [reportTarget, setReportTarget] = useState<ReportTarget | null>(null);
  useEffect(
    () => setReportTarget(null),
    [goal?.goal_id, session?.user?.user_id],
  );
  const effectiveEvidence = useMemo(
    () => effectiveEvents(displayWorkspace([], events, "").events),
    [events],
  );
  const learningIndex = useMemo(
    () => indexEvents(effectiveEvidence, true),
    [effectiveEvidence],
  );
  const parents = useMemo(() => {
    const result = new Map<string, string>();
    for (const edge of graph?.edges ?? [])
      if (edge.relation === "composition" && !result.has(edge.target_id))
        result.set(edge.target_id, edge.source_id);
    return result;
  }, [graph]);
  const viewport = useRef<Viewport>({ x: 0, y: 0, zoom: 0.65 }),
    alive = useRef(true),
    selection = useRef<string | null>(null),
    retry = useRef<(() => Promise<void>) | null>(null),
    activeOperation = useRef("");
  const loadEvents = useCallback(async () => {
    let items: EventPage["items"] = [],
      cursor: string | null = null;
    do {
      const page: EventPage = await api.read<EventPage>(
        "/learner-events" +
          (cursor ? "?cursor=" + encodeURIComponent(cursor) : ""),
      );
      items.push(...page.items);
      cursor = page.next_cursor;
    } while (cursor);
    if (alive.current) setEvents(items);
  }, [api]);
  const loadGoal = useCallback(
    async (id: string, restore = false) => {
      selection.current = id;
      const [g, p, v, h, jobs] = await Promise.all([
        api.read<GoalSpec>("/goals/" + id),
        api.read<GraphPatch[]>("/goals/" + id + "/patch-proposals"),
        api.read<ViewState>("/goals/" + id + "/view-state"),
        api.read<GraphVersionBrief[]>("/goals/" + id + "/graph-versions"),
        api.read<Job[]>("/goals/" + id + "/jobs"),
      ]);
      const tree = g.graph_version
        ? await api.read<SkillGraph>("/goals/" + id + "/graph")
        : null;
      if (!alive.current || selection.current !== id) return;
      setGoal(g);
      setGraph(tree);
      setPatches(p);
      setVersions(h);
      setJobHistory(jobs);
      setView(v);
      setJob(
        jobs.find((j) => j.status === "queued" || j.status === "running") ??
          jobs[0] ??
          null,
      );
      setPreview(null);
      setAck(false);
      if (restore) {
        setSelected(v.focused_node_id);
        viewport.current = v.viewport;
        setPositions(
          Object.fromEntries(
            v.positions.map((n) => [n.node_id, { x: n.x, y: n.y }]),
          ),
        );
      }
    },
    [api],
  );
  const run = useCallback(
    async (action: () => Promise<void>, retrying = false) => {
      if (busy) return;
      setBusy(true);
      setError("");
      setNotice("");
      retry.current = action;
      if (!retrying) activeOperation.current = crypto.randomUUID();
      api.beginOperation(activeOperation.current);
      try {
        await action();
        api.completeOperation();
        retry.current = null;
        return true;
      } catch (e) {
        if (e instanceof BusinessError && e.detail && !e.detail.retryable)
          retry.current = null;
        if (alive.current) {
          setError(e instanceof Error ? e.message : "操作失败");
          if (
            e instanceof BusinessError &&
            e.detail?.code === "UNAUTHENTICATED"
          ) {
            setSession(await api.session().catch(() => null));
            setGoal(null);
            setGraph(null);
            setEvents([]);
            setGoals([]);
            setJob(null);
            setPreview(null);
          }
        }
        return false;
      } finally {
        if (alive.current) setBusy(false);
      }
    },
    [busy, api],
  );
  useEffect(() => {
    alive.current = true;
    void (async () => {
      try {
        const s = await api.session();
        if (!alive.current) return;
        setSession(s);
        if (s.user) {
          const list = await api.read<GoalSpec[]>("/goals");
          setGoals(list);
          await loadEvents();
          if (list[0]) await loadGoal(list[0].goal_id, true);
        }
      } catch (e) {
        if (alive.current)
          setError(e instanceof Error ? e.message : "连接失败");
      }
    })();
    return () => {
      alive.current = false;
    };
  }, [api, loadGoal, loadEvents]);
  useEffect(() => {
    if (!job || !["queued", "running"].includes(job.status)) return;
    let cancel = false;
    const timer = setTimeout(() => {
      const epoch = jobEpoch.current;
      void api
        .read<Job>("/jobs/" + job.job_id)
        .then(async (result) => {
          if (cancel || !alive.current || epoch !== jobEpoch.current) return;
          setJob(result);
          if (["succeeded", "degraded"].includes(result.status)) {
            setNotice(
              result.status === "degraded"
                ? "仅保留目标骨架，请查看原因"
                : "候选已准备好，仍需审阅",
            );
            if (selection.current === result.goal_id) {
              await loadGoal(result.goal_id);
            }
          }
          if (result.status === "failed")
            setError(result.error?.message ?? "生成失败，请重新提出候选");
        })
        .catch((e) => {
          if (!cancel) setError(e.message);
        });
    }, 800);
    return () => {
      cancel = true;
      clearTimeout(timer);
    };
  }, [job, api, loadGoal]);
  const choose = useCallback((id: string) => setSelected(id), []);
  const automaticPositions = useMemo(
    () =>
      graph
        ? skin === "water"
          ? serverLayout(graph)
          : organicLayout(
              graph.nodes.map((n) => ({ id: n.node_id, kind: n.kind })),
              graph.edges.map((e) => ({
                source: e.source_id,
                target: e.target_id,
                relation: e.relation,
              })),
            )
        : {},
    [graph, theme],
  );
  const nodes = useMemo<FlowSkillNode[]>(() => {
    if (!graph?.nodes.length) return [];
    const list = graph.nodes.map((n) => ({
      id: n.node_id,
      title: n.title,
      kind: n.kind,
      parent: parents.get(n.node_id),
      subtitle: "",
      description: n.description,
      scope: n.scope.coverage.join("、"),
      position: positions[n.node_id] ?? automaticPositions[n.node_id],
      minutes: "",
    }));
    const selectedSkill = list.find((n) => n.id === selected) ?? list[0];
    const shown = new Set(
      visibleSkills(
        list,
        selectedSkill,
        zoom >= 0.85,
        false,
        rendering.economy,
        "",
      ).map((n) => n.id),
    );
    return graph.nodes
      .filter((n) => shown.has(n.node_id))
      .map((n) => {
        const parent = parents.get(n.node_id);
        const evidence =
          learningIndex.get(evidenceKey(graph.goal_id, n.node_id, n.scope)) ??
          [];
        const position = positions[n.node_id] ?? automaticPositions[n.node_id];
        return {
          id: n.node_id,
          type: "skill",
          position,
          data: {
            skill: {
              id: n.node_id,
              title: n.title,
              subtitle:
                n.kind === "detail"
                  ? "知识点"
                  : RELATIONS[
                      n.kind === "application" ? "application" : "prerequisite"
                    ],
              description: n.description,
              kind: n.kind,
              parent,
              scope: n.scope.coverage.join("、"),
              position,
              minutes: "",
            },
            state: evidence.some((e) => e.type === "check" && e.result)
              ? "checked"
              : evidence.some((e) => e.type === "self-report")
                ? "reported"
                : "new",
            motion: rendering.motion,
            active: selected === n.node_id,
            vertical: false,
            density:
              zoom < 0.55 ? "overview" : zoom > 1.05 ? "detail" : "topics",
            onSelect: choose,
          },
        };
      });
  }, [
    graph,
    zoom,
    selected,
    positions,
    learningIndex,
    parents,
    rendering.motion,
    rendering.economy,
    choose,
    automaticPositions,
  ]);
  const edges = useMemo<Edge[]>(() => {
    const ids = new Set(nodes.map((n) => n.id));
    return (
      graph?.edges
        .filter((e) => ids.has(e.source_id) && ids.has(e.target_id))
        .map((e) => ({
          id: e.edge_id,
          source: e.source_id,
          target: e.target_id,
          type: "luminous",
          label: RELATIONS[e.relation],
          data: {
            active: e.source_id === selected || e.target_id === selected,
            motion: rendering.motion,
          },
          style: {
            stroke: themeDefinition.relations[e.relation],
            strokeWidth: 2,
            strokeDasharray: e.relation === "composition" ? "5 7" : undefined,
          },
          markerEnd: {
            type: MarkerType.ArrowClosed,
            color: themeDefinition.relations[e.relation],
          },
          labelStyle: { fill: themeDefinition.edgeLabel.text },
          labelBgStyle: { fill: themeDefinition.edgeLabel.background },
        })) ?? []
    );
  }, [graph, nodes, selected, themeDefinition, rendering.motion]);
  const active = graph?.nodes.find((n) => n.node_id === selected);
  async function refresh() {
    const fresh = await api.session();
    setSession(fresh);
    if (!fresh.user) {
      setGoal(null);
      setGraph(null);
      setGoals([]);
      return;
    }
    const list = await api.read<GoalSpec[]>("/goals");
    setGoals(list);
    await loadEvents();
    if (goal) await loadGoal(goal.goal_id);
  }
  async function queue(
    kind: "initial" | "expand" | "manual" | "rollback",
    target: number | null = null,
  ) {
    if (!goal) return;
    const base = {
      base_goal_version: goal.goal_version,
      base_graph_version: goal.graph_version,
    };
    const result = await api.write<Job>(
      "/goals/" +
        goal.goal_id +
        (kind === "initial" ? "/generation-jobs" : "/patch-proposals"),
      kind === "initial"
        ? base
        : {
            ...base,
            kind,
            node_id: selected,
            instruction: instruction.trim() || "请补充学习步骤",
            source_goal_id: null,
            target_graph_version: target,
          },
    );
    setJob(result);
    setNotice("正在准备候选");
  }
  async function decide(accept: boolean) {
    if (!preview || !goal) return;
    await api.write(
      "/patches/" + preview.patch_id + (accept ? "/accept" : "/reject"),
      {
        base_goal_version: goal.goal_version,
        base_graph_version: goal.graph_version,
        acknowledge_warnings: ack,
      },
    );
    await refresh();
    setNotice(accept ? "地图已更新" : "已否决候选");
  }
  async function saveView() {
    if (!goal || !view) return;
    const state: ViewState = {
      ...view,
      positions: [
        ...new Map(
          [
            ...view.positions,
            ...nodes.map((n) => ({ node_id: n.id, ...n.position })),
          ].map((p) => [p.node_id, p]),
        ).values(),
      ],
      viewport: viewport.current,
      focused_node_id: selected,
    };
    const result = await api.write<ViewState>(
      "/goals/" + goal.goal_id + "/view-state",
      { base_view_version: view.view_version, state },
      "PUT",
    );
    setView(result);
    setNotice("视图已保存");
  }
  const jobRunning = !!job && ["queued", "running"].includes(job.status);
  const algorithmLabel =
    session?.algorithm_mode === "member_b_offline"
      ? "基础算法 · 未接入模型"
      : session?.algorithm_mode === "member_b_model" ||
          session?.algorithm_mode === "member_b_live"
        ? "模型生成 · 待独立复核"
        : session?.algorithm_mode === "mock"
          ? "演示算法"
          : "算法未配置";
  const candidateReview = useMemo(
    () => (preview ? reviewCandidate(preview, goal, graph, events) : null),
    [preview, goal, graph, events],
  );
  const previewVerified = Boolean(candidateReview?.canAccept);
  useEffect(
    () => setAck(false),
    [preview, goal?.goal_id, goal?.goal_version, goal?.graph_version],
  );
  return (
    <div
      className={`server-workspace water-theme ${skin}-theme ${reduced ? "reduced-motion" : ""} ${rendering.economy ? "map-economy" : ""} ${rendering.motion ? "" : "map-still"}`}
      data-map-quality={rendering.economy ? "economy" : "full"}
    >
      <header className="server-header">
        <ThemeSwitcher />
        <button className="secondary" onClick={onClose}>
          <ArrowLeft size={16} />
          返回原型
        </button>
        <strong>
          {BRAND.name} <span>账号空间</span>
        </strong>
        <small>{algorithmLabel} · 服务器保存</small>
        {session?.user && (
          <>
            <span className="server-user">{session.user.username}</span>
            <button
              className="secondary"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  setSession(await api.auth("logout"));
                  setGoals([]);
                  setGoal(null);
                  setGraph(null);
                  setEvents([]);
                  setJob(null);
                  setJobHistory([]);
                  setPreview(null);
                  selection.current = null;
                })
              }
            >
              <LogOut size={15} />
              退出
            </button>
          </>
        )}
      </header>
      {error && (
        <div className="server-banner" role="alert">
          {error}
          <button
            disabled={busy}
            onClick={() => void run(retry.current ?? refresh, !!retry.current)}
          >
            重试
          </button>
          <button disabled={busy} onClick={() => void run(refresh)}>
            刷新数据
          </button>
        </div>
      )}
      {notice && (
        <div className="server-notice" role="status">
          {notice}
        </div>
      )}
      {!session?.user ? (
        <main className="server-welcome">
          <div className="server-auth-card">
            <Cloud size={30} />
            <h1>让你的地图持续生长</h1>
            <p>账号保存目标、地图和学习记录</p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void run(async () => {
                  const s = await api.auth(mode, { username, password });
                  setSession(s);
                  setPassword("");
                  const list = await api.read<GoalSpec[]>("/goals");
                  setGoals(list);
                  await loadEvents();
                  if (list[0]) await loadGoal(list[0].goal_id, true);
                });
              }}
            >
              <label>
                账号
                <input
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  pattern="[A-Za-z0-9_]{3,40}"
                  required
                  placeholder="3–40 位字母、数字或下划线"
                  autoComplete="username"
                />
              </label>
              <label>
                密码
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  minLength={12}
                  maxLength={128}
                  required
                  autoComplete={
                    mode === "login" ? "current-password" : "new-password"
                  }
                  placeholder="至少 12 位"
                />
              </label>
              <button className="primary" disabled={busy || !session}>
                {busy ? "连接中…" : mode === "register" ? "创建账号" : "登录"}
              </button>
            </form>
            <button
              className="secondary"
              disabled={busy}
              onClick={() => setMode(mode === "login" ? "register" : "login")}
            >
              {mode === "register" ? "已有账号，登录" : "创建新账号"}
            </button>
          </div>
        </main>
      ) : (
        <>
          <nav className="server-goals" aria-label="服务器目标">
            <select
              aria-label="选择服务器目标"
              value={goal?.goal_id ?? ""}
              disabled={busy}
              onChange={(e) => void run(() => loadGoal(e.target.value, true))}
            >
              {!goals.length && <option value="">还没有目标</option>}
              {goals.map((g) => (
                <option key={g.goal_id} value={g.goal_id}>
                  {g.spec.title}
                </option>
              ))}
            </select>
            <button
              className="primary"
              disabled={busy}
              onClick={() => setCreating(true)}
            >
              <Plus size={15} />
              新目标
            </button>
            <button
              className="secondary"
              disabled={busy}
              onClick={() => void run(refresh)}
              aria-label="刷新服务器数据"
            >
              <RefreshCw size={16} />
            </button>
            {goal && <span>图 v{goal.graph_version}</span>}
            <select
              aria-label="地图效果"
              value={rendering.mode}
              onChange={(e) =>
                rendering.setPreference(
                  e.target.value as "auto" | "economy" | "full",
                )
              }
            >
              <option value="auto">效果：自动</option>
              <option value="economy">效果：节能</option>
              <option value="full">效果：完整动效</option>
            </select>
            <button
              className="secondary"
              disabled={busy || !goal}
              onClick={() => setHistory((v) => !v)}
            >
              <Layers3 size={15} />
              历史
            </button>
            <button
              className="secondary"
              disabled={busy || !graph}
              onClick={() => void run(saveView)}
            >
              保存视图
            </button>
          </nav>
          <main className="server-map">
            <div className="water-scene" aria-hidden="true">
              <ThemeBackdrop
                reduced={!rendering.motion}
                economy={rendering.economy}
              />
            </div>
            {graph ? (
              <ReactFlow
                key={goal?.goal_id}
                nodes={nodes}
                edges={edges}
                onlyRenderVisibleElements={rendering.virtualize}
                nodeTypes={nodeTypes}
                edgeTypes={edgeTypes}
                colorMode={themeDefinition.colorScheme}
                defaultViewport={viewport.current}
                fitView={!view?.positions.length}
                minZoom={0.25}
                maxZoom={1.6}
                onMoveEnd={(_, v) => {
                  viewport.current = v;
                  setZoom(v.zoom);
                }}
                onNodeDragStop={(_, n) =>
                  setPositions((p) => ({ ...p, [n.id]: n.position }))
                }
                onPaneClick={() => setSelected(null)}
              >
                <Controls showInteractive={false} />
              </ReactFlow>
            ) : (
              <div className="server-empty">
                <Cloud size={44} />
                <h2>{goal ? goal.spec.title : "从一个目标开始"}</h2>
                {goal ? (
                  <>
                    <p>
                      {goal.spec.current_level} ·{" "}
                      {goal.spec.boundary.included_topics.join("、")}
                    </p>
                    <p>
                      {goal.status === "confirmed"
                        ? "目标边界已确认"
                        : "目标边界待确认"}
                    </p>
                    <button
                      className="primary"
                      disabled={busy || jobRunning}
                      onClick={() =>
                        void run(async () => {
                          if (goal.status !== "confirmed") {
                            await api.write(
                              "/goals/" + goal.goal_id,
                              {
                                base_goal_version: goal.goal_version,
                                spec: goal.spec,
                                confirm: true,
                              },
                              "PATCH",
                            );
                            await loadGoal(goal.goal_id);
                            setNotice("边界已确认，点击生成");
                          } else await queue("initial");
                        })
                      }
                    >
                      {jobRunning
                        ? "生成中…"
                        : goal.status === "confirmed"
                          ? "生成候选地图"
                          : "确认学习边界"}
                    </button>
                  </>
                ) : (
                  <button className="primary" onClick={() => setCreating(true)}>
                    创建目标
                  </button>
                )}
              </div>
            )}
            <JobOutcome
              job={job ?? undefined}
              busy={busy}
              onCancel={
                jobRunning
                  ? () =>
                      void run(async () => {
                        jobEpoch.current++;
                        const result = await api.write<Job>(
                          `/jobs/${job!.job_id}/cancel`,
                          {},
                        );
                        setJob(result);
                        await loadGoal(result.goal_id);
                        setNotice("任务已停止，地图与学习记录保留");
                      })
                  : undefined
              }
              onRetry={
                !goal?.graph_version
                  ? () => void run(() => queue("initial"))
                  : undefined
              }
            />
            {patches.length > 0 && (
              <div className="server-candidates">
                {patches.map((p) => (
                  <button
                    className="secondary"
                    key={p.patch_id}
                    disabled={busy}
                    onClick={() => {
                      setPreview(p);
                      setAck(false);
                    }}
                  >
                    审阅
                    {p.kind === "initial"
                      ? "初始地图"
                      : p.kind === "rollback"
                        ? "回退"
                        : p.kind === "manual"
                          ? "手动补充"
                          : "细分"}{" "}
                    · {p.operations.length} 项
                  </button>
                ))}
              </div>
            )}
            {active && (
              <aside className="server-detail">
                <button
                  className="icon-button server-detail-close"
                  aria-label="关闭节点详情"
                  onClick={() => setSelected(null)}
                >
                  <X size={18} />
                </button>
                <span className="tag">
                  {active.kind === "detail" ? "知识点" : "学习节点"}
                </span>
                <h2>{active.title}</h2>
                <p>{active.scope.coverage.join("、")}</p>
                <label>
                  学习记录
                  <textarea
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="我学了什么？有哪些收获？"
                  />
                </label>
                <button
                  className="primary"
                  disabled={busy || !note.trim()}
                  onClick={() =>
                    setReportTarget({
                      goalId: goal!.goal_id,
                      nodeId: active.node_id,
                      title: active.title,
                      scope: active.scope,
                      choices: [...new Set(active.scope.coverage)],
                      note: note.trim(),
                    })
                  }
                >
                  <Check size={15} />
                  记录已学习
                </button>
                <label>
                  细分要求
                  <textarea
                    value={instruction}
                    onChange={(e) => setInstruction(e.target.value)}
                    placeholder="例如：补充练习和实例"
                  />
                </label>
                <div className="server-row">
                  <button
                    className="secondary"
                    disabled={busy || jobRunning}
                    onClick={() => void run(() => queue("expand"))}
                  >
                    细分节点
                  </button>
                  <button
                    className="secondary"
                    disabled={busy || jobRunning || !instruction.trim()}
                    onClick={() => void run(() => queue("manual"))}
                  >
                    手动补充
                  </button>
                </div>
                <small>自述尚未经过能力检查</small>
                <div className="server-event-list">
                  {events
                    .filter((e) => e.node_id === active.node_id)
                    .map((e) => (
                      <div key={e.event_id}>
                        <p>
                          {e.scope.coverage.join("、")} · {e.note}
                          {effectiveEvidence.some(
                            (item) => item.id === e.event_id,
                          )
                            ? ""
                            : " · 已被更正"}
                        </p>
                        {e.kind === "self_report" &&
                          effectiveEvidence.some(
                            (item) => item.id === e.event_id,
                          ) && (
                            <button
                              className="secondary"
                              disabled={busy}
                              onClick={() =>
                                setReportTarget({
                                  goalId: e.goal_id,
                                  nodeId: e.node_id,
                                  title: active.title,
                                  scope: e.scope,
                                  choices: [...new Set(e.scope.coverage)],
                                  oldId: e.event_id,
                                  note: e.note,
                                  at: e.occurred_at,
                                })
                              }
                            >
                              更正这条自述
                            </button>
                          )}
                      </div>
                    ))}
                </div>
              </aside>
            )}
          </main>
          {history && (
            <aside className="server-history">
              <div className="server-row">
                <h2>地图历史</h2>
                <button
                  className="icon-button"
                  aria-label="关闭历史"
                  onClick={() => setHistory(false)}
                >
                  <X size={18} />
                </button>
              </div>
              {versions.map((v) => (
                <div className="server-row" key={v.graph_version}>
                  <span>版本 {v.graph_version}</span>
                  <button
                    className="secondary"
                    disabled={
                      busy ||
                      jobRunning ||
                      v.graph_version === goal?.graph_version
                    }
                    onClick={() =>
                      void run(() => queue("rollback", v.graph_version))
                    }
                  >
                    提出回退
                  </button>
                </div>
              ))}
              <small>回退保留学习记录</small>
            </aside>
          )}
        </>
      )}
      {(creating || preview) && (
        <div className="server-overlay">
          <section
            className="server-dialog"
            role="dialog"
            aria-modal="true"
            aria-label={creating ? "新学习目标" : "审阅候选"}
          >
            <button
              className="icon-button server-detail-close"
              aria-label="关闭对话框"
              disabled={busy}
              onClick={() => {
                setCreating(false);
                setPreview(null);
              }}
            >
              <X size={18} />
            </button>
            {creating ? (
              <>
                <h2>你想学什么？</h2>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void run(async () => {
                      const spec: GoalInput = {
                        title: title.trim(),
                        domain: "用户自定义",
                        purpose: purpose.trim(),
                        current_level: level.trim(),
                        boundary: {
                          included_topics: [boundary.trim()],
                          excluded_topics: [],
                          target_depth: "application",
                          notes: "",
                        },
                        explanation_preference: "由用户在学习过程中选择",
                      };
                      const g = await api.write<GoalSpec>("/goals", spec);
                      const list = await api.read<GoalSpec[]>("/goals");
                      setGoals(list);
                      await loadGoal(g.goal_id, true);
                      setCreating(false);
                    });
                  }}
                >
                  <label>
                    学习目标
                    <input
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      required
                    />
                  </label>
                  <label>
                    当前水平
                    <input
                      value={level}
                      onChange={(e) => setLevel(e.target.value)}
                      required
                    />
                  </label>
                  <label>
                    应用目的
                    <input
                      value={purpose}
                      onChange={(e) => setPurpose(e.target.value)}
                      required
                    />
                  </label>
                  <label>
                    学习范围
                    <textarea
                      value={boundary}
                      onChange={(e) => setBoundary(e.target.value)}
                      required
                    />
                  </label>
                  <button
                    className="primary"
                    disabled={
                      busy ||
                      ![title, level, purpose, boundary].every((v) => v.trim())
                    }
                  >
                    保存目标
                  </button>
                </form>
              </>
            ) : (
              preview && (
                <>
                  <h2>审阅候选</h2>
                  <JobOutcome
                    job={jobHistory.find(
                      (j) => j.result_patch_id === preview.patch_id,
                    )}
                    busy={busy || jobRunning}
                    onRetry={
                      preview.kind === "initial" && !goal?.graph_version
                        ? () => {
                            setPreview(null);
                            void run(() => queue("initial"));
                          }
                        : undefined
                    }
                  />
                  <p>{preview.reason}</p>
                  {candidateReview && (
                    <CandidateReview
                      patch={preview}
                      review={candidateReview}
                      onReviewUpdated={(summary) =>
                        setPreview({ ...preview, review_summary: summary })
                      }
                    />
                  )}
                  {!previewVerified && (
                    <p role="status">
                      {preview.status === "proposed"
                        ? "候选待复核或基准版本已变化，可预览或否决"
                        : "此候选已处理，仅供查看。"}
                    </p>
                  )}
                  <label className="server-ack">
                    <input
                      type="checkbox"
                      checked={ack}
                      disabled={busy || !previewVerified}
                      onChange={(e) => setAck(e.target.checked)}
                    />
                    我已阅读候选及来源提示
                  </label>
                  <div className="server-row">
                    <button
                      className="secondary"
                      disabled={busy || preview.status !== "proposed"}
                      onClick={() => void run(() => decide(false))}
                    >
                      否决候选
                    </button>
                    <button
                      className="primary"
                      disabled={
                        busy ||
                        !previewVerified ||
                        (!ack && !!preview.warnings.length)
                      }
                      onClick={() => void run(() => decide(true))}
                    >
                      接受变更
                    </button>
                  </div>
                </>
              )
            )}
          </section>
        </div>
      )}
      {reportTarget && (
        <SelfReportDialog
          target={reportTarget}
          busy={busy}
          error={error}
          canRetry={Boolean(retry.current)}
          onClose={() => setReportTarget(null)}
          onRetry={async () =>
            Boolean(retry.current && (await run(retry.current, true)))
          }
          onSave={async (body) =>
            Boolean(
              await run(async () => {
                await api.write("/learner-events", body);
                await loadEvents();
                setNote("");
                setNotice(
                  body.supersedes_event_id
                    ? "学习自述已更正，原记录保留"
                    : "学习自述已保存",
                );
              }),
            )
          }
        />
      )}
    </div>
  );
}
export default function ServerWorkspace(props: { onClose: () => void }) {
  return (
    <ReactFlowProvider>
      <Workspace {...props} />
    </ReactFlowProvider>
  );
}
