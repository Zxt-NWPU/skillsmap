import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type {
  AuthSession,
  EventPage,
  GoalInput,
  LearningAdvice,
  GoalSpec,
  GraphPatch,
  Job,
  SkillGraph,
  ViewState,
  GraphVersionBrief,
  SelfReportRequest,
  GoalMemoryImpact,
} from "../../../../../packages/contracts/api/contracts";
import {
  BusinessClient,
  BusinessError,
} from "../../shared/api/business-client";
import { displayWorkspace, workingPatchId, type AccountTree } from "./account-workspace";

const MODE_KEY = "skillsmap.ui.data-mode.v1";
function preferredMode() {
  try {
    return (
      new URLSearchParams(window.location.search).get("start") === "account" ||
      localStorage.getItem(MODE_KEY) === "account"
    );
  } catch {
    return false;
  }
}
export default function useAccountWorkspace() {
  const [api] = useState(() => new BusinessClient());
  // View preferences have their own request keys and never block Agent work.
  const [viewApi] = useState(() => new BusinessClient());
  const [active, setActive] = useState(preferredMode);
  const [session, setSession] = useState<AuthSession | null>(null);
  const [trees, setTrees] = useState<AccountTree[]>([]);
  const [events, setEvents] = useState<EventPage["items"]>([]);
  const [goalId, setGoalId] = useState("");
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const [preview, setPreview] = useState<GraphPatch | null>(null);
  const [restore, setRestore] = useState(0);
  const [dataRevision,setDataRevision]=useState(0);
  const treesRef = useRef(trees);
  treesRef.current = trees;
  const epoch = useRef(0),
    selected = useRef(""),
    locked = useRef(false),
    retryAction = useRef<(() => Promise<void>) | null>(null),
    operation = useRef("");
  const owner = useRef("");
  const newGoalContext = useRef(false);
  const rememberGoal = (id: string) => {
    try {
      if (owner.current)
        localStorage.setItem(`skillsmap.ui.account-goal.${owner.current}`, id);
    } catch {
      /* Opaque navigation preference only. */
    }
  };
  const changeMode = (next: boolean) => {
    setActive(next);
    try {
      localStorage.setItem(MODE_KEY, next ? "account" : "guest");
    } catch {
      /* UI preference only. */
    }
  };
  const clear = useCallback(() => {
    epoch.current++;
    setTrees([]);
    setEvents([]);
    setGoalId("");
    selected.current = "";
    newGoalContext.current = false;
    setPreview(null);
    retryAction.current = null;
  }, []);
  const load = useCallback(
    async (preferred?: string, restoreView = false) => {
      const ticket = epoch.current;
      const list = await api.read<GoalSpec[]>("/goals");
      const bundles = await Promise.all(
        list.map(async (goal) => {
          const [graph, view, patches, versions, jobs, advice] = await Promise.all([
            goal.graph_version
              ? api.read<SkillGraph>(`/goals/${goal.goal_id}/graph`)
              : Promise.resolve(null),
            api.read<ViewState>(`/goals/${goal.goal_id}/view-state`),
            api.read<GraphPatch[]>(`/goals/${goal.goal_id}/patch-proposals`),
            api.read<GraphVersionBrief[]>(
              `/goals/${goal.goal_id}/graph-versions`,
            ),
            api.read<Job[]>(`/goals/${goal.goal_id}/jobs`),
            api.read<LearningAdvice>(`/goals/${goal.goal_id}/learning-advice`),
          ]);
          if (graph && graph.graph_version !== goal.graph_version)
            throw new Error("地图已在其他窗口更新，请获取最新数据");
          if (advice.goal_version!==goal.goal_version || advice.graph_version!==goal.graph_version)
            throw new Error("学习建议依据的目标或图已更新，请获取最新数据");
          return { goal, graph, view, patches, versions, jobs, advice };
        }),
      );
      const records: EventPage["items"] = [];
      let cursor: string | null = null;
      do {
        const page: EventPage = await api.read(
          "/learner-events" +
            (cursor ? "?cursor=" + encodeURIComponent(cursor) : ""),
        );
        records.push(...page.items);
        cursor = page.next_cursor;
      } while (cursor);
      if (ticket !== epoch.current) return;
      const freshContext = preferred === "__new__" || (newGoalContext.current && !preferred);
      const id = freshContext ? "" :
        list.find((g) => g.goal_id === (preferred ?? selected.current))
          ?.goal_id ??
        list[0]?.goal_id ??
        "";
      selected.current = id;
      newGoalContext.current = freshContext;
      setGoalId(id);
      setTrees(bundles);
      setEvents(records);
      setDataRevision(n=>n+1);
      rememberGoal(freshContext ? "__new__" : id);
      if (restoreView) setRestore((v) => v + 1);
    },
    [api],
  );
  const fail = useCallback(
    (e: unknown) => {
      setError(e instanceof Error ? e.message : "操作失败");
      if (e instanceof BusinessError && e.detail?.code === "UNAUTHENTICATED") {
        clear();
        setSession(null);
      }
    },
    [clear],
  );
  const run = useCallback(
    async (action: () => Promise<void>, retrying = false) => {
      if (locked.current) return false;
      locked.current = true;
      setBusy(true);
      setError("");
      setNotice("");
      if (!retrying) operation.current = crypto.randomUUID();
      api.beginOperation(operation.current);
      retryAction.current = action;
      try {
        await action();
        api.completeOperation();
        retryAction.current = null;
        return true;
      } catch (e) {
        fail(e);
        if (e instanceof BusinessError && e.detail && !e.detail.retryable)
          retryAction.current = null;
        return false;
      } finally {
        locked.current = false;
        setBusy(false);
      }
    },
    [api, fail],
  );
  const connect = useCallback(async () => {
    const fresh = await api.session();
    setSession(fresh);
    if (fresh.user) {
      if (owner.current && owner.current !== fresh.user.user_id) clear();
      owner.current = fresh.user.user_id;
      let preferred = selected.current;
      try {
        preferred ||=
          localStorage.getItem(`skillsmap.ui.account-goal.${owner.current}`) ??
          "";
      } catch {
        /* Preference is optional. */
      }
      await load(preferred, true);
    } else clear();
  }, [api, load, clear]);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 6000);
    return () => clearTimeout(timer);
  }, [notice]);
  useEffect(() => {
    if (preferredMode()) void run(connect);
    return () => {
      epoch.current++;
    };
  }, [connect, run]);
  const tree = trees.find((t) => t.goal.goal_id === goalId);
  const workspace = useMemo(
    () => displayWorkspace(trees, events, goalId),
    [trees, events, goalId],
  );
  const pendingJob = trees
    .flatMap((t) => t.jobs)
    .find((j) => ["queued", "running"].includes(j.status));
  useEffect(() => {
    if (!active || !pendingJob || error || busy) return;
    const ticket = epoch.current;
    const timer = setTimeout(() => {
      void api
        .read<Job>(`/jobs/${pendingJob.job_id}`)
        .then(async (job) => {
          if (ticket !== epoch.current) return;
          if (["succeeded", "degraded"].includes(job.status)) {
            await load();
            if (ticket !== epoch.current) return;
            setNotice(
              job.status === "degraded"
                ? "仅保留目标骨架，请查看原因"
                : job.automatic ? (job.automatic_publication === "published" ? "地图已更新" : "地图已更新") : "候选已准备好，仍需审阅",
            );
            if (!job.automatic && job.goal_id === selected.current && job.result_patch_id) {
              const p = await api.read<GraphPatch>(
                `/patches/${job.result_patch_id}`,
              );
              if (ticket === epoch.current && p.goal_id === selected.current)
                setPreview(p);
            }
          } else if (
            ["failed", "needs_input", "cancelled"].includes(job.status)
          ) {
            await load();
            if (!job.automatic && job.status !== "cancelled") setError(
              job.error?.message ?? "任务需要补充信息，请查看候选或修改目标",
            );
          } else
            setTrees((current) =>
              current.map((t) => ({
                ...t,
                jobs: t.jobs.map((j) => (j.job_id === job.job_id ? job : j)),
              })),
            );
        })
        .catch((e) => {
          if (ticket === epoch.current) fail(e);
        });
    }, 800);
    return () => clearTimeout(timer);
  }, [active, pendingJob, error, busy, api, load, fail]);
  async function queueFor(
    g: GoalSpec,
    kind: "initial" | "expand" | "manual" | "rollback",
    nodeId: string | null,
    instruction: string,
    target: number | null,
  ) {
    const ticket = epoch.current;
    const base = {
      base_goal_version: g.goal_version,
      base_graph_version: g.graph_version,
    };
    const job = await api.write<Job>(
      `/goals/${g.goal_id}/` +
        (kind === "initial" ? "generation-jobs" : "patch-proposals"),
      kind === "initial"
        ? base
        : {
            ...base,
            kind,
            node_id: nodeId,
            instruction,
            source_goal_id: null,
            target_graph_version: target,
            working_patch_id: workingPatchId(treesRef.current.find(t => t.goal.goal_id === g.goal_id)),
          },
    );
    await load(g.goal_id);
    // Small offline/mock jobs can finish before the first list refresh. Do not
    // depend on ever observing a queued/running row to display their result.
    const latest = await api.read<Job>(`/jobs/${job.job_id}`);
    if (ticket !== epoch.current) return;
    if (
      ["succeeded", "degraded"].includes(latest.status) &&
      latest.result_patch_id
    ) {
      const p = await api.read<GraphPatch>(
        `/patches/${latest.result_patch_id}`,
      );
      if (ticket === epoch.current && p.goal_id === selected.current)
        setPreview(p);
      setNotice(
        latest.status === "degraded"
          ? "仅保留目标骨架，请查看原因"
          : "候选已准备好，仍需审阅",
      );
    } else if (["failed", "needs_input", "cancelled"].includes(latest.status))
      setError(latest.error?.message ?? "任务需要补充信息");
    else setNotice(`候选任务已提交（${latest.status}）`);
  }
  const saveViewAutomatically = useCallback(async (id: string, state: ViewState) => {
    const ticket = epoch.current, userId = owner.current;
    const current = () => ticket === epoch.current && userId === owner.current && id === selected.current;
    const fresh = await viewApi.session();
    if (!current() || !userId || fresh.user?.user_id !== userId) return null;
    let version = treesRef.current.find(t => t.goal.goal_id === id)?.view.view_version;
    if (version === undefined) return null;
    viewApi.beginOperation(crypto.randomUUID());
    let saved: ViewState;
    try {
      const write = () => viewApi.write<ViewState>(`/goals/${id}/view-state`, {
        base_view_version: version, state: {...state, view_version: version},
      }, "PUT");
      try { saved = await write(); }
      catch (error) {
        if (!(error instanceof BusinessError) || error.detail?.code !== "VERSION_CONFLICT" || !current()) throw error;
        const latest = await viewApi.read<ViewState>(`/goals/${id}/view-state`);
        if (!current()) return null;
        version = latest.view_version;
        viewApi.beginOperation(crypto.randomUUID());
        saved = await write();
      }
      if (!current()) return null;
      setTrees(items => items.map(t => t.goal.goal_id === id && t.view.view_version <= saved.view_version
        ? {...t, view: saved} : t));
      return saved;
    } finally { viewApi.completeOperation(); }
  }, [viewApi]);
  return {
    active,
    session,
    trees,
    tree,
    events,
    goalId,
    busy,
    error,
    notice,
    preview,
    setPreview,
    restore,
    dataRevision,
    saveViewAutomatically,
    workspace,
    job: pendingJob,
    latestJob: tree?.jobs[0],
    currentJob: tree?.jobs.find((j) =>
      ["queued", "running"].includes(j.status),
    ),
    previewJob: tree?.jobs.find((j) => j.result_patch_id === preview?.patch_id),
    canRetry: Boolean(retryAction.current),
    retry: () => retryAction.current && run(retryAction.current, true),
    open: () => run(connect),
    enter: async () => {
      const ok = await run(connect);
      if (ok) changeMode(true);
      return ok;
    },
    guest: () => {
      if (locked.current) return;
      clear();
      changeMode(false);
      setError("");
      setNotice("");
    },
    authenticate: (
      mode: "register" | "login",
      username: string,
      password: string,
    ) =>
      run(async () => {
        clear();
        setSession(null);
        const fresh = await api.auth(mode, { username, password });
        owner.current = fresh.user?.user_id ?? "";
        setSession(fresh);
        await load(undefined, true);
        changeMode(true);
      }),
    logout: () =>
      run(async () => {
        setSession(await api.auth("logout"));
        clear();
        changeMode(false);
      }),
    goalMemoryImpact: (id: string) => api.read<GoalMemoryImpact>(`/goals/${id}/memory-impact`),
    mergeGoal: (sourceId: string) => run(async () => {
      const target = treesRef.current.find(t => t.goal.goal_id === selected.current);
      const source = treesRef.current.find(t => t.goal.goal_id === sourceId);
      if (!target || !source) throw new Error("地图已更新，请重新选择");
      const targetId = target.goal.goal_id;
      await api.write(`/goals/${targetId}/merge`, {
        base_goal_version:target.goal.goal_version, base_graph_version:target.goal.graph_version,
        working_patch_id:workingPatchId(target), source_goal_id:sourceId,
        source_goal_version:source.goal.goal_version, source_graph_version:source.goal.graph_version,
        source_working_patch_id:workingPatchId(source),
      });
      await load();
      if (selected.current === targetId) setNotice("地图已合并");
    }),
    deleteGoal: (id: string, impact?: GoalMemoryImpact, memoryHandling?: "keep_shared"|"delete") => run(async () => {
      const target=treesRef.current.find(t => t.goal.goal_id===id);
      if (!target) throw new Error("领域已更新，请刷新后重试");
      await api.write(`/goals/${id}`,{base_goal_version:impact?.goal_version ?? target.goal.goal_version,
        ...(impact ? {memory_handling:memoryHandling ?? "keep_shared",memory_versions:impact.memories} : {})},"DELETE");
      if (selected.current===id) {selected.current="";rememberGoal("");}
      await load();
    }),
    refresh: () =>
      run(async () => {
        await connect();
        setPreview(null);
        setNotice("账号数据已刷新");
      }),
    sync: () => run(() => load()),
    dismissFeedback: () => { setError(""); setNotice(""); },
    startNewGoal: () => {
      if (locked.current) return false;
      epoch.current++;
      newGoalContext.current = true;
      selected.current = "";
      rememberGoal("__new__");
      setGoalId("");
      setPreview(null);
      setError(""); setNotice("");
      setRestore(v => v + 1);
      return true;
    },
    cancelJob: (id: string) =>
      run(async () => {
        epoch.current++;
        await api.write<Job>(`/jobs/${id}/cancel`, {});
        await load();
        setNotice("任务已停止，地图与学习记录保留");
      }),
    loadGoal: (id: string) =>
      run(async () => {
        await load(id, true);
        setNotice("已切换学习目标");
      }),
    selectGoal: (id: string) => {
      if (locked.current) return;
      epoch.current++;
      newGoalContext.current = false;
      selected.current = id;
      rememberGoal(id);
      setGoalId(id);
      setPreview(null);
      setRestore((v) => v + 1);
    },
    leaveForAdvanced: () => {
      clear();
      setSession(null);
    },
    create: (spec: GoalInput) =>
      run(async () => {
        const g = await api.write<GoalSpec>("/goals", spec);
        await load(g.goal_id, true);
        setNotice("目标已保存，请确认边界后生成候选");
      }),
    revise: (spec: GoalInput, confirm = true) =>
      tree &&
      run(async () => {
        await api.write(
          `/goals/${tree.goal.goal_id}`,
          { base_goal_version: tree.goal.goal_version, spec, confirm },
          "PATCH",
        );
        await load();
        setPreview(null);
        setNotice("学习边界已确认；现有地图与记录保留");
      }),
    confirm: () =>
      tree &&
      run(async () => {
        const g = await api.write<GoalSpec>(
          `/goals/${tree.goal.goal_id}`,
          {
            base_goal_version: tree.goal.goal_version,
            spec: tree.goal.spec,
            confirm: true,
          },
          "PATCH",
        );
        await load();
        await queueFor(g, "initial", null, "", null);
      }),
    queue: (
      kind: "initial" | "expand" | "manual" | "rollback",
      nodeId: string | null = null,
      instruction = "请补充学习步骤",
      target: number | null = null,
    ) =>
      tree && run(() => queueFor(tree.goal, kind, nodeId, instruction, target)),
    decide: (accept: boolean, ack: boolean) =>
      tree &&
      preview &&
      run(async () => {
        await api.write(
          `/patches/${preview.patch_id}/${accept ? "accept" : "reject"}`,
          {
            base_goal_version: tree.goal.goal_version,
            base_graph_version: tree.goal.graph_version,
            acknowledge_warnings: ack,
          },
        );
        await load();
        setPreview(null);
        setNotice(
          accept ? "地图已更新，学习记录保留" : "已否决候选，正式地图保留",
        );
      }),
    report: (
      body: SelfReportRequest,
      conversationId?: string,
      actionId?: string,
    ) =>
      run(async () => {
        const path =
          conversationId && actionId
            ? `/agent-conversations/${conversationId}/actions/${actionId}/record-learning`
            : "/learner-events";
        await api.write(path, body);
        await load();
        setNotice(
          body.supersedes_event_id
            ? "学习自述已更正，原记录保留"
            : "学习自述已保存到账号",
        );
      }),
    saveView: (state: ViewState) =>
      tree &&
      run(async () => {
        await api.write(
          `/goals/${tree.goal.goal_id}/view-state`,
          {
            base_view_version: tree.view.view_version,
            state: { ...state, view_version: tree.view.view_version },
          },
          "PUT",
        );
        await load();
        setNotice("视图已保存到账号");
      }),
  };
}
