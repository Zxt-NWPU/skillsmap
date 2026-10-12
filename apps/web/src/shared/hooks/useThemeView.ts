import { useEffect, useState } from "react";
import type { Viewport } from "@xyflow/react";
import type { Theme } from "../../themes/registry";
type View = {
  positions?: Record<string, { x: number; y: number }>;
  viewport?: Viewport;
};
const KEY = "skillsmap.ui.map-views.v1";
function validPoint(value: unknown): value is { x: number; y: number } {
  return Boolean(
    value &&
    typeof value === "object" &&
    Number.isFinite((value as { x: number }).x) &&
    Number.isFinite((value as { y: number }).y),
  );
}
function readViews(): Record<string, View> {
  try {
    const data: unknown = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    if (!data || typeof data !== "object" || Array.isArray(data)) return {};
    const result: Record<string, View> = {};
    for (const [key, value] of Object.entries(data)) {
      if (!value || typeof value !== "object") continue;
      const item = value as View,
        view: View = {};
      if (
        validPoint(item.viewport) &&
        Number.isFinite(item.viewport.zoom) &&
        item.viewport.zoom >= 0.25 &&
        item.viewport.zoom <= 1.7
      )
        view.viewport = item.viewport;
      if (
        item.positions &&
        typeof item.positions === "object" &&
        !Array.isArray(item.positions)
      )
        view.positions = Object.fromEntries(
          Object.entries(item.positions).filter(([, point]) =>
            validPoint(point),
          ),
        );
      result[key] = view;
    }
    return result;
  } catch {
    return {};
  }
}
export default function useThemeView(
  goalId: string,
  theme: Theme,
  enabled = true,
  layout: "map" | "tree" = "map",
) {
  const [views, setViews] = useState<Record<string, View>>(readViews);
  useEffect(() => {
    if (!enabled) return;
    try {
      localStorage.setItem(KEY, JSON.stringify(views));
    } catch {
      /* No learning data is written by this preference store. */
    }
  }, [views, enabled]);
  const key = layout === "map" ? `${theme}:${goalId}` : `${theme}:${goalId}:tree`;
  return {
    view: views[key] ?? {},
    updateView: (patch: View) => {
      if (!enabled) return;
      setViews((current) => ({
        ...current,
        [key]: { ...current[key], ...patch },
      }));
    },
  };
}
