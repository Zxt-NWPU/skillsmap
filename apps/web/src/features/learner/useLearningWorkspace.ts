import { useEffect, useState } from "react";
import type { LearningWorkspace } from "../../../../../packages/contracts/api/contracts";
import { BusinessClient } from "../../shared/api/business-client";

/** Restore saved Agent artifacts (or legacy views); never infer on a tab read. */
export default function useLearningWorkspace(
  enabled: boolean,
  goalId: string,
  nodeId: string | null,
  revision: string,
) {
  const [value, setValue] = useState<LearningWorkspace | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    setValue(previous => enabled && previous?.goal_id === goalId ? previous : null);
    setError("");
    if (enabled)
      void new BusinessClient()
        .read<LearningWorkspace>(
          `/goals/${encodeURIComponent(goalId)}/learning-workspace` +
            (nodeId ? `?node_id=${encodeURIComponent(nodeId)}` : ""),
        )
        .then((result) => {
          if (active) setValue(result);
        })
        .catch(() => {
          if (active) setError("学习建议暂不可用");
        });
    return () => {
      active = false;
    };
  }, [enabled, goalId, nodeId, revision]);
  return { value, error };
}
