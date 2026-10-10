import type {
  GoalSpec,
  GraphPatch,
  LearnerEvent,
  SkillGraph,
  SkillNode,
  SkillEdge,
} from "../../../../../packages/contracts/api/contracts";

export const relationLabels = {
  prerequisite: "先修",
  composition: "章节",
  application: "发展与应用",
};
export type Change<T> = { id: string; before?: T; after?: T };
// Compare values, not JSON property order. Scope coverage is a set for identity.
function canonical(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === "object")
    return Object.fromEntries(
      Object.entries(value)
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([key, item]) => [
          key,
          key === "coverage" && Array.isArray(item)
            ? [...item].sort()
            : canonical(item),
        ]),
    );
  return value;
}
const equal = (a: unknown, b: unknown) =>
  JSON.stringify(canonical(a)) === JSON.stringify(canonical(b));
function changes<T>(
  before: Map<string, T>,
  after: Map<string, T>,
): Change<T>[] {
  return [...new Set([...before.keys(), ...after.keys()])].flatMap((id) => {
    const a = before.get(id),
      b = after.get(id);
    return equal(a, b) ? [] : [{ id, before: a, after: b }];
  });
}
export function safeSourceUrl(value: string): string | null {
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) &&
      !url.username &&
      !url.password
      ? url.href
      : null;
  } catch {
    return null;
  }
}
export function reviewCandidate(
  patch: GraphPatch,
  goal: GoalSpec | null | undefined,
  graph: SkillGraph | null | undefined,
  events: LearnerEvent[] = [],
) {
  const baseMatches = Boolean(
    goal &&
    goal.goal_id === patch.goal_id &&
    goal.goal_version === patch.base_goal_version &&
    goal.graph_version === patch.base_graph_version &&
    (patch.base_graph_version === 0
      ? !graph
      : graph?.goal_id === patch.goal_id &&
        graph.graph_version === patch.base_graph_version),
  );
  const blockers: string[] = [];
  if (patch.status !== "proposed") blockers.push("此候选已处理，不能再次接受");
  if (!baseMatches)
    blockers.push("目标或地图版本不一致，请获取最新数据后重新提出候选");
  if (patch.validation.structural !== "passed")
    blockers.push(
      patch.validation.structural === "pending"
        ? "结构待检查"
        : "结构检查未通过",
    );
  const reviewed =
    patch.review_summary?.status === "passed" &&
    patch.review_summary.authorized_for_publication !== false &&
    patch.review_summary.binding_valid;
  if (
    patch.validation.semantic === "failed" ||
    (patch.content_status === "mock"
      ? patch.validation.semantic !== "passed"
      : !reviewed)
  )
    blockers.push(
      patch.validation.semantic === "pending"
        ? "内容与来源仍待独立复核"
        : "内容复核未通过",
    );
  const referenceGraph = graph?.goal_id === patch.goal_id ? graph : null;
  const beforeNodes = new Map(
    (referenceGraph?.nodes ?? []).map((n) => [n.node_id, n]),
  );
  const beforeEdges = new Map(
    (referenceGraph?.edges ?? []).map((e) => [e.edge_id, e]),
  );
  const afterNodes = new Map(beforeNodes),
    afterEdges = new Map(beforeEdges);
  const projectionIssues: string[] = [];
  if (baseMatches)
    for (const op of patch.operations) {
      if (op.op === "add_node" || op.op === "update_node") {
        const present = afterNodes.has(op.value.node_id);
        if (
          (op.op === "add_node" && present) ||
          (op.op === "update_node" && !present)
        )
          projectionIssues.push(
            "候选节点身份与基准不一致：" + op.value.node_id,
          );
        else afterNodes.set(op.value.node_id, structuredClone(op.value));
      } else if (op.op === "add_edge") {
        if (afterEdges.has(op.value.edge_id))
          projectionIssues.push("候选关系身份重复：" + op.value.edge_id);
        else afterEdges.set(op.value.edge_id, structuredClone(op.value));
      } else if (op.op === "remove_node") {
        if (!afterNodes.delete(op.node_id))
          projectionIssues.push("要移除的节点不存在：" + op.node_id);
      } else if (!afterEdges.delete(op.edge_id))
        projectionIssues.push("要移除的关系不存在：" + op.edge_id);
    }
  if (baseMatches)
    for (const edge of afterEdges.values())
      if (!afterNodes.has(edge.source_id) || !afterNodes.has(edge.target_id))
        projectionIssues.push("关系端点缺失：" + edge.edge_id);
  blockers.push(...projectionIssues);
  // An incomplete projection is never shown as the resulting map.
  const comparable = baseMatches && projectionIssues.length === 0;
  const nodeChanges = comparable ? changes(beforeNodes, afterNodes) : [];
  const edgeChanges = comparable ? changes(beforeEdges, afterEdges) : [];
  const records = events.filter((e) => e.goal_id === patch.goal_id);
  const impacted = nodeChanges
    .filter(
      (c) => c.before && (!c.after || !equal(c.before.scope, c.after.scope)),
    )
    .map((c) => ({
      ...c,
      records: records.filter((e) => e.node_id === c.id),
      reason: !c.after
        ? "节点移除，原记录保留在历史"
        : "范围发生变化，原证据不自动视为覆盖新范围",
    }));
  const sources = new Map(
    (referenceGraph?.sources ?? []).map((s) => [s.source_id, s]),
  );
  for (const source of patch.sources) sources.set(source.source_id, source);
  const refs = new Set(
    patch.operations.flatMap((op) =>
      "value" in op ? op.value.evidence_refs : [],
    ),
  );
  return {
    baseMatches,
    comparable,
    blockers,
    canAccept: blockers.length === 0,
    nodeChanges,
    edgeChanges,
    impacted,
    beforeNodes,
    beforeEdges,
    afterNodes,
    afterEdges,
    records,
    unaligned: records.filter((e) => e.node_id === null),
    sources: [...sources.values()],
    unresolvedRefs: [...refs].filter((ref) => !sources.has(ref)),
    counts: {
      added: nodeChanges.filter((c) => !c.before).length,
      updated: nodeChanges.filter((c) => c.before && c.after).length,
      removed: nodeChanges.filter((c) => !c.after).length,
      edgesAdded: edgeChanges.filter((c) => !c.before).length,
      edgesUpdated: edgeChanges.filter((c) => c.before && c.after).length,
      edgesRemoved: edgeChanges.filter((c) => !c.after).length,
    },
  };
}
export type CandidateReview = ReturnType<typeof reviewCandidate>;
export const changeLabel = <T>(change: Change<T>) =>
  !change.before ? "新增" : !change.after ? "移除" : "修改";
export const nodeTitle = (nodes: Map<string, SkillNode>, id: string) =>
  nodes.get(id)?.title ?? id;
export function edgeDescription(
  edge: SkillEdge,
  nodes: Map<string, SkillNode>,
) {
  const group = edge.prerequisite_group;
  return `${nodeTitle(nodes, edge.source_id)} → ${nodeTitle(nodes, edge.target_id)} · ${relationLabels[edge.relation]} · ${edge.requirement === "optional" ? "可选" : "必需"}${group ? ` · 组 ${group.group_id}（${group.rule === "any" ? "任选其一" : "全部满足"}）` : ""}`;
}
