type Item = {
  id: string;
  kind: "foundation" | "topic" | "goal" | "application" | "detail";
  parent?: string;
};
type Relation = { source: string; target: string; relation: string };
type Point = { x: number; y: number };
const jitter = (id: string) =>
  ([...id].reduce((value, ch) => (value * 31 + ch.charCodeAt(0)) >>> 0, 17) %
    37) -
  18;
/** A deterministic atlas around goals; graph relations stay untouched. Handles disconnected nodes and cycles. */
export function organicLayout(
  nodes: Item[],
  edges: Relation[],
): Record<string, Point> {
  const positions: Record<string, Point> = {};
  const anchor =
    nodes.find((n) => n.kind === "goal") ??
    nodes.find((n) => n.kind !== "detail");
  if (!anchor) return positions;
  const center = { x: 600, y: 480 };
  positions[anchor.id] = center;
  const distance = new Map([[anchor.id, 0]]),
    queue = [anchor.id];
  for (let i = 0; i < queue.length; i++)
    for (const e of edges.filter(
      (e) => e.target === queue[i] && e.relation === "prerequisite",
    ))
      if (!distance.has(e.source)) {
        distance.set(e.source, (distance.get(queue[i]) ?? 0) + 1);
        queue.push(e.source);
      }
  const main = nodes.filter((n) => n.kind !== "detail" && n.id !== anchor.id);
  const applications = main.filter((n) => n.kind === "application");
  for (const n of main) {
    let angle: number, radius: number;
    const depth = distance.get(n.id);
    if (n.kind === "application") {
      const i = applications.indexOf(n);
      angle = -28 + i * 44 + jitter(n.id) * 0.25;
      radius = 400 + (i % 2) * 35;
    } else if (depth !== undefined) {
      const group = main.filter(
        (a) => distance.get(a.id) === depth && a.kind !== "application",
      );
      angle =
        -96 -
        Math.min(depth - 1, 4) * 25 +
        (group.indexOf(n) - (group.length - 1) / 2) * 37 +
        jitter(n.id) * 0.22;
      radius = 230 + Math.min(depth - 1, 5) * 110;
    } else {
      const peers = main.filter(
        (a) => !distance.has(a.id) && a.kind !== "application",
      );
      angle = 112 + peers.indexOf(n) * 43 + jitter(n.id) * 0.3;
      radius = 450 + Math.floor(peers.indexOf(n) / 5) * 230;
    }
    const a = (angle * Math.PI) / 180;
    positions[n.id] = {
      x: center.x + Math.cos(a) * radius,
      y: center.y + Math.sin(a) * radius,
    };
  }
  for (const n of nodes.filter((n) => n.kind === "detail")) {
    const parent =
      n.parent ??
      edges.find((e) => e.target === n.id && e.relation === "composition")
        ?.source;
    const siblings = nodes.filter(
      (s) =>
        s.kind === "detail" &&
        (s.parent ??
          edges.find((e) => e.target === s.id && e.relation === "composition")
            ?.source) === parent,
    );
    const index = siblings.indexOf(n),
      base = positions[parent ?? ""] ?? center;
    const angle = ((-78 + index * 68) * Math.PI) / 180,
      radius = 205 + Math.floor(index / 4) * 145;
    positions[n.id] = {
      x: base.x + Math.cos(angle) * radius,
      y: base.y + Math.sin(angle) * radius,
    };
  }
  // Separate nearby badges while keeping the goal fixed. Use bounded work for large graphs.
  for (let pass = 0; pass < 8; pass++)
    for (let i = 0; i < Math.min(nodes.length, 250); i++)
      for (let j = i + 1; j < Math.min(nodes.length, 250); j++) {
        const a = positions[nodes[i].id],
          b = positions[nodes[j].id];
        if (!a || !b) continue;
        const dx = b.x - a.x,
          dy = b.y - a.y,
          length = Math.hypot(dx, dy);
        if (length >= 205) continue;
        const nx = length ? dx / length : 1,
          ny = length ? dy / length : 0.3,
          step = (205 - length) * 0.5;
        if (nodes[i].id !== anchor.id) {
          a.x -= nx * step;
          a.y -= ny * step;
        }
        if (nodes[j].id !== anchor.id) {
          b.x += nx * step;
          b.y += ny * step;
        }
      }
  return positions;
}
