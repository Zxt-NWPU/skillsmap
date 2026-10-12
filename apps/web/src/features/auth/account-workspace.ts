import type {
  EventPage,
  GoalSpec,
  GraphPatch,
  GraphVersionBrief,
  Job,
  SkillGraph,
  ViewState,
  Scope,
  LearningAdvice,
} from "../../../../../packages/contracts/api/contracts";
import type { Goal, Skill, Workspace } from "../skill-map/skill-graph";
import { organicLayout } from "../skill-map/organic-layout";
import { reviewCandidate } from "../graph-changes/candidate-review";

export type AccountTree = {
  goal: GoalSpec;
  graph: SkillGraph | null;
  view: ViewState;
  patches: GraphPatch[];
  versions: GraphVersionBrief[];
  jobs: Job[];
  advice?: LearningAdvice;
};

// Only an Agent-owned, structurally valid current candidate is shown as a
// working draft. The formal graph/versions/exports remain untouched.
export function currentWorkingPatch(tree: AccountTree): GraphPatch | null {
  const jobs = tree.jobs.filter((j) => j.automatic && j.status === "succeeded" && j.result_patch_id);
  return [...tree.patches].sort((a,b) => b.created_at.localeCompare(a.created_at)).find((p) => p.status === "proposed" &&
    p.validation.structural === "passed" && p.validation.semantic !== "failed" &&
    p.base_goal_version === tree.goal.goal_version && p.base_graph_version === tree.goal.graph_version &&
    jobs.some((j) => j.result_patch_id === p.patch_id)) ?? null;
}
export function workingPatchId(tree: AccountTree | null | undefined) {
  return tree ? currentWorkingPatch(tree)?.patch_id ?? null : null;
}
export function workingGraph(tree: AccountTree): SkillGraph | null {
  const patch = currentWorkingPatch(tree);
  if (!patch) return tree.graph;
  const projected = reviewCandidate(patch, tree.goal, tree.graph);
  if (!projected.comparable) return tree.graph;
  return {goal_id: tree.goal.goal_id, goal_version: tree.goal.goal_version,
    graph_version: tree.goal.graph_version + 1, nodes: [...projected.afterNodes.values()],
    edges: [...projected.afterEdges.values()], sources: projected.sources,
    content_status: patch.content_status, warnings: patch.warnings};
}
// A title is never an evidence identity. Keep scope, goal and stable node ID together
// until an independently validated mapping explicitly permits evidence transfer.
export function evidenceKey(
  goalId: string,
  nodeId: string | null,
  scope: Scope,
) {
  return JSON.stringify([
    goalId,
    nodeId,
    scope.capability_id,
    [...scope.coverage].sort(),
    scope.depth,
    scope.context,
  ]);
}
export const emptyWorkspace: Workspace = {
  schemaVersion: 1,
  goals: [],
  activeGoalId: "",
  events: [],
  history: [],
};
export const emptyGoal: Goal = {
  id: "account-empty",
  title: "开始你的学习旅程",
  domain: "账号空间",
  purpose: "创建一个学习目标",
  level: "",
  boundary: "",
  version: 0,
  skills: [],
  links: [],
  snapshots: [],
};
// Only used as a safe UI context; never inserted into a graph, saved or exported.
export const emptySelection: Skill = {
  id: "",
  title: "选择一个知识点",
  subtitle: "",
  description: "",
  kind: "topic",
  scope: "",
  position: { x: 0, y: 0 },
  minutes: "",
};
export function displayWorkspace(
  trees: AccountTree[],
  events: EventPage["items"],
  activeId: string,
): Workspace {
  const goals = trees.map((tree): Goal => {
    const {goal, versions} = tree;
    const graph = workingGraph(tree);
    const positions = organicLayout(
      (graph?.nodes ?? []).map((n) => ({ id: n.node_id, kind: n.kind })),
      (graph?.edges ?? []).map((e) => ({
        source: e.source_id,
        target: e.target_id,
        relation: e.relation,
        requirement: e.requirement,
        prerequisite_group: e.prerequisite_group,
      })),
    );
    const parents = new Map<string, string>();
    for (const edge of graph?.edges ?? [])
      if (edge.relation === "composition" && !parents.has(edge.target_id))
        parents.set(edge.target_id, edge.source_id);
    return {
      id: goal.goal_id,
      title: goal.spec.title,
      domain: goal.spec.domain,
      purpose: goal.spec.purpose,
      level: goal.spec.current_level,
      boundary: goal.spec.boundary.notes,
      version: goal.graph_version,
      skills: (graph?.nodes ?? []).map((n) => ({
        id: n.node_id,
        title: n.title,
        subtitle: n.kind === "detail" ? "知识点" : "学习节点",
        description: n.description,
        kind: n.kind,
        scope: n.scope.coverage.join("、"),
        scopeDetails: n.scope,
        evidenceKey: evidenceKey(goal.goal_id, n.node_id, n.scope),
        position: positions[n.node_id] ?? { x: 0, y: 0 },
        minutes: "按你的节奏",
        parent: parents.get(n.node_id),
      })),
      links: (graph?.edges ?? []).map((e) => ({
        id: e.edge_id,
        source: e.source_id,
        target: e.target_id,
        relation: e.relation,
        requirement: e.requirement,
        prerequisite_group: e.prerequisite_group,
      })),
      // Summaries are display metadata, not full historical graphs. Rollback uses the API.
      snapshots: versions.map((v) => ({
        version: v.graph_version,
        skills: [],
        links: [],
        reason: "账号历史版本",
      })),
    };
  });
  const titles = new Map(
    goals.map((g) => [g.id, new Map(g.skills.map((n) => [n.id, n.title]))]),
  );
  return {
    schemaVersion: 1,
    goals,
    activeGoalId: activeId,
    events: events.map((e) => ({
      id: e.event_id,
      goalId: e.goal_id,
      nodeId: e.node_id ?? "",
      title:
        titles.get(e.goal_id)?.get(e.node_id ?? "") ??
        (e.scope.coverage.join("、") || "历史学习记录"),
      scope: e.scope.coverage.join("、"),
      scopeDetails: e.scope,
      evidenceKey: evidenceKey(e.goal_id, e.node_id, e.scope),
      coverage: e.assessment?.coverage.join("、"),
      type: e.kind === "self_report" ? "self-report" : "check",
      supersedesEventId: e.supersedes_event_id,
      gradingMode: e.assessment?.grading_mode,
      result:
        e.assessment?.result === "inconclusive"
          ? undefined
          : e.assessment?.result === "passed" &&
            e.assessment.grading_mode !== "mock" &&
            e.assessment.independence === "independent" &&
            e.scope.coverage.length > 0 &&
            e.scope.coverage.every((part) =>
              e.assessment?.coverage.includes(part),
            ),
      note: e.note,
      at: e.occurred_at,
    })),
    history: trees.flatMap((t) =>
      t.versions.map((v) => ({
        id: `${t.goal.goal_id}:${v.graph_version}`,
        goalId: t.goal.goal_id,
        text: `图 v${v.graph_version} · 已发布的账号地图`,
        at: v.created_at,
      })),
    ),
  };
}
