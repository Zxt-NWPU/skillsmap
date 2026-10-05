import type { Goal, Link } from "../skill-map/skill-graph";

export function prerequisiteLabel(link: Link, links: Link[] = []) {
  const groups = [
    ...new Set(
      links
        .filter((e) => e.target === link.target && e.prerequisite_group)
        .map((e) => e.prerequisite_group!.group_id),
    ),
  ];
  const suffix =
    groups.length > 1
      ? ` · 方案 ${groups.indexOf(link.prerequisite_group?.group_id ?? "") + 1}`
      : "";
  if (link.requirement === "optional") return "可选补充";
  if (link.prerequisite_group?.rule === "any") return `任选其一${suffix}`;
  return link.prerequisite_group ? `全部需要${suffix}` : "需要先理解";
}

/** Display ordering only: optional edges do not block; any groups require one predecessor. */
export function routeOrder(goal: Goal) {
  const skills = goal.skills.filter(
    (s) => s.kind !== "detail" && s.kind !== "application",
  );
  const pending = new Set(skills.map((s) => s.id));
  const result = [];
  while (pending.size) {
    const ready = skills.find((skill) => {
      if (!pending.has(skill.id)) return false;
      const edges = goal.links.filter(
        (e) =>
          e.relation === "prerequisite" &&
          e.target === skill.id &&
          e.requirement !== "optional",
      );
      return edges.every((edge) =>
        edge.prerequisite_group?.rule === "any"
          ? edges.some(
              (other) =>
                other.prerequisite_group?.group_id ===
                  edge.prerequisite_group?.group_id &&
                !pending.has(other.source),
            )
          : !pending.has(edge.source),
      );
    });
    if (!ready) {
      result.push(...skills.filter((s) => pending.has(s.id)));
      break;
    }
    result.push(ready);
    pending.delete(ready.id);
  }
  return result;
}
