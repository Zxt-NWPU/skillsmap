import { useState } from "react";
import type {
  Scope,
  SelfReportRequest,
} from "../../../../../packages/contracts/api/contracts";
import Modal from "../../shared/components/Modal";
import "./self-report.css";

export type ReportTarget = {
  goalId: string;
  nodeId: string | null;
  title: string;
  scope: Scope;
  choices: string[];
  oldId?: string;
  note?: string;
  at?: string;
  agentConversationId?: string;
  agentActionId?: string;
};
const depthLabel = {
  basic: "基础理解",
  application: "能够应用",
  deep: "深入学习",
  unspecified: "深度未指定",
};
function localTime(at: string) {
  const date = new Date(at);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}
export default function SelfReportDialog({
  target: t,
  busy,
  error,
  canRetry,
  onSave,
  onRetry,
  onClose,
}: {
  target: ReportTarget;
  busy: boolean;
  error: string;
  canRetry: boolean;
  onSave: (body: SelfReportRequest) => Promise<boolean>;
  onRetry: () => Promise<boolean>;
  onClose: () => void;
}) {
  const [coverage, setCoverage] = useState(t.scope.coverage);
  const [freeScope, setFreeScope] = useState(t.scope.coverage.join("\n"));
  const [note, setNote] = useState(t.note ?? "");
  const [at, setAt] = useState(localTime(t.at ?? new Date().toISOString()));
  const [attempted, setAttempted] = useState(false);
  const pending = attempted && canRetry;
  const parts = t.nodeId
    ? coverage
    : freeScope
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean);
  const valid =
    parts.length > 0 &&
    parts.length <= 1000 &&
    parts.every((s) => s.length <= 300) &&
    new Set(parts).size === parts.length &&
    note.trim().length > 0 &&
    Boolean(at) &&
    Number.isFinite(Date.parse(at));
  return (
    <Modal
      title={t.oldId ? "更正学习自述" : "记录学习自述"}
      className="self-report-dialog"
      onClose={() => {
        if (!busy && !pending) onClose();
      }}
    >
      <p className="modal-intro">{t.title} · 自述未验证</p>
      {t.oldId && (
        <p className="report-hint">
          保存后以新记录替代这条自述，原记录仍在历史中。
        </p>
      )}
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (!valid || busy || pending) return;
          setAttempted(true);
          if (
            await onSave({
              goal_id: t.goalId,
              node_id: t.nodeId,
              scope: { ...t.scope, coverage: parts },
              note: note.trim(),
              occurred_at: new Date(at).toISOString(),
              supersedes_event_id: t.oldId ?? null,
            })
          )
            onClose();
        }}
      >
        <fieldset disabled={busy || pending} className="report-fields">
          {t.nodeId ? (
            <fieldset className="report-coverage">
              <legend>学过的范围</legend>
              {t.choices.map((part) => (
                <label key={part}>
                  <input
                    type="checkbox"
                    checked={coverage.includes(part)}
                    onChange={(e) =>
                      setCoverage((previous) =>
                        e.target.checked
                          ? [...previous, part]
                          : previous.filter((s) => s !== part),
                      )
                    }
                  />
                  <span>{part}</span>
                </label>
              ))}
            </fieldset>
          ) : (
            <label>
              学过的内容（每行一项）
              <textarea
                aria-label="学过的内容"
                value={freeScope}
                onChange={(e) => setFreeScope(e.target.value)}
                placeholder="例如：用 Python 读取 CSV 文件"
                rows={3}
                maxLength={12000}
              />
              <small>先保存原始自述，稍后再对齐知识节点。</small>
            </label>
          )}
          <p className="report-scope-meta">
            {depthLabel[t.scope.depth]} · {t.scope.context}
          </p>
          <label>
            学习说明
            <textarea
              aria-label="学习说明"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              rows={3}
              placeholder="学了哪些内容？完成了什么练习？"
              maxLength={2000}
              required
            />
          </label>
          <label>
            学习时间
            <input
              type="datetime-local"
              aria-label="学习时间"
              value={at}
              onChange={(e) => setAt(e.target.value)}
              required
            />
          </label>
        </fieldset>
        {!parts.length && (
          <p className="report-hint">请选择或填写至少一项学习内容。</p>
        )}
        {attempted && error && (
          <p role="alert" className="report-hint">
            {error}
          </p>
        )}
        {pending && (
          <p className="report-hint">保存结果未确认，请先重试这次保存。</p>
        )}
        <div className="modal-actions">
          <button
            type="button"
            className="secondary"
            disabled={busy || pending}
            onClick={onClose}
          >
            取消
          </button>
          {pending ? (
            <button
              type="button"
              className="primary"
              disabled={busy}
              onClick={async () => {
                if (await onRetry()) onClose();
              }}
            >
              {busy ? "保存中…" : "重试这次保存"}
            </button>
          ) : (
            <button type="submit" className="primary" disabled={!valid || busy}>
              {busy ? "保存中…" : t.oldId ? "保存更正" : "确认保存自述"}
            </button>
          )}
        </div>
      </form>
    </Modal>
  );
}
