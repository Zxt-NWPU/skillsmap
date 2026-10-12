import { useEffect, useMemo, useRef, useState } from "react";
import type {
  Check,
  RulePractice,
  Scope,
} from "../../../../../packages/contracts/api/contracts";
import Modal from "../../shared/components/Modal";
import { BusinessClient } from "../../shared/api/business-client";
import "./rule-practice.css";
import { practiceCoverage } from "./practice-labels";

const resultLabels = {
  passed: "本题通过",
  failed: "本题未通过",
  inconclusive: "暂无法判定",
};
export default function RulePracticeDialog({
  goalId,
  nodeId,
  title,
  scope,
  onClose,
  onChanged,
}: {
  goalId: string | null;
  nodeId: string | null;
  title: string;
  scope: Scope | null;
  onClose: () => void;
  onChanged?: () => Promise<void> | void;
}) {
  const api = useMemo(() => new BusinessClient(), []);
  const [catalog, setCatalog] = useState<Check[]>([]),
    [history, setHistory] = useState<RulePractice[]>([]);
  const [template, setTemplate] = useState(""),
    [practice, setPractice] = useState<RulePractice | null>(null);
  const [answer, setAnswer] = useState(""),
    [help, setHelp] = useState<
      "none_reported" | "tutor" | "external" | "unknown"
    >("none_reported");
  const [busy, setBusy] = useState(true),
    [error, setError] = useState("");
  const lock = useRef(false),
    edit = useRef(0);
  useEffect(() => {
    let alive = true;
    void (async () => {
      try {
        const auth = await api.session();
        if (!auth.user) throw new Error("登录后可保存并恢复规则练习。");
        const [checks, records] = await Promise.all([
          api.read<Check[]>("/rule-practices/catalog"),
          api.read<RulePractice[]>("/rule-practices"),
        ]);
        if (!alive) return;
        setCatalog(checks);
        setHistory(records);
        const match =
          scope &&
          checks.find(
            (c) =>
              c.scope.capability_id === scope.capability_id &&
              c.scope.coverage.every((x) => scope.coverage.includes(x)),
          );
        setTemplate(match ? match.check_id : (checks[0]?.check_id ?? ""));
      } catch (e) {
        if (alive)
          setError(e instanceof Error ? e.message : "暂时无法读取练习。");
      } finally {
        if (alive) setBusy(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [api, scope]);
  const run = async (
    operation: string,
    action: () => Promise<RulePractice>,
  ) => {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    api.beginOperation(operation);
    try {
      const value = await action();
      setPractice(value);
      api.completeOperation();
      setHistory((h) =>
        [value, ...h.filter((x) => x.practice_id !== value.practice_id)].slice(
          0,
          20,
        ),
      );
      await onChanged?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "操作未完成，请重试。");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  };
  const changeAnswer = (value: string) => {
    edit.current++;
    setAnswer(value);
  };
  const chooseRecord = (value: RulePractice) => {
    if (busy) return;
    setPractice(value);
    setAnswer(value.answer?.answer ?? "");
    setHelp(value.answer?.help_used ?? "none_reported");
    edit.current++;
    setError("");
  };
  return (
    <Modal
      title={`规则自查 · ${title}`}
      onClose={onClose}
      className="rule-practice"
    >
      <p className="modal-intro">
        选择题、数值题和受限代码题由本地规则评分。结果按题目范围单独保存，独立作答尚未核验，不直接改变技能状态。
      </p>
      {error && (
        <p role="alert" className="rule-error">
          {error}
        </p>
      )}
      {!practice ? (
        <>
          <label className="rule-field">
            选择练习
            <select
              aria-label="选择练习"
              value={template}
              disabled={busy}
              onChange={(e) => setTemplate(e.target.value)}
            >
              {catalog.map((c) => (
                <option key={c.check_id} value={c.check_id}>
                  {c.scope.context} · {c.question.slice(0, 42)}
                </option>
              ))}
            </select>
          </label>
          {scope &&
            !catalog.some(
              (c) =>
                c.scope.capability_id === scope.capability_id &&
                c.scope.coverage.every((x) => scope.coverage.includes(x)),
            ) && (
              <p className="rule-note">
                当前技能暂没有对齐的规则题，可以选择题库中的独立练习。
              </p>
            )}
          {catalog.find((c) => c.check_id === template) && (
            <p className="check-question">
              {catalog.find((c) => c.check_id === template)!.question}
            </p>
          )}
          <div className="modal-actions">
            <button
              className="primary"
              disabled={busy || !template}
              onClick={() => {
                setAnswer("");
                setHelp("none_reported");
                void run(`rule-start:${template}:${goalId}:${nodeId}`, () =>
                  api.write<RulePractice>("/rule-practices", {
                    template_id: template,
                    goal_id: goalId,
                    node_id: nodeId,
                  }),
                );
              }}
            >
              {busy ? "读取中…" : "开始练习"}
            </button>
          </div>
        </>
      ) : (
        <>
          <p className="check-question">{practice.check.question}</p>
          <small>
            考查范围：{practiceCoverage(practice.check.scope.coverage)} ·{" "}
            {practice.check.scope.context}
          </small>
          {practice.warnings.map((w) => (
            <p className="rule-note" key={w}>
              {w}
            </p>
          ))}
          {practice.check.status === "offered" ? (
            <>
              {practice.check.choices.length ? (
                <div className="answer-options">
                  {practice.check.choices.map((choice) => (
                    <button
                      key={choice}
                      disabled={busy}
                      className={answer === choice ? "chosen" : ""}
                      onClick={() => changeAnswer(choice)}
                    >
                      {choice}
                    </button>
                  ))}
                </div>
              ) : (
                <label className="rule-field">
                  你的答案
                  <textarea
                    rows={4}
                    value={answer}
                    maxLength={4000}
                    disabled={busy}
                    onChange={(e) => changeAnswer(e.target.value)}
                  />
                </label>
              )}
              <label className="rule-field">
                作答时使用了帮助吗？
                <select
                  aria-label="作答帮助"
                  value={help}
                  disabled={busy}
                  onChange={(e) => {
                    edit.current++;
                    setHelp(e.target.value as typeof help);
                  }}
                >
                  <option value="none_reported">
                    没有使用帮助（本人自述）
                  </option>
                  <option value="tutor">使用了讲解或提示</option>
                  <option value="external">查阅了外部资料</option>
                  <option value="unknown">不确定</option>
                </select>
              </label>
              <div className="modal-actions">
                <button
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    void run(`rule-decline:${practice.practice_id}`, () =>
                      api.write<RulePractice>(
                        `/rule-practices/${practice.practice_id}/decline`,
                        {},
                      ),
                    )
                  }
                >
                  暂不作答
                </button>
                <button
                  className="primary"
                  disabled={busy || !answer.trim()}
                  onClick={() =>
                    void run(
                      `rule-answer:${practice.practice_id}:${edit.current}`,
                      () =>
                        api.write<RulePractice>(
                          `/rule-practices/${practice.practice_id}/answers`,
                          { answer, help_used: help },
                        ),
                    )
                  }
                >
                  {busy ? "保存中…" : "提交答案"}
                </button>
              </div>
            </>
          ) : (
            <>
              <div className="check-result">
                <strong>
                  {practice.outcome
                    ? resultLabels[practice.outcome.result]
                    : "已跳过本题"}
                </strong>
                {practice.answer && <p>你的答案：{practice.answer.answer}</p>}
                {practice.outcome && (
                  <p>
                    {practice.outcome.independence === "assisted"
                      ? "借助帮助完成"
                      : "独立性未确认"}{" "}
                    · 只覆盖上述题目范围
                  </p>
                )}
                {practice.outcome?.result === "inconclusive" && (
                  <p>
                    当前规则未能完整判定这份答案，可以换一种受支持的写法后开始新练习。
                  </p>
                )}
              </div>
              <div className="modal-actions">
                <button
                  className="secondary"
                  onClick={() => {
                    setPractice(null);
                    setAnswer("");
                  }}
                >
                  选择另一道题
                </button>
                <button className="primary" onClick={onClose}>
                  继续学习
                </button>
              </div>
            </>
          )}
        </>
      )}
      {!!history.length && (
        <details className="rule-history">
          <summary>最近的练习记录 · {history.length}</summary>
          {history.map((p) => (
            <button
              disabled={busy}
              key={p.practice_id}
              onClick={() => chooseRecord(p)}
            >
              <span>{p.check.question}</span>
              <small>
                {p.outcome
                  ? resultLabels[p.outcome.result]
                  : p.check.status === "declined"
                    ? "已跳过"
                    : "待作答"}
              </small>
            </button>
          ))}
        </details>
      )}
    </Modal>
  );
}
