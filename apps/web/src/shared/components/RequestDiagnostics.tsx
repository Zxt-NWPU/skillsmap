import { useState } from "react";
import type { ApiError } from "../../../../../packages/contracts/api/contracts";
import "./request-diagnostics.css";

export type RequestDiagnostic = { detail: ApiError | null; transport?: string };
const advice: Record<string, string> = {
  busy: "其他请求结束后再手动发送。",
  quota: "等待额度或频率恢复后再发送。",
  budget: "本轮或本地测试预算已用完，先缩小范围或等待额度周期。",
  auth: "请检查服务端配置，再刷新服务状态。",
  model_permission: "当前账户没有模型权限，请检查服务端模型配置。",
  model_name: "服务端模型名称不可用，请检查模型配置。",
  not_configured: "请配置服务端并重启，再刷新服务状态。",
  network: "检查连接后再手动发送。",
  timeout: "输入已保留，可以缩小问题后重试。",
  invalid_output: "服务返回无效内容，可以缩小问题后重试。",
  cancelled: "输入已保留。已发出的外部调用可能仍计费。",
};
const stages: Record<string, string> = {
  admission: "调用准入",
  text: "文本模型",
  vision: "图片模型",
  search: "资料搜索",
};
const codes = new Set([
  "UNAUTHENTICATED",
  "NOT_FOUND",
  "VERSION_CONFLICT",
  "IDEMPOTENCY_CONFLICT",
  "INVALID_GRAPH",
  "VALIDATION_FAILED",
  "SOURCE_INSUFFICIENT",
  "ALGORITHM_TIMEOUT",
  "JOB_FAILED",
  "PATCH_NOT_PENDING",
  "FORBIDDEN",
  "RATE_LIMITED",
  "USERNAME_UNAVAILABLE",
]);
export default function RequestDiagnostics({
  value,
  onRefresh,
}: {
  value?: RequestDiagnostic | null;
  onRefresh?: () => void;
}) {
  const [copied, setCopied] = useState(false);
  if (!value) return null;
  const detail = value.detail;
  const reason =
    detail?.reason ??
    value.transport ??
    (detail?.code === "ALGORITHM_TIMEOUT" ? "timeout" : "");
  const reference =
    detail?.request_id && /^[a-zA-Z0-9_-]{1,160}$/.test(detail.request_id)
      ? detail.request_id
      : null;
  // Metadata only: never copy prompts, attachments, provider bodies or config.
  const metadata = {
    request_id: reference,
    code:
      detail?.code && codes.has(detail.code) ? detail.code : "TRANSPORT_ERROR",
    stage:
      detail?.stage && Object.hasOwn(stages, detail.stage)
        ? detail.stage
        : null,
    reason: Object.hasOwn(advice, reason) ? reason : "unknown",
    retryable: detail?.retryable === false ? false : true,
  };
  return (
    <div className="request-diagnostics">
      {advice[reason] && <p>{advice[reason]}</p>}
      {onRefresh && (
        <button type="button" className="text-button" onClick={onRefresh}>
          刷新服务状态
        </button>
      )}
      <details>
        <summary>诊断信息</summary>
        <p>
          {stages[detail?.stage ?? ""] ?? "请求"} · {metadata.code}
        </p>
        {reference && <p>请求编号：{reference}</p>}
        <button
          type="button"
          className="secondary"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(
                JSON.stringify(metadata, null, 2),
              );
              setCopied(true);
            } catch {
              setCopied(false);
            }
          }}
        >
          {copied ? "已复制" : "复制诊断信息"}
        </button>
      </details>
    </div>
  );
}
