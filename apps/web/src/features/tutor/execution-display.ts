import type { ExecutionTrace } from "../../../../../packages/contracts/api/contracts";

/** A terminal run snapshot may arrive alongside the already-persisted reply. */
export function containsExecutionTrace(displayed: ExecutionTrace | null | undefined, incoming: ExecutionTrace | null | undefined): boolean {
  return Boolean(displayed?.steps.length && incoming?.steps.length && incoming.steps.every(step =>
    displayed.steps.some(other => other.stage === step.stage && other.attempt === step.attempt &&
      other.status === step.status && other.reasoning_text === step.reasoning_text && other.summary === step.summary)));
}

/** Merge a conversation round and its job without rendering copied traces twice. */
export function mergeExecutionTraces(...traces: (ExecutionTrace | null | undefined)[]): ExecutionTrace | undefined {
  const values = traces.filter((t): t is ExecutionTrace => Boolean(t?.steps?.length));
  if (!values.length) return undefined;
  const steps: ExecutionTrace["steps"] = [];
  const seen = new Map<string, number>();
  for (const trace of values) for (const step of trace.steps) {
    // Keep different model responses, even when parent and child reuse a stage/attempt.
    const key = JSON.stringify([step.stage, step.attempt, step.reasoning_text?.trim() || null,
      step.reasoning_text ? null : step.summary ?? null]);
    const at = seen.get(key);
    if (at === undefined) { seen.set(key, steps.length); steps.push(step); }
    else steps[at] = {...steps[at], ...step};
  }
  return {max_model_calls: Math.max(...values.map(t => t.max_model_calls)),
    model_calls: Math.max(...values.map(t => t.model_calls)), steps};
}
