import type { LearningWorkspace } from "../../../../../packages/contracts/api/contracts";

export type CurrentTargetEvidence = {
  node_id: string;
  evidence_status: string;
  coverage_status: string;
  event_refs: string[];
  conflicts: unknown[];
};

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

export function currentTargetEvidence(
  workspace: LearningWorkspace | null | undefined,
  nodeId: string,
): CurrentTargetEvidence | null {
  const ledger = asRecord(workspace?.ledger);
  const rows = ledger?.current_graph_targets;
  if (!Array.isArray(rows)) return null;
  const target = rows
    .map(asRecord)
    .find((row) => row?.node_id === nodeId);
  if (!target) return null;
  return {
    node_id: nodeId,
    evidence_status:
      typeof target.evidence_status === "string"
        ? target.evidence_status
        : "unknown",
    coverage_status:
      typeof target.coverage_status === "string"
        ? target.coverage_status
        : "insufficient_or_unmapped",
    event_refs: Array.isArray(target.event_refs)
      ? target.event_refs.filter((id): id is string => typeof id === "string")
      : [],
    conflicts: Array.isArray(target.conflicts) ? target.conflicts : [],
  };
}

export function isVerifiedCurrentTarget(
  target: CurrentTargetEvidence | null,
) {
  return Boolean(
    target &&
      target.evidence_status === "verified_independent" &&
      target.coverage_status === "matched" &&
      target.event_refs.length > 0 &&
      target.conflicts.length === 0,
  );
}

export function currentTargetState(
  target: CurrentTargetEvidence | null,
): "new" | "reported" | "checked" {
  if (isVerifiedCurrentTarget(target)) return "checked";
  if (
    target?.coverage_status === "matched" &&
    target.conflicts.length === 0 &&
    target.evidence_status === "self_reported"
  )
    return "reported";
  return "new";
}

export function currentTargetLabel(
  target: CurrentTargetEvidence | null,
  hasSavedEvent = false,
) {
  if (target && (target.conflicts.length > 0 || target.evidence_status === "conflicted"))
    return "证据存在冲突";
  if (!target || target.event_refs.length === 0) {
    return hasSavedEvent ? "记录尚未对齐范围" : "能力未知";
  }
  if (target.coverage_status !== "matched") return "当前范围尚未匹配";
  const labels: Record<string, string> = {
    verified_independent: "独立证据覆盖当前范围",
    self_reported: "自述未验证",
    assessment_unknown_independence: "检查通过，独立性未知",
    assisted_performance: "帮助下表现",
    assisted_performance_with_difficulty: "帮助下作答，仍有困难",
    observed_difficulty: "检查发现需要加强",
    observed_failure_unknown_independence: "答错，独立性未知",
    assessment_unverified: "检查结果未验证",
    mock_only: "仅有模拟记录",
    learning_activity_only: "仅记录了学习活动",
    feedback_only: "仅有练习反馈",
    inconclusive: "检查暂无法判定",
    unknown: "能力未知",
  };
  return labels[target.evidence_status] ?? "证据状态待核实";
}
