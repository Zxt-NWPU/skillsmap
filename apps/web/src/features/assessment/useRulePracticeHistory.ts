import { useEffect, useState } from "react";
import type { RulePractice } from "../../../../../packages/contracts/api/contracts";
import { BusinessClient } from "../../shared/api/business-client";

export default function useRulePracticeHistory(
  enabled: boolean,
  goalId: string,
  revision: string,
) {
  const [items, setItems] = useState<RulePractice[]>([]),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    setItems([]);
    setError("");
    setBusy(enabled);
    if (enabled)
      void new BusinessClient()
        .read<RulePractice[]>(
          `/rule-practices?goal_id=${encodeURIComponent(goalId)}`,
        )
        .then((list) => {
          if (active) setItems(list);
        })
        .catch(() => {
          if (active) setError("练习历史暂不可用");
        })
        .finally(() => {
          if (active) setBusy(false);
        });
    return () => {
      active = false;
    };
  }, [enabled, goalId, revision]);
  return { items, busy, error };
}
