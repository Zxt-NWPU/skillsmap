import { useEffect, useRef, useState } from "react";
import type {
  GoalConversation,
  GoalDraft,
  GoalInput,
  GoalSpec,
} from "../../../../../packages/contracts/api/contracts";
import {
  BusinessClient,
  BusinessError,
} from "../../shared/api/business-client";
import Modal from "../../shared/components/Modal";
import GoalSuggestionReview from "./GoalSuggestionReview";
import GoalFieldProposalReview from "./GoalFieldProposalReview";
import { sameDraft } from "./goal-draft";
import "./goal-conversation.css";

function displayWarning(warning: string) {
  if (warning.includes("共享 GoalInput"))
    return "请在完成标准中描述可观察的结果。";
  if (warning.includes("GoalInput"))
    return "目标信息还需补充或修正，请核对草稿。";
  return warning;
}

export default function GoalConversationDialog({
  onClose,
  onConfirmed,
  initialConversationId,
}: {
  onClose: () => void;
  onConfirmed: (goalId: string) => Promise<boolean>;
  initialConversationId?: string | null;
}) {
  const [api] = useState(() => new BusinessClient());
  const [sessions, setSessions] = useState<GoalConversation[]>([]);
  const [conversation, setConversation] = useState<GoalConversation | null>(
    null,
  );
  const [draft, setDraft] = useState<GoalDraft>({});
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(true),
    [error, setError] = useState("");
  const [review, setReview] = useState(false),
    [confirmed, setConfirmed] = useState("");
  const [notice, setNotice] = useState("");
  const [recoveryDraft, setRecoveryDraft] = useState<GoalDraft | null>(null);
  const retry = useRef<(() => Promise<void>) | null>(null);
  const lock = useRef(false),
    mounted = useRef(true);
  const run = async (action: () => Promise<void>, retrying = false) => {
    if (lock.current) return;
    lock.current = true;
    if (!retrying) api.beginOperation(crypto.randomUUID());
    retry.current = action;
    setBusy(true);
    setError("");
    setNotice("");
    setRecoveryDraft(null);
    try {
      await action();
      api.completeOperation();
      retry.current = null;
    } catch (e) {
      if (mounted.current)
        setError(e instanceof Error ? e.message : "交流暂时无法保存");
      if (e instanceof BusinessError && e.detail && !e.detail.retryable)
        retry.current = null;
    } finally {
      lock.current = false;
      if (mounted.current) setBusy(false);
    }
  };
  useEffect(() => {
    mounted.current = true;
    void run(async () => {
      await api.session();
      const list = await api.read<GoalConversation[]>("/goal-conversations");
      if (mounted.current) setSessions(list);
      if (mounted.current && initialConversationId) {
        const restored = await api.read<GoalConversation>(
          "/goal-conversations/" + initialConversationId,
        );
        if (mounted.current) {
          load(restored);
          setReview(true);
        }
      }
    });
    return () => {
      mounted.current = false;
    };
  }, [api, initialConversationId]);
  const load = (next: GoalConversation | null) => {
    setConversation(next);
    setRecoveryDraft(null);
    setNotice("");
    setDraft(next?.draft_spec ?? {});
    setMessage("");
    setReview(false);
    setError("");
    retry.current = null;
    api.completeOperation();
  };
  const send = () => {
    if (!message.trim() || disabled) return;
    const previous = conversation;
    const body = {
      message: message.trim(),
      draft_spec: structuredClone(draft),
      ...(previous
        ? { base_conversation_version: previous.conversation_version }
        : {}),
    };
    void run(async () => {
      const next = await api.write<GoalConversation>(
        previous
          ? `/goal-conversations/${previous.conversation_id}/turns`
          : "/goal-conversations",
        body,
      );
      if (!mounted.current) return;
      load(next);
      setSessions((items) => [
        next,
        ...items.filter((s) => s.conversation_id !== next.conversation_id),
      ]);
    });
  };
  const latest = conversation?.turns.at(-1)?.clarification;
  const currentReview = conversation?.draft_review ?? latest;
  const reviewed = currentReview?.suggested_spec;
  const dirty = !sameDraft(draft, conversation?.draft_spec ?? {});
  const needsAdoption = Boolean(
    reviewed && !sameDraft(reviewed, conversation?.draft_spec ?? {}),
  );
  const pending = Boolean(error && retry.current);
  const disabled = busy || pending;
  const saveDraft = () => {
    if (!conversation || !dirty || disabled) return;
    const previous = conversation;
    const body = {
      base_conversation_version: previous.conversation_version,
      draft_spec: structuredClone(draft),
    };
    void run(async () => {
      const next = await api.write<GoalConversation>(
        `/goal-conversations/${previous.conversation_id}/draft`,
        body,
        "PATCH",
      );
      if (!mounted.current) return;
      setConversation(next);
      setDraft(next.draft_spec);
      setRecoveryDraft(null);
      setReview(false);
      setSessions((items) => [
        next,
        ...items.filter((s) => s.conversation_id !== next.conversation_id),
      ]);
      setNotice("草稿已保存，没有新增对话；未发送的内容保留。");
    });
  };
  const confirm = () => {
    if (
      !conversation ||
      !reviewed ||
      !review ||
      dirty ||
      needsAdoption ||
      disabled
    )
      return;
    const id = conversation.conversation_id;
    const body = {
      base_conversation_version: conversation.conversation_version,
      spec: structuredClone(reviewed),
    };
    void run(async () => {
      const goal = await api.write<GoalSpec>(
        `/goal-conversations/${id}/confirm`,
        body,
      );
      if (!mounted.current) return;
      setConfirmed(goal.goal_id);
      if (!(await onConfirmed(goal.goal_id)))
        setError("目标已确认，工作台暂时未刷新。请再次进入工作台。");
    });
  };
  const field = (
    key: keyof Omit<GoalDraft, "boundary">,
    label: string,
    maxLength: number,
    placeholder = "",
  ) => (
    <label className="field-label" key={key}>
      {label}
      <input
        maxLength={maxLength}
        placeholder={placeholder}
        value={draft[key] ?? ""}
        onChange={(e) => {
          setDraft({ ...draft, [key]: e.target.value });
          setReview(false);
        }}
      />
    </label>
  );
  const topics = (text: string) => [
    ...new Set(
      text
        .split(/[\n，,、]/)
        .map((v) => v.trim())
        .filter(Boolean),
    ),
  ];
  const boundary = draft.boundary ?? {};
  const updateBoundary = (patch: NonNullable<GoalDraft["boundary"]>) => {
    setDraft({ ...draft, boundary: { ...boundary, ...patch } });
    setReview(false);
  };
  return (
    <Modal
      title="一起明确学习目标"
      wide
      className="goal-conversation-dialog"
      onClose={() => {
        if (!disabled) onClose();
      }}
    >
      <div className="goal-conversation" aria-busy={busy}>
        <p className="modal-intro">
          先说想做什么，再一起确定起点与边界。已发送的交流会保存在账号中。
        </p>
        {error && (
          <div role="alert" className="goal-conversation-error">
            {error}
            {retry.current && (
              <button
                className="secondary"
                disabled={busy}
                onClick={() => {
                  if (retry.current) void run(retry.current, true);
                }}
              >
                重试保存
              </button>
            )}
            {conversation && !retry.current && !confirmed && (
              <button
                className="secondary"
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    const next = await api.read<GoalConversation>(
                      `/goal-conversations/${conversation.conversation_id}`,
                    );
                    setConversation(next);
                    setRecoveryDraft(next.draft_spec);
                    setSessions((items) => [
                      next,
                      ...items.filter(
                        (s) => s.conversation_id !== next.conversation_id,
                      ),
                    ]);
                    setReview(false);
                    if (next.goal_id) setConfirmed(next.goal_id);
                    setNotice(
                      "已读取最新交流，保留你未发送的内容，请核对草稿后继续。",
                    );
                  })
                }
              >
                读取最新交流
              </button>
            )}
          </div>
        )}
        {notice && <p role="status">{notice}</p>}
        {confirmed ? (
          <div className="goal-conversation-confirmed">
            <h3>目标已确认</h3>
            <button
              className="primary"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  if (!(await onConfirmed(confirmed)))
                    setError("工作台暂时未刷新，请稍后重试。");
                })
              }
            >
              进入工作台
            </button>
          </div>
        ) : (
          <>
            <div className="goal-conversation-drafts">
              <button
                className="secondary"
                disabled={disabled}
                onClick={() => load(null)}
              >
                新的交流
              </button>
              {sessions.map((s) => (
                <button
                  className="secondary"
                  disabled={disabled}
                  aria-pressed={
                    s.conversation_id === conversation?.conversation_id
                  }
                  key={s.conversation_id}
                  data-conversation-id={s.conversation_id}
                  onClick={() => load(s)}
                >
                  {s.draft_spec.title || s.turns[0].message.slice(0, 20)}
                </button>
              ))}
            </div>
            <div className="goal-conversation-grid">
              <section
                className="goal-conversation-chat"
                aria-label="目标交流记录"
              >
                <span className="goal-conversation-mode">
                  {conversation?.mode === "model"
                    ? "模型辅助 · 建议待确认"
                    : "规则澄清 · 未调用模型"}
                </span>
                <div className="goal-conversation-transcript">
                  {!conversation && (
                    <p>
                      例如：我想学大模型，能做一个自己的应用，但不确定要先学什么。
                    </p>
                  )}
                  {conversation?.turns.map((turn, i) => (
                    <div key={i} className="goal-conversation-turn">
                      <p className="goal-conversation-message">
                        {turn.message}
                      </p>
                      <div className="goal-conversation-reply">
                        {turn.clarification.questions.length ? (
                          <ul>
                            {turn.clarification.questions.map((q, j) => (
                              <li key={j}>{q}</li>
                            ))}
                          </ul>
                        ) : (
                          <p>信息已整理，请核对确认稿。</p>
                        )}
                        {turn.clarification.warnings.map((warning, j) => (
                          <p className="goal-conversation-warning" key={j}>
                            {displayWarning(warning)}
                          </p>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    send();
                  }}
                >
                  <label className="field-label">
                    想学什么，或补充你的回答
                    <textarea
                      aria-label="想学什么，或补充你的回答"
                      required
                      maxLength={2000}
                      disabled={disabled}
                      value={message}
                      onChange={(e) => setMessage(e.target.value)}
                      placeholder="说说你的目标、基础或这次暂时不学的内容"
                    />
                  </label>
                  <button
                    className="primary"
                    disabled={disabled || !message.trim()}
                  >
                    {busy ? "正在保存…" : "发送并保存"}
                  </button>
                </form>
              </section>
              <section
                className="goal-conversation-editor"
                aria-label="目标草稿"
              >
                <h3>目标草稿</h3>
                <p>按需填写，单独保存或继续交流。</p>
                {conversation && (
                  <GoalFieldProposalReview
                    key={conversation.conversation_version}
                    conversation={conversation}
                    draft={draft}
                    disabled={disabled}
                    onAdopt={(next) => {
                      setDraft(next);
                      setReview(false);
                      setNotice("所选字段已加入编辑稿，请保存草稿。");
                    }}
                  />
                )}
                <fieldset disabled={disabled}>
                  {field("title", "学习目标", 200)}
                  {field("domain", "目标领域", 120)}
                  {field("purpose", "目标用途", 1000)}
                  {field("current_level", "已有基础", 2000)}
                  <label className="field-label">
                    包含的内容
                    <input
                      maxLength={2000}
                      value={(boundary.included_topics ?? []).join("、")}
                      onChange={(e) =>
                        updateBoundary({
                          included_topics: topics(e.target.value),
                        })
                      }
                    />
                  </label>
                  <label className="field-label">
                    暂不学习的内容
                    <input
                      maxLength={2000}
                      value={(boundary.excluded_topics ?? []).join("、")}
                      onChange={(e) =>
                        updateBoundary({
                          excluded_topics: topics(e.target.value),
                        })
                      }
                    />
                  </label>
                  <label className="field-label">
                    希望达到的深度
                    <select
                      aria-label="希望达到的深度"
                      value={boundary.target_depth ?? "unspecified"}
                      onChange={(e) =>
                        updateBoundary({
                          target_depth: e.target
                            .value as GoalInput["boundary"]["target_depth"],
                        })
                      }
                    >
                      <option value="unspecified">暂不确定</option>
                      <option value="basic">理解基础</option>
                      <option value="application">能够应用</option>
                      <option value="deep">深入原理</option>
                    </select>
                  </label>
                  <label className="field-label goal-field-wide">
                    完成标准与边界备注
                    <textarea
                      aria-label="完成标准与边界备注"
                      maxLength={2000}
                      value={boundary.notes ?? ""}
                      placeholder="例如：验收为完成一个小作品；无排除项"
                      onChange={(e) =>
                        updateBoundary({ notes: e.target.value })
                      }
                    />
                  </label>
                  {field(
                    "explanation_preference",
                    "讲解偏好",
                    500,
                    "例如：用例子讲解",
                  )}
                </fieldset>
                <button
                  className="secondary"
                  disabled={disabled || !conversation || !dirty}
                  onClick={saveDraft}
                >
                  保存草稿
                </button>
                {recoveryDraft && (
                  <GoalSuggestionReview
                    draft={draft}
                    proposed={recoveryDraft}
                    disabled={disabled}
                    title="另一窗口已保存的字段"
                    onAdopt={(next) => {
                      setDraft(next);
                      setReview(false);
                    }}
                  />
                )}
                {conversation?.mode === "model" &&
                  !conversation.draft_review &&
                  latest?.suggested_spec &&
                  !sameDraft(
                    latest.suggested_spec,
                    conversation.draft_spec,
                  ) && (
                    <GoalSuggestionReview
                      key={`${conversation?.conversation_id}-${conversation?.conversation_version}`}
                      draft={draft}
                      proposed={latest.suggested_spec}
                      disabled={disabled}
                      onAdopt={(next) => {
                        setDraft(next);
                        setReview(false);
                        setNotice("所选建议已放入草稿，请核对后保存。");
                      }}
                    />
                  )}
              </section>
            </div>
            {currentReview?.ready_to_confirm && reviewed && (
              <section
                className="goal-conversation-review"
                aria-label="目标确认稿"
              >
                <h3>确认稿：{reviewed.title}</h3>
                {conversation?.draft_review && (
                  <p className="goal-conversation-mode">
                    草稿规则检查 · 未调用模型
                  </p>
                )}
                <dl>
                  <dt>领域 / 用途</dt>
                  <dd>
                    {reviewed.domain} · {reviewed.purpose}
                  </dd>
                  <dt>已有基础</dt>
                  <dd>{reviewed.current_level}</dd>
                  <dt>学习范围</dt>
                  <dd>{reviewed.boundary.included_topics.join("、")}</dd>
                  <dt>排除内容</dt>
                  <dd>
                    {reviewed.boundary.excluded_topics.join("、") ||
                      "见边界备注"}
                  </dd>
                  <dt>深度 / 完成标准</dt>
                  <dd>
                    {
                      {
                        basic: "基础",
                        application: "应用",
                        deep: "深入",
                        unspecified: "待确定",
                      }[reviewed.boundary.target_depth]
                    }{" "}
                    · {reviewed.boundary.notes}
                  </dd>
                  <dt>讲解偏好</dt>
                  <dd>{reviewed.explanation_preference}</dd>
                </dl>
                {dirty && (
                  <p>草稿已修改，请先保存草稿或发送一轮，更新确认稿。</p>
                )}
                {needsAdoption && (
                  <p>建议尚未保存到草稿，请逐项采纳或填写后保存。</p>
                )}
                <label className="toggle-label">
                  <input
                    type="checkbox"
                    disabled={disabled || dirty || needsAdoption}
                    checked={review}
                    onChange={(e) => setReview(e.target.checked)}
                  />
                  我已核对这份确认稿，同意创建目标
                </label>
                <button
                  className="primary"
                  disabled={disabled || !review || dirty || needsAdoption}
                  onClick={confirm}
                >
                  确认目标
                </button>
              </section>
            )}
          </>
        )}
      </div>
    </Modal>
  );
}
