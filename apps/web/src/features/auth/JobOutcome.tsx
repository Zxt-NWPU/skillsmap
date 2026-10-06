import type { Job } from "../../../../../packages/contracts/api/contracts";

/** Task completion and knowledge verification are separate statuses. */
export default function JobOutcome({
  job,
  busy,
  onRetry,
}: {
  job?: Job;
  busy: boolean;
  onRetry?: () => void;
}) {
  if (!job || !["degraded", "failed"].includes(job.status)) return null;
  return (
    <div className="info-box job-outcome" role="status">
      <strong>
        {job.status === "degraded" ? "仅保留目标骨架" : "候选生成未完成"}
      </strong>
      <p>{job.error?.message ?? "请查看目标边界后重新生成"}</p>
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
