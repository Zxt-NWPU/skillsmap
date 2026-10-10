import type { Job } from "../../../../../packages/contracts/api/contracts";
import RequestDiagnostics, { publicRequestMessage } from "../../shared/components/RequestDiagnostics";
import ExecutionProgress from "../tutor/ExecutionProgress";

/** Task completion and knowledge verification are separate statuses. */
export default function JobOutcome({
  job,
  busy,
  onRetry,
  onCancel,
}: {
  job?: Job;
  busy: boolean;
  onRetry?: () => void;
  onCancel?: () => void;
}) {
  if (!job) return null;
  if (["queued", "running"].includes(job.status))
    return (
      <div className="info-box job-outcome" role="status">
        <strong>
          {job.status === "queued" ? "地图更新已排队" : "正在完善地图"}
        </strong>
        <ExecutionProgress value={job.execution} active compact />
        {onCancel && (
          <button className="secondary" disabled={busy} onClick={onCancel}>
            停止
          </button>
        )}
      </div>
    );
  if (job.status === "cancelled")
    return (
      <div className="info-box job-outcome" role="status">
        已停止。
      </div>
    );
  if (!["degraded", "failed"].includes(job.status)) return null;
  return (
    <div className="info-box job-outcome" role="status">
      <strong>
        {job.status === "degraded" ? "地图还需完善" : "地图更新未完成"}
      </strong>
      <p>{job.error?.stage === "search" ? "资料检索暂未完成，已有节点仍可使用。" : job.error?.code === "INVALID_GRAPH" ? "后续扩展未通过检查，已有节点仍可使用。" : publicRequestMessage(job.error?.message ?? "已有节点已保留，可以继续对话。")}</p>
      <ExecutionProgress value={job.execution} compact />
      {job.error && <RequestDiagnostics value={{ detail: job.error }} compact />}
      {job.error?.retryable && onRetry ? (
        <button className="secondary" disabled={busy} onClick={onRetry}>
          重新生成
        </button>
      ) : job.error?.code === "INVALID_GRAPH" ? (
        <p>可以继续让助手完善这张地图。</p>
      ) : job.error && !job.error.retryable ? (
        <p>稍后再试，或告诉助手换一种安排。</p>
      ) : null}
    </div>
  );
}
