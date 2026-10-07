export type MapPerformanceMode = "auto" | "economy" | "full";
export function mapPerformance({
  mode,
  nodes,
  edges,
  narrow,
  lowPower,
  reduced,
  hidden = false,
}: {
  mode: MapPerformanceMode;
  nodes: number;
  edges: number;
  narrow: boolean;
  lowPower: boolean;
  reduced: boolean;
  hidden?: boolean;
}) {
  const large = nodes >= 300 || edges >= 600;
  const economy =
    mode === "economy" || (mode === "auto" && (large || narrow || lowPower));
  return {
    economy,
    motion: !economy && !reduced && !hidden,
    virtualize: nodes >= 200,
    reason:
      mode === "economy"
        ? "手动节能"
        : mode === "full"
          ? "完整显示"
          : large
            ? "大图"
            : narrow
              ? "小屏幕"
              : lowPower
                ? "设备提示"
                : "常规显示",
  };
}
