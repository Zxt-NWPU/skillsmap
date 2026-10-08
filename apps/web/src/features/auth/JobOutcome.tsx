import type { Job } from "../../../../../packages/contracts/api/contracts";
import RequestDiagnostics from "../../shared/components/RequestDiagnostics";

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
          {job.status === "queued" ? "等待生成候选" : "正在生成候选"}
        </strong>
        {onCancel && (
          <button className="secondary" disabled={busy} onClick={onCancel}>
            停止图任务
          </button>
        )}
        <small>停止后不保存新候选；已发出的调用可能仍计费。</small>
      </div>
    );
  if (job.status === "cancelled")
    return (
      <div className="info-box job-outcome" role="status">
        任务已停止，地图与学习记录保留。
      </div>
    );
  if (!["degraded", "failed"].includes(job.status)) return null;
  return (
    <div className="info-box job-outcome" role="status">
      <strong>
        {job.status === "degraded" ? "仅保留目标骨架" : "候选生成未完成"}
      </strong>
      <p>{job.error?.message ?? "请查看目标边界后重新生成"}</p>
      {job.error && <RequestDiagnostics value={{ detail: job.error }} />}
      <p>正式地图与学习记录保留。</p>
      {job.error?.retryable && onRetry ? (
        <button className="secondary" disabled={busy} onClick={onRetry}>
          重新生成
        </button>
      ) : job.error && !job.error.retryable ? (
        <p>请先处理配置、额度或资料问题，再重新生成。</p>
      ) : null}
    </div>
  );
}
