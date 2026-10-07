import { useMemo, useState } from "react";
import type { RuleReview } from "../../../../../packages/contracts/api/contracts";
import { BusinessClient } from "../../shared/api/business-client";
import "../assessment/rule-practice.css";

export default function RuleReviewPanel({ patchId }: { patchId: string }) {
  const api = useMemo(() => new BusinessClient(), []);
  const [report, setReport] = useState<RuleReview | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  return (
    <section className="rule-review-panel" aria-label="本地规则复核">
      <h4>本地规则复核</h4>
      <p>检查格式、引用、版本和范围约束。资料内容与关系含义仍需人工确认。</p>
      <button
        className="secondary"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          setError("");
          void api
            .read<RuleReview>(`/patches/${patchId}/rule-review`)
            .then(setReport)
            .catch((e) =>
              setError(e instanceof Error ? e.message : "规则检查未完成"),
            )
            .finally(() => setBusy(false));
        }}
      >
        {busy ? "检查中…" : "执行规则检查"}
      </button>
      {error && <p role="alert">{error}</p>}
      {report && (
        <>
          <ul>
            {report.checks.map((c) => (
              <li key={c.name}>
                {c.name}：
                {
                  { passed: "规则通过", failed: "未通过", pending: "待确认" }[
                    c.status
                  ]
                }
                。{c.message}
              </li>
            ))}
          </ul>
          {report.issues.length > 0 && (
            <details>
              <summary>检查依据与待确认项</summary>
              <ul>
                {report.issues.map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
            </details>
          )}
          {report.warnings.map((w) => (
            <p key={w}>{w}</p>
          ))}
        </>
      )}
    </section>
  );
}
