import type { Goal, Skill } from "../skill-map/skill-graph";
import { prerequisiteSections } from "./prerequisites.ts";

/** Navigation only. Self-reports do not certify mastery; optional links never block. */
export function learningQueue(goal: Goal, mastered: Set<string>, preferred?: string | null) {
  const ids = new Set(goal.skills.map(n => n.id));
  const completed = new Set([...mastered].filter(id => ids.has(id)));
  const pending = new Set(goal.skills.filter(n => !completed.has(n.id)).map(n => n.id));
  const order: Skill[] = [];
  const parents = new Set(goal.links.filter(e => e.relation==='composition').map(e => e.source));
  const rootContainer = (n: Skill) => n.kind === "goal" && parents.has(n.id);
  const groups = new Map(goal.skills.map(n => [n.id,prerequisiteSections(goal.links,n.id).filter(g => g.required)]));
  const ready = (n: Skill) => groups.get(n.id)!.every(g =>
    g.links[0]?.prerequisite_group?.rule === "any"
      ? g.links.some(e => completed.has(e.source))
      : g.links.every(e => completed.has(e.source)));
  // A goal container describes the destination, rather than a lesson to repeat.
  // Mark only containers without incoming required prerequisites as traversable.
  for (const n of goal.skills) if (rootContainer(n) && !groups.get(n.id)!.length) {
    completed.add(n.id); pending.delete(n.id);
  }
  while (pending.size) {
    const choices=goal.skills.filter(n => pending.has(n.id) && ready(n));
    choices.sort((a,b) => Number(b.id===preferred)-Number(a.id===preferred) ||
      Number(a.kind==='application')-Number(b.kind==='application') ||
      Number(rootContainer(a))-Number(rootContainer(b)) ||
      Number(b.kind==='foundation')-Number(a.kind==='foundation'));
    const next=choices[0];
    if (!next) break; // Never describe a cycle or dangling prerequisite as ready.
    pending.delete(next.id);completed.add(next.id);
    if (!rootContainer(next)) order.push(next);
  }
  return { order, blocked: goal.skills.filter(n => pending.has(n.id)) };
}
