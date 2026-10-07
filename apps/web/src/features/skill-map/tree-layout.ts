import type { Skill } from "./skill-graph";
const slots = [
  { x: 150, y: 0 },
  { x: 550, y: 0 },
  { x: 150, y: 240 },
  { x: 550, y: 240 },
  { x: 350, y: 490 },
  { x: 350, y: 760 },
  { x: 50, y: 1040 },
  { x: 350, y: 1040 },
  { x: 650, y: 1040 },
];
/** Preserve the existing tree geometry, resolving roots and siblings once. */
export function treeLayout(skills: Skill[]) {
  const roots = skills.filter((s) => s.kind !== "detail"),
    rootIndices = new Map(roots.map((s, i) => [s.id, i]));
  const siblingCounts = new Map<string | undefined, number>(),
    result: Record<string, { x: number; y: number }> = {};
  for (const s of skills) {
    const sibling = siblingCounts.get(s.parent) ?? 0;
    siblingCounts.set(s.parent, sibling + 1);
    const index = rootIndices.get(s.id);
    if (index !== undefined)
      result[s.id] = { ...(slots[index] ?? { x: 950, y: 1300 + index * 170 }) };
    else {
      const parent = slots[rootIndices.get(s.parent ?? "") ?? -1] ?? {
        x: 950,
        y: 100,
      };
      result[s.id] = { x: parent.x + 650, y: parent.y + sibling * 180 };
    }
  }
  return result;
}
