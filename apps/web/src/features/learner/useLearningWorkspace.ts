import { useCallback, useEffect, useRef, useState } from "react";
import type { LearningWorkspace } from "../../../../../packages/contracts/api/contracts";
import { BusinessClient } from "../../shared/api/business-client";

/** Restore saved Agent artifacts (or legacy views); never infer on a tab read. */
export default function useLearningWorkspace(
  enabled: boolean,
  goalId: string,
  nodeId: string | null,
  revision: string,
) {
  const [api] = useState(() => new BusinessClient());
  const [snapshot, setSnapshot] = useState<{
    key: string;
    contextKey: string;
    value: LearningWorkspace;
  } | null>(null);
  const [errorSnapshot, setErrorSnapshot] = useState<{
    key: string;
    message: string;
  } | null>(null);
  const [loadingKey, setLoadingKey] = useState("");
  const sequence = useRef(0);
  const controller = useRef<AbortController | null>(null);
  const inFlight = useRef<{
    key: string;
    promise: Promise<boolean>;
  } | null>(null);
  const key = JSON.stringify([enabled, goalId, nodeId, revision]);
  const contextKey = JSON.stringify([enabled, goalId, revision]);

  const load = useCallback(async () => {
    if (inFlight.current?.key === key) return inFlight.current.promise;
    const ticket = ++sequence.current;
    controller.current?.abort();
    controller.current = null;
    if (!enabled || !goalId) {
      setSnapshot(null);
      setErrorSnapshot(null);
      setLoadingKey("");
      return true;
    }

    const requestController = new AbortController();
    controller.current = requestController;
    const signal = AbortSignal.any([
      requestController.signal,
      AbortSignal.timeout(15000),
    ]);
    const path =
      `/goals/${encodeURIComponent(goalId)}/learning-workspace` +
      (nodeId ? `?node_id=${encodeURIComponent(nodeId)}` : "");
    // Position is goal-wide. Selecting a different node must not erase it.
    // Node evidence stays hidden until this request succeeds; a basis/account
    // change invalidates both immediately through the context key.
    setSnapshot(previous => previous?.contextKey === contextKey ? previous : null);
    setErrorSnapshot(null);
    setLoadingKey(key);
    const promise = (async () => {
      try {
        const result = await api.read<LearningWorkspace>(path, signal);
        if (ticket !== sequence.current) return false;
        if (result.goal_id !== goalId)
          throw new Error("学习建议与当前目标不匹配");
        setSnapshot({ key, contextKey, value: result });
        return true;
      } catch (error) {
        if (ticket !== sequence.current || requestController.signal.aborted)
          return false;
        setErrorSnapshot({
          key,
          message:
            error instanceof Error && error.message !== ""
              ? "学习建议读取失败，已保存的学习记录仍保留。"
              : "学习建议暂不可用，已保存的学习记录仍保留。",
        });
        return false;
      } finally {
        if (ticket === sequence.current) {
          setLoadingKey("");
          if (controller.current === requestController)
            controller.current = null;
        }
      }
    })();
    inFlight.current = { key, promise };
    try {
      return await promise;
    } finally {
      if (inFlight.current?.promise === promise) inFlight.current = null;
    }
  }, [api, enabled, goalId, key, contextKey, nodeId]);

  useEffect(() => {
    void load();
    return () => {
      sequence.current++;
      controller.current?.abort();
      controller.current = null;
      if (inFlight.current?.key === key) inFlight.current = null;
    };
  }, [key, load]);

  const latestLoad = useRef(load);
  latestLoad.current = load;
  const refresh = useCallback(() => latestLoad.current(), []);
  return {
    value: snapshot?.key === key && loadingKey !== key && errorSnapshot?.key !== key ? snapshot.value : null,
    learnerState: snapshot?.contextKey === contextKey ? snapshot.value.learner_state : undefined,
    reviewPlan: snapshot?.contextKey === contextKey ? snapshot.value.review_plan : undefined,
    error: errorSnapshot?.key === key ? errorSnapshot.message : "",
    loading: loadingKey === key,
    refresh,
  };
}
