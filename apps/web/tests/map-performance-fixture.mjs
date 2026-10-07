// Synthetic scale fixtures. No real account, resources or learning evidence.
export function layoutFixture(size, shape = "details") {
  const nodes = [{ id: "synthetic-root", kind: "goal" }],
    edges = [];
  for (let i = 1; i < size; i++) {
    const detail =
      shape === "details" && i > Math.max(8, Math.floor(size * 0.08));
    const id = "synthetic-node-" + i;
    const parent = detail
      ? "synthetic-node-" + (1 + (i % Math.max(1, Math.floor(size * 0.08))))
      : undefined;
    nodes.push({
      id,
      kind: detail ? "detail" : "foundation",
      ...(parent ? { parent } : {}),
    });
    edges.push({
      id: "synthetic-edge-" + i,
      source: detail ? parent : id,
      target: detail
        ? id
        : shape === "chain" && i > 1
          ? "synthetic-node-" + (i - 1)
          : "synthetic-root",
      relation: detail ? "composition" : "prerequisite",
      requirement: "required",
      prerequisite_group: null,
    });
  }
  return { nodes, edges };
}
export function accountFixture(size) {
  const layout = layoutFixture(size);
  const goal = {
    goal_id: "synthetic-scale-goal",
    goal_version: 1,
    graph_version: 1,
    status: "confirmed",
    confirmed_at: "2026-10-06T00:00:00Z",
    spec: {
      title: "合成大图目标",
      domain: "测试",
      purpose: "性能测量",
      current_level: "合成基础",
      explanation_preference: "举例",
      boundary: {
        included_topics: ["合成知识"],
        excluded_topics: [],
        target_depth: "application",
        notes: "性能测试",
      },
    },
  };
  const graph = {
    goal_id: goal.goal_id,
    goal_version: 1,
    graph_version: 1,
    nodes: layout.nodes.map((n, i) => ({
      node_id: n.id,
      title: i ? "合成知识 " + i : goal.spec.title,
      kind: n.kind,
      description: "仅用于规模测量",
      scope: {
        capability_id: null,
        coverage: ["合成范围 " + i],
        depth: "basic",
        context: "性能测量",
      },
      evidence_refs: [],
    })),
    edges: layout.edges.map((e) => ({
      edge_id: e.id,
      source_id: e.source,
      target_id: e.target,
      relation: e.relation,
      requirement: e.requirement,
      prerequisite_group: null,
      evidence_refs: [],
    })),
    sources: [],
    content_status: "mock",
    warnings: ["合成性能图"],
  };
  return { goal, graph };
}
