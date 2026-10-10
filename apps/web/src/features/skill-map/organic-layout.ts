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
/** Deterministic display coordinates. Index relations once; never modify the graph. */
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
  positions[anchor.id] = { ...center };
  const incoming = new Map<string, string[]>(),
    parents = new Map<string, string>();
  for (const edge of edges) {
    if (edge.relation === "prerequisite") {
      const list = incoming.get(edge.target) ?? [];
      list.push(edge.source);
      incoming.set(edge.target, list);
    }
    if (edge.relation === "composition" && !parents.has(edge.target))
      parents.set(edge.target, edge.source);
  }
  const distance = new Map([[anchor.id, 0]]),
    queue = [anchor.id];
  for (let i = 0; i < queue.length; i++)
    for (const source of incoming.get(queue[i]) ?? [])
      if (!distance.has(source)) {
        distance.set(source, (distance.get(queue[i]) ?? 0) + 1);
        queue.push(source);
      }
  const main = nodes.filter((n) => n.kind !== "detail" && n.id !== anchor.id);
  const applications: Item[] = [],
    peers: Item[] = [],
    groups = new Map<number, Item[]>(),
    indices = new Map<string, number>();
  for (const n of main) {
    const depth = distance.get(n.id);
    const group =
      n.kind === "application"
        ? applications
        : depth === undefined
          ? peers
          : (groups.get(depth) ?? []);
    indices.set(n.id, group.length);
    group.push(n);
    if (depth !== undefined && n.kind !== "application")
      groups.set(depth, group);
  }
  for (const n of main) {
    let angle: number, radius: number;
    const depth = distance.get(n.id),
      index = indices.get(n.id)!;
    if (n.kind === "application") {
      angle = -28 + index * 44 + jitter(n.id) * 0.25;
      radius = 400 + (index % 2) * 35;
    } else if (depth !== undefined) {
      const group = groups.get(depth)!;
      angle =
        -96 -
        Math.min(depth - 1, 4) * 25 +
        (index - (group.length - 1) / 2) * 37 +
        jitter(n.id) * 0.22;
      radius = 230 + Math.min(depth - 1, 5) * 110;
    } else {
      const ring = Math.floor(index / 8);
      const count = Math.min(8, peers.length - ring * 8);
      angle = -145 + (index % 8) * (270 / Math.max(count, 1)) + jitter(n.id) * 0.3;
      radius = 420 + ring * 260;
    }
    const a = (angle * Math.PI) / 180;
    positions[n.id] = {
      x: center.x + Math.cos(a) * radius,
      y: center.y + Math.sin(a) * radius,
    };
  }
  const details = nodes.filter((n) => n.kind === "detail"),
    siblingCounts = new Map<string | undefined, number>();
  for (const n of details) {
    const parent = n.parent ?? parents.get(n.id),
      index = siblingCounts.get(parent) ?? 0;
    siblingCounts.set(parent, index + 1);
    const base = positions[parent ?? ""] ?? center,
      angle = ((-78 + index * 68) * Math.PI) / 180,
      radius = 205 + Math.floor(index / 4) * 145;
    positions[n.id] = {
      x: base.x + Math.cos(angle) * radius,
      y: base.y + Math.sin(angle) * radius,
    };
  }
  const separate = (i: number, j: number) => {
    const a = positions[nodes[i].id],
      b = positions[nodes[j].id];
    if (!a || !b) return;
    const dx = b.x - a.x,
      dy = b.y - a.y,
      length = Math.hypot(dx, dy);
    if (length >= 205) return;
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
  };
  if (nodes.length <= 250) {
    // Preserve small-map coordinates and pair order.
    for (let pass = 0; pass < 8; pass++)
      for (let i = 0; i < nodes.length; i++)
        for (let j = i + 1; j < nodes.length; j++) separate(i, j);
  } else {
    // Bound collision work per node; dense clusters may still overlap.
    for (let pass = 0; pass < 2; pass++) {
      const cells = new Map<string, number[]>();
      for (let i = 0; i < nodes.length; i++) {
        const p = positions[nodes[i].id];
        if (!p) continue;
        const key = `${Math.floor(p.x / 205)},${Math.floor(p.y / 205)}`;
        const list = cells.get(key) ?? [];
        list.push(i);
        cells.set(key, list);
      }
      for (let i = 0; i < nodes.length; i++) {
        const p = positions[nodes[i].id];
        if (!p) continue;
        const x = Math.floor(p.x / 205),
          y = Math.floor(p.y / 205);
        let checked = 0;
        neighbours: for (let dx = -1; dx <= 1; dx++)
          for (let dy = -1; dy <= 1; dy++) {
            const list = cells.get(`${x + dx},${y + dy}`) ?? [];
            // Cell indices are sorted: skip earlier nodes without scanning a dense cell.
            let low = 0,
              high = list.length;
            while (low < high) {
              const mid = (low + high) >>> 1;
              if (list[mid] <= i) low = mid + 1;
              else high = mid;
            }
            for (let at = low; at < list.length; at++) {
              const j = list[at];
              separate(i, j);
              if (++checked >= 16) break neighbours;
            }
          }
      }
    }
  }
  return positions;
}
