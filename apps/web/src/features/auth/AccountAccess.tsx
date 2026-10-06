import { useState } from "react";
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
}: {
  account: AccountState;
  onClose: () => void;
  onAdvanced: () => void;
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
              {a.session.user.username} ·{" "}
              {algorithmLabel(a.session.algorithm_mode)}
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
      <button className="text-button" disabled={a.busy} onClick={onAdvanced}>
        高级账号管理
      </button>
    </Modal>
  );
}
export function AccountCandidate({ account: a }: { account: AccountState }) {
  const [ack, setAck] = useState(false);
  const p = a.preview;
  if (!p) return null;
  const current = a.tree?.goal;
  const valid =
    p.status === "proposed" &&
    p.validation.structural === "passed" &&
    p.validation.semantic === "passed" &&
    current?.goal_id === p.goal_id &&
    current.goal_version === p.base_goal_version &&
    current.graph_version === p.base_graph_version;
  const statuses = { passed: "通过", failed: "未通过", pending: "待复核" };
  const labels = {
    add_node: "添加知识点",
    update_node: "更新知识点",
    add_edge: "添加关系",
    remove_node: "移除知识点",
    remove_edge: "移除关系",
  };
  const relations = {
    prerequisite: "先修",
    composition: "章节",
    application: "发展与应用",
  };
  return (
    <Modal
      title="审阅账号候选"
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
      <p className="tag">
        {p.content_status === "mock"
          ? "模拟候选"
          : p.content_status === "source_missing"
            ? "来源不足"
            : "有来源候选"}{" "}
        · 结构{statuses[p.validation.structural]} · 语义
        {statuses[p.validation.semantic]}
      </p>
      <div className="account-operation-list">
        {p.operations.map((op, i) => (
          <div key={i}>
            {labels[op.op]} ·{" "}
            {"value" in op
              ? "title" in op.value
                ? op.value.title
                : relations[op.value.relation]
              : "node_id" in op
                ? (a.tree?.graph?.nodes.find((n) => n.node_id === op.node_id)
                    ?.title ?? "历史知识点")
                : "现有连接"}
          </div>
        ))}
      </div>
      {[...p.warnings, ...p.validation.issues].map((w, i) => (
        <p key={i} className="modal-intro">
          {w}
        </p>
      ))}
      {!valid && (
        <p className="info-box">
          候选待复核或基准版本已变化，目前只能预览、否决。
        </p>
      )}
      <label className="toggle-label">
        <input
          type="checkbox"
          checked={ack}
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
