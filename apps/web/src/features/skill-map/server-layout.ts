import type { SkillGraph } from "../../../../../packages/contracts/api/contracts";
/** Existing layered display, with adjacency/group indices instead of per-node scans. */
export function serverLayout(
  graph: SkillGraph,
): Record<string, { x: number; y: number }> {
  const main = graph.nodes.filter((n) => n.kind !== "detail"),
    ids = new Set(main.map((n) => n.node_id));
  const indegree = new Map(main.map((n) => [n.node_id, 0])),
    outgoing = new Map<string, string[]>();
  const parents = new Map<string, string>(),
    children = new Map<string, string[]>();
  for (const edge of graph.edges) {
    if (edge.relation === "composition") {
      if (!parents.has(edge.target_id))
        parents.set(edge.target_id, edge.source_id);
      const group = children.get(edge.source_id) ?? [];
      group.push(edge.target_id);
      children.set(edge.source_id, group);
    } else if (ids.has(edge.source_id) && ids.has(edge.target_id)) {
      indegree.set(edge.target_id, (indegree.get(edge.target_id) ?? 0) + 1);
      const group = outgoing.get(edge.source_id) ?? [];
      group.push(edge.target_id);
      outgoing.set(edge.source_id, group);
    }
  }
  const level = new Map(main.map((n) => [n.node_id, 0])),
    queue = main
      .filter((n) => indegree.get(n.node_id) === 0)
      .map((n) => n.node_id),
    visited = new Set<string>();
  for (let i = 0; i < queue.length; i++) {
    const id = queue[i];
    visited.add(id);
    for (const target of outgoing.get(id) ?? []) {
      level.set(
        target,
        Math.max(level.get(target) ?? 0, (level.get(id) ?? 0) + 1),
      );
      const remaining = (indegree.get(target) ?? 1) - 1;
      indegree.set(target, remaining);
      if (remaining === 0) queue.push(target);
    }
  }
  for (const n of main)
    if (!visited.has(n.node_id))
      level.set(
        n.node_id,
        { foundation: 0, topic: 1, goal: 3, application: 4, detail: 0 }[n.kind],
      );
  const groups = new Map<number, string[]>(),
    indices = new Map<string, number>();
  for (const n of main) {
    const l = level.get(n.node_id) ?? 0,
      group = groups.get(l) ?? [];
    indices.set(n.node_id, group.length);
    group.push(n.node_id);
    groups.set(l, group);
  }
  const positions: Record<string, { x: number; y: number }> = {};
  for (const n of main) {
    const l = level.get(n.node_id) ?? 0;
    positions[n.node_id] = {
      x: l * 330,
      y:
        ((indices.get(n.node_id) ?? 0) -
          ((groups.get(l)?.length ?? 1) - 1) / 2) *
          210 +
        220,
    };
  }
  const childIndices = new Map<string, Map<string, number>>();
  for (const [parent, group] of children) {
    const lookup = new Map<string, number>();
    group.forEach((id, i) => {
      if (!lookup.has(id)) lookup.set(id, i);
    });
    childIndices.set(parent, lookup);
  }
  for (const n of graph.nodes.filter((n) => n.kind === "detail")) {
    const parent = parents.get(n.node_id),
      index = Math.max(0, childIndices.get(parent ?? "")?.get(n.node_id) ?? -1),
      base = positions[parent ?? ""] ?? { x: 660, y: 220 };
    positions[n.node_id] = {
      x: base.x + ((index % 3) - 1) * 180,
      y: base.y + 380 + Math.floor(index / 3) * 230,
    };
  }
  return positions;
}
