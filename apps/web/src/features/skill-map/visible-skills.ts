import type { Skill } from "./skill-graph";
/** Display scope only. The complete graph, evidence and exports are untouched. */
export function visibleSkills(
  skills: Skill[],
  selected: Skill,
  detailVisible: boolean,
  allDetails: boolean,
  economy: boolean,
  query: string,
) {
  if (query)
    return skills
      .filter((s) => s.title.toLowerCase().includes(query.toLowerCase()))
      .slice(0, economy ? 6 : skills.length);
  const focused =
    selected.kind === "detail" ? (selected.parent ?? selected.id) : selected.id;
  const children = new Map<string, string[]>();
  for (const s of skills)
    if (s.parent) {
      const list = children.get(s.parent) ?? [];
      list.push(s.id);
      children.set(s.parent, list);
    }
  const branch = new Set([focused]),
    queue = [focused];
  for (let i = 0; i < queue.length; i++)
    for (const child of children.get(queue[i]) ?? [])
      if (!branch.has(child)) {
        branch.add(child);
        queue.push(child);
      }
  return skills.filter(
    (s) =>
      s.kind !== "detail" ||
      s.id === selected.id ||
      (detailVisible && (!economy || allDetails || branch.has(s.id))),
  );
}
