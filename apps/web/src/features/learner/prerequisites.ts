import type { Goal, Link } from "../skill-map/skill-graph";

export function prerequisiteLabel(link: Link, links: Link[] = []) {
  const groups = [
    ...new Set(
      incomingPrerequisites(links, link.target)
        .filter((e) => e.requirement !== "optional")
        .map(groupKey),
    ),
  ];
  const index = groups.indexOf(groupKey(link));
  const suffix = groups.length > 1 && index >= 0 ? ` · 第${index + 1}组` : "";
  if (link.requirement === "optional") return "可选补充";
  if (link.prerequisite_group?.rule === "any") return `任选其一${suffix}`;
  return link.prerequisite_group ? `全部需要${suffix}` : `需要先理解${suffix}`;
}

const incomingPrerequisites = (links: Link[], target: string) =>
  links.filter((e) => e.relation === "prerequisite" && e.target === target);
const groupKey = (link: Link) =>
  link.prerequisite_group
    ? "named:" + link.prerequisite_group.group_id
    : "ungrouped";

/** Different required groups are AND; an any rule applies only within its own group. */
export function prerequisiteSections(links: Link[], target: string) {
  const incoming = incomingPrerequisites(links, target);
  const groups = new Map<string, Link[]>();
  for (const link of incoming.filter((e) => e.requirement !== "optional")) {
    const key = groupKey(link);
    groups.set(key, [...(groups.get(key) ?? []), link]);
  }
  const result = [...groups].map(([key, items]) => ({
    key,
    label: prerequisiteLabel(items[0], links),
    links: items,
    required: true,
  }));
  const optional = incoming.filter((e) => e.requirement === "optional");
  if (optional.length)
    result.push({
      key: "optional",
      label: "可选补充",
      links: optional,
      required: false,
    });
  return result;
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
