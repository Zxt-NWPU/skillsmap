import type {
  AgentAction,
  ExecutionTrace,
  GraphPatch,
} from "../../../../../packages/contracts/api/contracts";
import { ArrowUpRight, RefreshCw } from "lucide-react";
import { safeSourceUrl } from "../graph-changes/candidate-review";
import ExecutionProgress from "./ExecutionProgress";
import { publicRequestMessage } from "../../shared/components/RequestDiagnostics";
import RoundChanges from "./RoundChanges";

const stateLabel = {
  completed: "已完成",
  awaiting_review: "待审查",
  queued: "生成中",
  failed: "待继续",
  cancelled: "已停止",
  rejected: "已否决",
};
export default function AgentActionCard({
  action: a,
  onReview,
  onRefresh,
  onStop,
  onDismiss,
  onVisitNode,
  busy,
  patch,
  showExecution = true,
}: {
  action: AgentAction;
  onReview: (action: AgentAction) => void;
  onRefresh: () => void;
  onStop: () => void;
  onDismiss?: (action: AgentAction) => void;
  onVisitNode?: (id: string) => void;
  busy: boolean;
  patch?: GraphPatch;
  showExecution?: boolean;
}) {
  const questions = Array.isArray(a.data.questions)
    ? a.data.questions.filter((q): q is string => typeof q === "string")
    : [];
  const plan = (a.data.plan ?? {}) as {
    actions?: { target_node_id?: string; kind?: string }[];
  };
  const names = (a.data.node_titles ?? {}) as Record<string, string>;
  const resources = (
    Array.isArray(a.data.resources) ? a.data.resources : []
  ) as { resource?: { resource_id: string; title: string; url: string } }[];
  const reviewable = Boolean(
    a.goal_conversation_id || a.patch_id || a.kind === "learning_report",
  );
  // Draft organization stays backstage while the assistant is simply chatting.
  if (a.data.automatic && a.data.needs_input) return null;
  if (a.kind === "answer" && a.status === "completed" && !a.data.memories && !a.data.ability_observations && !a.data.learning_plan && !a.data.practice && !a.data.wiki_version &&
      (a.data.learner_state_updated || a.data.diagnostic_question || a.data.diagnostic_resolution)) return null;
  const hasObservations = Array.isArray(a.data.ability_observations) && a.data.ability_observations.length > 0;
  const hasMemories = Array.isArray(a.data.memories) && a.data.memories.length > 0;
  if ((a.data.learning_plan || a.data.practice || hasObservations || hasMemories) && a.status === "completed")
    return <RoundChanges action={a} patch={patch} />;
  if (a.data.agent_recommendation && a.status === "completed") return null;
  if (
    a.data.automatic &&
    a.status === "completed" &&
    (a.patch_id || a.kind === "learning_report")
  )
    return <RoundChanges action={a} patch={patch} />;
  if (a.kind === "answer" && a.status === "completed" && !a.data.wiki_version && !a.patch_id) return null;
  return (
    <section className="agent-action-card" data-status={a.status} aria-label={a.title}>
      <header>
        <strong>{a.title}</strong>
        <small>
          {a.status === "queued" && a.data.job_status !== "running"
            ? "已排队"
            : a.data.automatic && a.data.needs_input
              ? "对话中"
              : a.data.verification_pending
                ? "AI 草稿"
                : stateLabel[a.status]}
        </small>
      </header>
      {typeof a.data.target_title === "string" && <p>{a.data.target_title}</p>}
      {showExecution && <ExecutionProgress
        value={a.data.execution as ExecutionTrace | undefined}
        active={a.status === "queued"}
        compact
      />}
      {a.status === "failed" && (
          <p className="agent-action-error">
            {publicRequestMessage((a.data.job_error as { message?: string } | null)?.message ?? "这轮处理暂未完成", true,
              a.job_id ? "地图更新尚未完成，现有节点已保留。稍后可以继续。" : undefined)}
          </p>
        )}
      {(a.status === "awaiting_review" ? questions.slice(0, 3) : []).map(
        (q) => (
          <p key={q}>{q}</p>
        ),
      )}
      {a.kind === "learning_report" && <p>{a.instruction}</p>}
      {a.kind === "next_steps" &&
        (plan.actions ?? []).slice(0, 3).map((item, i) =>
          item.target_node_id && names[item.target_node_id] && onVisitNode ? (
            <button
              key={i}
              disabled={busy}
              onClick={() => onVisitNode(item.target_node_id!)}
            >
              {names[item.target_node_id]} <ArrowUpRight size={14} />
            </button>
          ) : (
            <p key={i}>{names[item.target_node_id ?? ""] ?? "补充目标信息"}</p>
          ),
        )}
      {a.kind === "resources" && resources.length === 0 && (
        <p>此节点暂无已收录资料</p>
      )}
      {a.kind === "resources" &&
        resources.slice(0, 5).map(
          ({ resource: r }) =>
            r &&
            safeSourceUrl(r.url) && (
              <a
                key={r.resource_id}
                href={r.url}
                target="_blank"
                rel="noopener noreferrer"
              >
                {r.title}
                <ArrowUpRight size={14} />
              </a>
            ),
        )}
      {a.status === "awaiting_review" && reviewable && !a.data.automatic && (
        <button disabled={busy} onClick={() => onReview(a)}>
          查看
          <ArrowUpRight size={14} />
        </button>
      )}
      {a.status === "awaiting_review" &&
        onDismiss &&
        (a.kind === "learning_report" || a.kind === "goal_draft") && (
          <button disabled={busy} onClick={() => onDismiss(a)}>
            {a.kind === "learning_report" ? "暂不记录" : "暂不创建"}
          </button>
        )}
      {a.job_id && !a.patch_id && a.status === "queued" && !a.data.automatic && (
        <button disabled={busy} onClick={onRefresh}>
          <RefreshCw size={14} />
          更新进度
        </button>
      )}
      {a.job_id && a.status === "queued" && !a.data.automatic && (
        <button disabled={busy} onClick={onStop}>
          停止生成
        </button>
      )}
    </section>
  );
}
