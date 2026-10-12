import { useEffect, useMemo, useState } from "react";
import CandidateReview from "../graph-changes/CandidateReview";
import { reviewCandidate } from "../graph-changes/candidate-review";
import Modal from "../../shared/components/Modal";
import JobOutcome from "./JobOutcome";
import type useAccountWorkspace from "./useAccountWorkspace";
export type AccountState = ReturnType<typeof useAccountWorkspace>;
export function algorithmLabel(mode?: string) {
  return mode === "mock"
    ? "模拟生成"
    : mode === "member_b_live"
      ? "AI 生成 · 待复核"
      : mode === "member_b_offline"
        ? "B 离线适配"
        : mode === "member_b_model"
          ? "模型生成 · 待复核"
          : "算法未配置";
}
export default function AccountAccess({
  account: a,
  onClose,
  onAdvanced,
  onActions,
  onEvidence,
  onLearning,
}: {
  account: AccountState;
  onClose: () => void;
  onAdvanced: () => void;
  onActions?: () => void;
  onEvidence?: () => void;
  onLearning?: () => void;
}) {
  const [mode, setMode] = useState<"login" | "register">("login"),
    [username, setUsername] = useState(""),
    [password, setPassword] = useState("");
  return (
    <Modal
      title="账号空间"
      onClose={() => {
        if (!a.busy) onClose();
      }}
    >
      <p className="modal-intro">
        账号与本地演示独立保存，不会自动上传本地记录。
      </p>
      {a.error && <p role="alert">{a.error}</p>}
      {a.session?.user ? (
        <>
          <div className="info-box">
            <p>
              {a.session.user.username}
              <br />
              {a.trees.length} 个学习目标
            </p>
          </div>
          <div className="modal-actions">
            <button
              className="secondary"
              disabled={a.busy}
              onClick={() => {
                a.guest();
                onClose();
              }}
            >
              使用本地演示
            </button>
            <button
              className="primary"
              disabled={a.busy}
              onClick={async () => {
                if (await a.enter()) onClose();
              }}
            >
              进入账号工作台
            </button>
          </div>
          <button
            className="text-button"
            disabled={a.busy}
            onClick={async () => {
              if (await a.logout()) onClose();
            }}
          >
            退出账号
          </button>
          {a.tree?.patches.some(p => p.status === 'proposed') && <button className="text-button" disabled={a.busy}
            onClick={() => {
              const patch = a.tree?.patches.find(p => p.status === 'proposed');
              onClose();
              if (patch) a.setPreview(patch);
            }}>查看地图变更</button>}
        </>
      ) : (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (await a.authenticate(mode, username.trim(), password)) {
              setPassword("");
              onClose();
            }
          }}
        >
          <div className="filter-chips">
            <button
              type="button"
              disabled={a.busy}
              className={mode === "login" ? "active" : ""}
              onClick={() => setMode("login")}
            >
              登录
            </button>
            <button
              type="button"
              disabled={a.busy}
              className={mode === "register" ? "active" : ""}
              onClick={() => setMode("register")}
            >
              注册
            </button>
          </div>
          <label className="field-label">
            账号
            <input
              required
              minLength={3}
              maxLength={40}
              pattern="[A-Za-z0-9_]{3,40}"
              title="3–40 位字母、数字或下划线"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              disabled={a.busy}
            />
          </label>
          <label className="field-label">
            密码
            <input
              required
              minLength={12}
              maxLength={128}
              type="password"
              autoComplete={
                mode === "login" ? "current-password" : "new-password"
              }
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={a.busy}
            />
          </label>
          <div className="modal-actions">
            <button
              type="button"
              className="secondary"
              disabled={a.busy}
              onClick={() => {
                a.guest();
                onClose();
              }}
            >
              使用本地演示
            </button>
            <button className="primary" disabled={a.busy}>
              {a.busy
                ? "连接中…"
                : mode === "login"
                  ? "登录工作台"
                  : "创建账号"}
            </button>
          </div>
        </form>
      )}
      {a.session?.user && <details className="advanced-tools"><summary>高级工具</summary>
        {onActions && <button className="text-button" onClick={onActions}>行动对话</button>}
        {onLearning && <button className="text-button" onClick={onLearning}>学习建议</button>}
        {onEvidence && <button className="text-button" onClick={onEvidence}>记录与复用</button>}
      </details>}
      <button className="text-button" disabled={a.busy} onClick={onAdvanced}>
        高级账号管理
      </button>
    </Modal>
  );
}
export function AccountCandidate({ account: a }: { account: AccountState }) {
  const [ack, setAck] = useState(false);
  const p = a.preview;
  const current = a.tree?.goal;
  const review = useMemo(
    () => (p ? reviewCandidate(p, current, a.tree?.graph, a.events) : null),
    [p, current, a.tree?.graph, a.events],
  );
  useEffect(
    () => setAck(false),
    [p, current?.goal_id, current?.goal_version, current?.graph_version],
  );
  if (!p || !review) return null;
  const valid = review.canAccept;
  return (
    <Modal
      title="审阅账号候选"
      wide
      className="candidate-dialog"
      onClose={() => {
        if (!a.busy) a.setPreview(null);
      }}
    >
      <p className="modal-intro">{p.reason}</p>
      <JobOutcome
        job={a.previewJob}
        busy={a.busy || Boolean(a.job)}
        onRetry={
          p.kind === "initial" && !current?.graph_version
            ? () => void a.queue("initial")
            : undefined
        }
      />
      <CandidateReview
        patch={p}
        review={review}
        onReviewUpdated={(summary) =>
          a.setPreview({ ...p, review_summary: summary })
        }
      />
      {!valid && (
        <p className="info-box">
          {p.status === "proposed"
            ? "候选待复核或基准版本已变化，目前只能预览、否决。"
            : "此候选已处理，仅供查看。"}
        </p>
      )}
      <label className="toggle-label">
        <input
          type="checkbox"
          checked={ack}
          disabled={a.busy || !valid}
          onChange={(e) => setAck(e.target.checked)}
        />
        我已阅读候选及来源提示
      </label>
      {a.error && <p role="alert">{a.error}</p>}
      <div className="modal-actions">
        <button
          className="secondary"
          disabled={a.busy || p.status !== "proposed"}
          onClick={() => void a.decide(false, false)}
        >
          否决候选
        </button>
        <button
          className="primary"
          disabled={a.busy || !valid || (!ack && p.warnings.length > 0)}
          onClick={() => void a.decide(true, ack)}
        >
          接受变更
        </button>
      </div>
    </Modal>
  );
}
