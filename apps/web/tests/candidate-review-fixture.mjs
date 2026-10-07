// Synthetic HTTP/UI fixture. No real learner, model or source fetching.
export const scope = {
  capability_id: "synthetic-capability",
  coverage: ["变量", "函数"],
  depth: "basic",
  context: "合成示例",
};
const node = (id, title, kind = "topic") => ({
  node_id: id,
  title,
  kind,
  description: title + "的合成说明",
  scope: structuredClone(scope),
  evidence_refs: ["synthetic-source"],
});
const edge = (id, source, target, relation = "prerequisite") => ({
  edge_id: id,
  source_id: source,
  target_id: target,
  relation,
  requirement: "required",
  prerequisite_group:
    relation === "prerequisite" ? { group_id: "group-one", rule: "any" } : null,
  evidence_refs: ["synthetic-source"],
});
export const goal = {
  goal_id: "synthetic-review-goal",
  goal_version: 2,
  graph_version: 1,
  status: "confirmed",
  confirmed_at: "2026-10-06T00:00:00Z",
  spec: {
    title: "合成编程目标",
    domain: "编程",
    purpose: "练习",
    current_level: "基础",
    explanation_preference: "举例",
    boundary: {
      included_topics: ["编程"],
      excluded_topics: [],
      target_depth: "application",
      notes: "合成",
    },
  },
};
export const graph = {
  goal_id: goal.goal_id,
  goal_version: 1,
  graph_version: 1,
  nodes: [
    node("foundation", "编程基础", "foundation"),
    node("goal-node", "合成编程目标", "goal"),
    node("legacy", "旧知识点", "detail"),
  ],
  edges: [
    edge("prereq", "foundation", "goal-node"),
    edge("legacy-edge", "goal-node", "legacy", "composition"),
  ],
  sources: [
    {
      source_id: "synthetic-source",
      title: "合成官方来源",
      url: "https://example.com/synthetic",
      verification_status: "reachable",
      checked_at: "2026-10-06T00:00:00Z",
    },
  ],
  content_status: "sourced",
  warnings: [],
};
export const patch = {
  patch_id: "synthetic-review-patch",
  goal_id: goal.goal_id,
  base_goal_version: 2,
  base_graph_version: 1,
  kind: "expand",
  status: "proposed",
  operations: [
    {
      op: "update_node",
      value: {
        ...structuredClone(graph.nodes[0]),
        title: "编程基础与实践",
        scope: { ...scope, depth: "application" },
      },
    },
    { op: "remove_edge", edge_id: "legacy-edge" },
    { op: "remove_node", node_id: "legacy" },
    { op: "add_node", value: node("detail", "函数练习", "detail") },
    {
      op: "add_edge",
      value: edge("detail-edge", "goal-node", "detail", "composition"),
    },
    { op: "remove_edge", edge_id: "prereq" },
    {
      op: "add_edge",
      value: {
        ...structuredClone(graph.edges[0]),
        requirement: "optional",
        prerequisite_group: null,
      },
    },
  ],
  sources: [
    {
      source_id: "unsafe-source",
      title: "合成非法链接",
      url: "javascript:alert(1)",
      verification_status: "unverified",
      checked_at: null,
    },
  ],
  source_versions: [],
  node_mappings: [
    {
      old_goal_id: goal.goal_id,
      old_node_id: "legacy",
      new_node_id: "detail",
      relation: "refines",
      transfer_policy: "no_automatic_transfer",
    },
  ],
  reason: "合成局部细分与先修调整",
  validation: {
    structural: "passed",
    semantic: "pending",
    issues: ["合成来源待独立复核"],
  },
  content_status: "sourced",
  warnings: ["合成范围变化，请核对原记录"],
  orphaned_node_ids: ["legacy"],
  created_at: "2026-10-06T00:00:00Z",
};
const event = (id, nodeId, goalId = goal.goal_id) => ({
  event_id: id,
  goal_id: goalId,
  node_id: nodeId,
  scope: structuredClone(scope),
  kind: "self_report",
  note: "合成自述",
  occurred_at: "2026-10-06T00:00:00Z",
  recorded_at: "2026-10-06T00:00:00Z",
  supersedes_event_id: null,
  assessment: null,
});
export const events = [
  event("event-old", "foundation"),
  {
    ...event("event-correction", "foundation"),
    supersedes_event_id: "event-old",
  },
  event("event-legacy", "legacy"),
  event("event-unaligned", null),
  event("event-other", "foundation", "other-goal"),
];
