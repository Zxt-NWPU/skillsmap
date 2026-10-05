import type { LearnerEvent } from "../skill-map/skill-graph";

/** A correction retires its old self-report permanently; history remains untouched. */
export function effectiveEvents(events: LearnerEvent[]) {
  const byId = new Map(events.map((event) => [event.id, event]));
  const retired = new Set<string>();
  for (const event of events) {
    const old = byId.get(event.supersedesEventId ?? "");
    if (
      event.type === "self-report" &&
      old?.type === "self-report" &&
      old.goalId === event.goalId &&
      old.id !== event.id
    )
      retired.add(old.id);
  }
  return events.filter((event) => !retired.has(event.id));
}
