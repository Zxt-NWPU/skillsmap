import type { LearnerEvent, Skill } from "../skill-map/skill-graph";
export function eventKey(
  goalId: string,
  node: Pick<Skill, "id" | "scope" | "evidenceKey">,
  account: boolean,
) {
  return account
    ? node.evidenceKey
    : JSON.stringify([goalId, node.id, node.scope]);
}
/** Input must be effectiveEvents, so retired self-reports never reappear. */
export function indexEvents(events: LearnerEvent[], account: boolean) {
  const result = new Map<string, LearnerEvent[]>();
  for (const event of events) {
    const key = account
      ? event.evidenceKey
      : JSON.stringify([event.goalId, event.nodeId, event.scope]);
    if (!key) continue;
    const group = result.get(key) ?? [];
    group.push(event);
    result.set(key, group);
  }
  return result;
}
