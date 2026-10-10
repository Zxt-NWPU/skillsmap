import { useMemo, useState } from "react";
import type {
  CandidateReviewSummary,
  HumanReviewPackage,
  HumanReviewSubmission,
  HumanReviewDecision,
} from "../../../../../packages/contracts/api/contracts";
import { BusinessClient } from "../../shared/api/business-client";

type Choice = {
  decision: HumanReviewDecision["decision"] | "";
  reason: string;
  source: string;
  start: number;
  end: number;
  path: string;
};
const initial = (): Choice => ({
  decision: "",
  reason: "",
  source: "",
  start: 0,
  end: 0,
  path: "",
});
export default function HumanReviewPanel({
  patchId,
  onUpdated,
}: {
  patchId: string;
  onUpdated?: (summary: CandidateReviewSummary) => void;
}) {
  const api = useMemo(() => new BusinessClient(), []);
  const [packet, setPacket] = useState<HumanReviewPackage | null>(null),
    [choices, setChoices] = useState<Record<string, Choice>>({});
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [summary, setSummary] = useState<CandidateReviewSummary | null>(null);
  const act = async (task: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await api.session();
      api.beginOperation(crypto.randomUUID());
      await task();
      api.completeOperation();
    } catch (e) {
      setError(e instanceof Error ? e.message : "复核未完成");
    } finally {
      setBusy(false);
    }
  };
  const update = (id: string, fields: Partial<Choice>) =>
    setChoices((old) => ({
      ...old,
      [id]: { ...(old[id] ?? initial()), ...fields },
    }));
  const submit = () =>
    act(async () => {
      if (!packet) return;
      const decisions: HumanReviewDecision[] = [];
      for (const claim of packet.claims) {
        const id = String(claim.claim_id),
          value = choices[id];
        if (!value?.decision) continue;
        if (!value.reason.trim()) throw new Error("请填写已选择声明的复核理由");
        const goalPaths = (claim.goal_paths ?? []) as string[],
          basePaths = (claim.base_paths ?? []) as string[];
        const citations: HumanReviewDecision["citations"] =
          value.decision === "insufficient"
            ? []
            : goalPaths.length || basePaths.length
              ? [
                  {
                    kind: goalPaths.length ? "goal_input" : "base_graph",
                    path: value.path,
                  },
                ]
              : [
                  {
                    source_id: value.source,
                    start: value.start,
                    end: value.end,
                  },
                ];
        decisions.push({
          claim_id: id,
          decision: value.decision,
          reason: value.reason,
          citations,
        });
      }
      if (!decisions.length) throw new Error("请至少选择一条声明进行复核");
      const result = await api.write<CandidateReviewSummary>(
        `/patches/${patchId}/human-review-decisions`,
        {
          package_id: packet.package_id,
          decisions,
        } satisfies HumanReviewSubmission,
      );
      setSummary(result);
      onUpdated?.(result);
    });
  return (
    <section className="human-review-panel" aria-label="人工逐项复核">
      <button
        disabled={busy}
        onClick={() =>
          act(async () => {
            setPacket(
              await api.write<HumanReviewPackage>(
                `/patches/${patchId}/human-review-package`,
                {},
              ),
            );
            setChoices({});
            setSummary(null);
          })
        }
      >
        获取人工待审包
      </button>
      {error && <p role="alert">{error}</p>}
      {packet && (
        <>
          <p>{packet.reason}</p>
          <details>
            <summary>目标与原地图</summary>
            <pre>
              {JSON.stringify(
                { goal: packet.goal, base_graph: packet.base_graph },
                null,
                2,
              )}
            </pre>
          </details>
          <details>
            <summary>来源正文（{packet.materials.length}）</summary>
            {packet.materials.map((material) => (
              <article key={material.source_ref.source_id}>
                <strong>
                  {material.source_ref.title} · {material.source_ref.source_id}
                </strong>
                <pre>{material.text}</pre>
              </article>
            ))}
          </details>
          {packet.status === "ready" &&
            packet.claims.map((claim) => {
              const id = String(claim.claim_id),
                value = choices[id] ?? initial();
              const goalPaths = (claim.goal_paths ?? []) as string[],
                basePaths = (claim.base_paths ?? []) as string[];
              const paths = goalPaths.length ? goalPaths : basePaths;
              const references = (claim.source_refs ?? []) as string[];
              return (
                <fieldset key={id} disabled={busy}>
                  <legend>
                    {String(claim.claim_type)} · {id}
                  </legend>
                  <details>
                    <summary>查看声明</summary>
                    <pre>{JSON.stringify(claim, null, 2)}</pre>
                  </details>
                  <select
                    aria-label={`复核决定 ${id}`}
                    value={value.decision}
                    onChange={(e) =>
                      update(id, {
                        decision: e.target.value as Choice["decision"],
                      })
                    }
                  >
                    <option value="">暂不决定</option>
                    <option value="supported">正文支持</option>
                    <option value="contradicted">正文反驳</option>
                    <option value="insufficient">依据不足</option>
                  </select>
                  <textarea
                    aria-label={`复核理由 ${id}`}
                    placeholder="写下核对理由"
                    value={value.reason}
                    maxLength={4000}
                    onChange={(e) => update(id, { reason: e.target.value })}
                  />
                  {value.decision &&
                    value.decision !== "insufficient" &&
                    (paths.length ? (
                      <select
                        aria-label={`证据字段 ${id}`}
                        value={value.path}
                        onChange={(e) => update(id, { path: e.target.value })}
                      >
                        <option value="">选择目标或原图中的字段</option>
                        {paths.map((path) => (
                          <option key={path}>{path}</option>
                        ))}
                      </select>
                    ) : (
                      <>
                        <select
                          aria-label={`来源正文 ${id}`}
                          value={value.source}
                          onChange={(e) =>
                            update(id, {
                              source: e.target.value,
                              start: 0,
                              end: 0,
                            })
                          }
                        >
                          <option value="">选择关联来源</option>
                          {references.map((source) => (
                            <option key={source}>{source}</option>
                          ))}
                        </select>
                        {packet.materials
                          .filter(
                            (m) => m.source_ref.source_id === value.source,
                          )
                          .map((m) => (
                            <textarea
                              key={m.source_ref.source_id}
                              aria-label={`选择引用 ${id}`}
                              readOnly
                              value={m.text}
                              onSelect={(e) => {
                                const el = e.currentTarget;
                                update(id, {
                                  start: [...m.text.slice(0, el.selectionStart)]
                                    .length,
                                  end: [...m.text.slice(0, el.selectionEnd)]
                                    .length,
                                });
                              }}
                            />
                          ))}
                        <small>
                          选中支持或反驳的正文片段 · 字符 {value.start}–
                          {value.end}
                        </small>
                      </>
                    ))}
                </fieldset>
              );
            })}
          {packet.status === "ready" && (
            <button disabled={busy} onClick={submit}>
              提交复核决定
            </button>
          )}
        </>
      )}
      {summary && (
        <p role="status">
          复核
          {summary.status === "passed"
            ? "通过"
            : summary.status === "pending"
              ? "待补充"
              : "未通过"}{" "}
          · 地图仍待接受
        </p>
      )}
    </section>
  );
}
