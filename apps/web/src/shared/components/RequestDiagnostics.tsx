import { useState } from "react";
import type { ApiError } from "../../../../../packages/contracts/api/contracts";
import "./request-diagnostics.css";

/** Backend metadata stays available for support; product surfaces use plain copy. */
export function publicRequestMessage(message: string, strict = false,
  fallback = "这次暂时没能完成，已有内容已保留。可以稍后再试。") {
  if (/敏感|隐私|content.?filter|moderation|safety|sensitive/i.test(message))
    return "这部分内容暂时无法处理，请去掉个人隐私或敏感信息后再试。";
  if (/服务.*(?:不可用|无法连接)|暂时不可用|无法连接|unavailable|overload|bad gateway|HTTP\s*5\d\d/i.test(message))
    return "AI服务暂不可用，请稍后再试。";
  if (/超时|timeout|网络|连接|network|限流|rate.?limit|生成|候选|检查|模型|搜索|检索/i.test(message))
    return fallback;
  return strict || /DeepSeek|GLM|智谱|共享契约|载荷|正式数据保留|节点或版本|provider|API Key|计费|请审查后/i.test(message)
    ? fallback
    : message;
}
export type RequestDiagnostic = { detail: ApiError | null; transport?: string };
const advice: Record<string, string> = {
  unavailable: "AI服务暂不可用，请稍后再试。",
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
  cancelled: "已停止。",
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
  compact = false,
}: {
  value?: RequestDiagnostic | null;
  onRefresh?: () => void;
  compact?: boolean;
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
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(metadata, null, 2));
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  const userAdvice: Record<string, string> = {busy:"正在处理其他任务，请稍后再试。",quota:"服务用量已达上限，请稍后再试。",budget:"本轮处理暂时结束，已有内容已保留。",timeout:"等待时间较长，可以稍后再试。",invalid_output: detail?.stage === "search" ? "这次检索没有返回可用资料。" : "生成内容未通过检查，已有内容已保留。"};
  if (compact)
    return (
      <details className="request-diagnostics request-help">
        <summary>问题详情</summary>
        <p>
          {[
            "auth",
            "model_permission",
            "model_name",
            "not_configured",
          ].includes(reason)
            ? "服务暂时不可用，请联系维护者。"
            : userAdvice[reason] || advice[reason] || "可以稍后再试。"}
        </p>
        {onRefresh && (
          <button type="button" className="text-button" onClick={onRefresh}>
            刷新服务状态
          </button>
        )}
        <button type="button" className="text-button" onClick={copy}>
          {copied ? "已复制" : "复制诊断信息"}
        </button>
      </details>
    );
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
        <button type="button" className="secondary" onClick={copy}>
          {copied ? "已复制" : "复制诊断信息"}
        </button>
      </details>
    </div>
  );
}
