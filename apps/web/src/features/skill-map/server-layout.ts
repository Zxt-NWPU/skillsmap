import type { SkillGraph } from "../../../../../packages/contracts/api/contracts";
/** Layer prerequisite/application edges; composition details orbit below their parent. */
export function serverLayout(
  graph: SkillGraph,
): Record<string, { x: number; y: number }> {
  const main = graph.nodes.filter((n) => n.kind !== "detail"),
    ids = new Set(main.map((n) => n.node_id));
  const edges = graph.edges.filter(
    (e) =>
      e.relation !== "composition" &&
      ids.has(e.source_id) &&
      ids.has(e.target_id),
  );
  const indegree = new Map(
    main.map((n) => [
      n.node_id,
      edges.filter((e) => e.target_id === n.node_id).length,
    ]),
  );
  const level = new Map(main.map((n) => [n.node_id, 0])),
    queue = main
      .filter((n) => indegree.get(n.node_id) === 0)
      .map((n) => n.node_id),
    visited = new Set<string>();
  for (let i = 0; i < queue.length; i++) {
    const id = queue[i];
    visited.add(id);
    for (const edge of edges.filter((e) => e.source_id === id)) {
      level.set(
        edge.target_id,
        Math.max(level.get(edge.target_id) ?? 0, (level.get(id) ?? 0) + 1),
      );
      const remaining = (indegree.get(edge.target_id) ?? 1) - 1;
      indegree.set(edge.target_id, remaining);
      if (remaining === 0) queue.push(edge.target_id);
    }
  }
  for (const n of main)
    if (!visited.has(n.node_id))
      level.set(
        n.node_id,
        { foundation: 0, topic: 1, goal: 3, application: 4, detail: 0 }[n.kind],
      );
  const positions: Record<string, { x: number; y: number }> = {};
  for (const n of main) {
    const group = main.filter(
      (a) => level.get(a.node_id) === level.get(n.node_id),
    );
    positions[n.node_id] = {
      x: (level.get(n.node_id) ?? 0) * 330,
      y: (group.indexOf(n) - (group.length - 1) / 2) * 210 + 220,
    };
  }
  for (const n of graph.nodes.filter((n) => n.kind === "detail")) {
    const parent = graph.edges.find(
      (e) => e.relation === "composition" && e.target_id === n.node_id,
    )?.source_id;
    const siblings = graph.edges
      .filter((e) => e.relation === "composition" && e.source_id === parent)
      .map((e) => e.target_id);
    const index = Math.max(0, siblings.indexOf(n.node_id)),
      base = positions[parent ?? ""] ?? { x: 660, y: 220 };
    positions[n.node_id] = {
      x: base.x + ((index % 3) - 1) * 180,
      y: base.y + 380 + Math.floor(index / 3) * 230,
    };
  }
  return positions;
}
