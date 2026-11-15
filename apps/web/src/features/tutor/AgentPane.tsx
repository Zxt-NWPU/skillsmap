import type { AIStatus } from "../../../../../packages/contracts/api/contracts";
import {
  lazy,
  Suspense,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type PointerEvent,
  type KeyboardEvent,
} from "react";
import {
  ArrowUpRight,
  GripVertical,
  PanelRightClose,
  Send,
  Sparkles,
  Columns2,
  ImagePlus,
  X,
  Square,
  Plus,
  RefreshCw,
  MessageSquarePlus,
  MoreHorizontal,
  ArrowDown,
} from "lucide-react";
import type {
  AIChatImage,
  AIChatSource,
  AgentAction,
  ExecutionTrace,
  GraphPatch,
} from "../../../../../packages/contracts/api/contracts";
import AgentActionCard from "./AgentActionCard";
import ExecutionProgress from "./ExecutionProgress";
import ReplyActions from "./ReplyActions";
import type { AssistantMessage } from "./use-ai-chat";
import { containsExecutionTrace, mergeExecutionTraces } from "./execution-display";
import { BRAND } from "../../shared/lib/brand";
import "./assistant.css";
import type { RequestDiagnostic } from "../../shared/components/RequestDiagnostics";
const MarkdownAnswer = lazy(() => import("./MarkdownAnswer"));
function displayedSources(text: string, sources: AIChatSource[]) {
  const ids = new Set([...text.matchAll(/\[(S\d+)\]/g)].map((m) => m[1]));
  const cited = sources.filter((s) => ids.has(s.citation_id));
  return cited.length ? cited : sources;
}
type Props = {
  title: string;
  style: string;
  setStyle: (value: string) => void;
  messages: AssistantMessage[];
  hasHistory?: boolean;
  historyLoading?: boolean;
  contextCompacted?: boolean;
  onLoadHistory?: () => Promise<void>;
  patches?: GraphPatch[];
  mode: "live" | "mock" | "unavailable";
  model?: string;
  error: string;
  diagnostic?: RequestDiagnostic | null;
  elapsed?: number;
  execution?: ExecutionTrace;
  executionJobId?: string;
  cooldown?: number;
  statusFailed?: boolean;
  onRefreshStatus?: () => void;
  onDismissError?: () => void;
  image: AIChatImage | null;
  onAttach: (file: File) => Promise<void>;
  onClearImage: () => void;
  visionReady: boolean;
  searchReady: boolean;
  searchProvider?: AIStatus["search_provider"];
  useSearch: boolean;
  onSearch: (value: boolean) => void;
  message: string;
  setMessage: (value: string) => void;
  busy: boolean;
  processing?: boolean;
  canCancel: boolean;
  mapTaskRunning?: boolean;
  onStopMap?: () => void;
  onCancel: () => void;
  onSend: () => void;
  onClose: () => void;
  onNewGoal: () => void;
  onReviewAction?: (action: AgentAction) => void;
  onRefreshConversation?: () => void;
  onNewConversation?: () => void;
  onManageConversations?: () => void;
  onEvidenceCheck?: () => void;
  conversations?: {
    conversation_id: string;
    title: string;
    updated_at: string;
  }[];
  conversationId?: string;
  onSelectConversation?: (id: string) => void;
  onStopAction?: (jobId: string) => void;
  onDismissAction?: (action: AgentAction) => void;
  onVisitNode?: (id: string) => void;
  width: number;
  minWidth: number;
  maxWidth: number;
  onWidth: (width: number) => void;
  onReset: () => void;
};
export default function AgentPane(p: Props) {
  const activeJobAttached = Boolean(p.executionJobId && p.messages.some(m =>
    m.actions?.some(a => a.job_id === p.executionJobId && a.status === "queued")));
  const executionAlreadyShown = p.messages.some(m => m.role === "assistant" &&
    containsExecutionTrace(mergeExecutionTraces(m.execution,
      ...(m.actions ?? []).map(a => a.data.execution as ExecutionTrace | undefined)), p.execution));
  const explanationStyles = [
    "用直觉和类比",
    "先看代码示例",
    "从公式推导",
    "苏格拉底式提问",
  ];
  const pane = useRef<HTMLElement>(null),
    input = useRef<HTMLTextAreaElement>(null),
    scroll = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; width: number } | null>(null);
  const pinned = useRef(true);
  const lastCount = useRef(0);
  const [showLatest, setShowLatest] = useState(false);
  const toLatest = () => {
    pinned.current = true;
    if (scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
    setShowLatest(false);
  };
  const menu = useRef<HTMLDetailsElement>(null);
  const menuAction = (action: () => void) => {
    if (menu.current) menu.current.open = false;
    action();
  };
  useEffect(() => {
    input.current?.focus({ preventScroll: true });
  }, []);
  useEffect(() => {
    const closeMenu = (event: globalThis.PointerEvent) => {
      if (menu.current?.open && !menu.current.contains(event.target as Node))
        menu.current.open = false;
    };
    document.addEventListener("pointerdown", closeMenu);
    return () => document.removeEventListener("pointerdown", closeMenu);
  }, []);
  useLayoutEffect(() => {
    pinned.current = true;
    lastCount.current = 0;
    toLatest();
  }, [p.conversationId]);
  useLayoutEffect(() => {
    const ownMessage =
      p.messages.length > lastCount.current &&
      p.messages.at(-1)?.role === "user";
    lastCount.current = p.messages.length;
    if (pinned.current || ownMessage) toLatest();
    const observer = new ResizeObserver(() => {
      if (pinned.current) toLatest();
    });
    scroll.current
      ?.querySelectorAll(".chat-bubble, .agent-thinking, .agent-activity")
      .forEach((element) => observer.observe(element));
    return () => observer.disconnect();
  }, [p.messages, p.processing, p.execution]);
  useLayoutEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(160, Math.max(66, el.scrollHeight))}px`;
  }, [p.message, p.width]);
  const resize = (width: number) =>
    p.onWidth(Math.max(p.minWidth, Math.min(p.maxWidth, width)));
  const start = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    drag.current = { x: event.clientX, width: p.width };
    event.currentTarget.dataset.resizing="true";
    event.currentTarget.setPointerCapture(event.pointerId);
  };
  const keyboard = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    resize(
      event.key === "Home"
        ? p.minWidth
        : event.key === "End"
          ? p.maxWidth
          : p.width + (event.key === "ArrowLeft" ? 40 : -40),
    );
  };
  return (
    <aside
      className="agent-pane"
      ref={pane}
      aria-label="AI 学习助手"
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          if (menu.current?.open) {
            menu.current.open = false;
            menu.current.querySelector<HTMLElement>("summary")?.focus();
            return;
          }
          p.onClose();
        }
        if (event.key !== "Tab" || window.innerWidth > 760) return;
        const focusable = [
          ...(pane.current?.querySelectorAll<HTMLElement>(
            'button:not(:disabled), input, textarea, select, summary, [tabindex="0"]',
          ) ?? []),
        ].filter((el) => el.getClientRects().length);
        const first = focusable[0],
          last = focusable.at(-1);
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first?.focus();
        }
      }}
    >
      <div
        className="agent-resizer"
        role="separator"
        aria-label="调整 AI 对话宽度"
        aria-orientation="vertical"
        aria-valuemin={Math.round(p.minWidth)}
        aria-valuemax={Math.round(p.maxWidth)}
        aria-valuenow={Math.round(p.width)}
        tabIndex={0}
        onKeyDown={keyboard}
        onPointerDown={start}
        onPointerMove={(e) => {
          if (drag.current)
            resize(drag.current.width + drag.current.x - e.clientX);
        }}
        onPointerUp={(e) => {
          drag.current = null;
          delete e.currentTarget.dataset.resizing;
          if (e.currentTarget.hasPointerCapture(e.pointerId))
            e.currentTarget.releasePointerCapture(e.pointerId);
        }}
        onLostPointerCapture={(e) => {
          drag.current = null;
          delete e.currentTarget.dataset.resizing;
        }}
      >
        <GripVertical size={15} />
      </div>
      <header className="agent-header">
        <div>
          <Sparkles size={17} />
          <strong>{BRAND.name}</strong>
          {p.mode !== "live" && <span>{p.mode === "mock" ? "演示" : "暂不可用"}</span>}
        </div>
        <div>
          {p.onNewConversation && (
            <button
              title="新会话"
              aria-label="新会话"
              disabled={p.busy}
              onClick={p.onNewConversation}
            >
              <MessageSquarePlus size={17} />
            </button>
          )}
          <details className="agent-header-menu" ref={menu}>
            <summary aria-label="对话选项" title="对话选项">
              <MoreHorizontal size={18} />
            </summary>
            <div className="agent-menu-content">
              <button
                aria-label="创建学习目标"
                disabled={p.busy}
                onClick={() => menuAction(p.onNewGoal)}
              >
                <Plus size={16} />
                新学习目标
              </button>
              {p.onRefreshConversation && (
                <button
                  aria-label="恢复对话"
                  disabled={p.busy}
                  onClick={() => menuAction(p.onRefreshConversation!)}
                >
                  <RefreshCw size={16} />
                  刷新对话
                </button>
              )}
              <button
                className="agent-reset-width"
                aria-label="恢复半屏宽度"
                onClick={() => menuAction(p.onReset)}
              >
                <Columns2 size={16} />
                恢复半屏
              </button>
              {p.onManageConversations && <button onClick={() => menuAction(p.onManageConversations!)}><MessageSquarePlus size={16}/>管理对话</button>}
              {p.onEvidenceCheck && <button onClick={() => menuAction(p.onEvidenceCheck!)}>范围检查</button>}
              {!p.onManageConversations && Boolean(p.conversations?.length) && (
                <label className="agent-menu-history">
                  历史会话
                  <select
                    className="agent-history-select"
                    aria-label="历史会话"
                    value={p.conversationId ?? ""}
                    disabled={p.busy}
                    onChange={(e) =>
                      menuAction(() => p.onSelectConversation?.(e.target.value))
                    }
                  >
                    <option value="">新会话</option>
                    {p.conversations?.map((c) => (
                      <option key={c.conversation_id} value={c.conversation_id}>
                        {c.title} ·{" "}
                        {new Date(c.updated_at).toLocaleDateString("zh-CN", {
                          month: "numeric",
                          day: "numeric",
                        })}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <details className="agent-preferences">
                <summary>讲解偏好</summary>
                <div>
                  <label>
                    讲解方式
                    <select
                      value={p.style}
                      onChange={(e) => p.setStyle(e.target.value)}
                    >
                      {!explanationStyles.includes(p.style) && (
                        <option>{p.style}</option>
                      )}
                      {explanationStyles.map((style) => (
                        <option key={style}>{style}</option>
                      ))}
                    </select>
                  </label>
                  <input
                    aria-label="自定义讲解方式"
                    placeholder="也可以直接在聊天里告诉我"
                    onChange={(e) => {
                      if (e.target.value) p.setStyle(e.target.value);
                    }}
                  />
                </div>
              </details>
            </div>
          </details>
          <button
            aria-label="关闭 AI 对话"
            title="收起对话"
            onClick={p.onClose}
          >
            <PanelRightClose size={18} />
          </button>
        </div>
      </header>
      {p.title &&
        p.title !== "选择一个知识点" &&
        p.title !== "开始你的学习旅程" && (
          <div className="agent-context">
            <strong>{p.title}</strong>
          </div>
        )}
      <div
        className="chat-messages agent-messages"
        ref={scroll}
        aria-live="polite"
        onScroll={() => {
          const el = scroll.current;
          if (!el) return;
          pinned.current =
            el.scrollHeight - el.scrollTop - el.clientHeight < 64;
          setShowLatest(!pinned.current);
        }}
      >
        {p.hasHistory && <button className="text-button agent-history-load" disabled={p.historyLoading} onClick={async()=>{
          pinned.current=false;const height=scroll.current?.scrollHeight ?? 0;
          await p.onLoadHistory?.();requestAnimationFrame(()=>{if(scroll.current)scroll.current.scrollTop+=scroll.current.scrollHeight-height;});
        }}>{p.historyLoading ? "正在读取…" : "查看更早的对话"}</button>}
        {p.contextCompacted && <small className="agent-context-note">上下文已整理，原始对话已保留</small>}
        {!p.messages.length ? (
          <div className="agent-welcome">
            <Sparkles size={34} />
            <h2>今天想学什么？</h2>
            {[
              "帮我理清学习目标和边界",
              "这个知识点应该怎么开始学？",
              "根据我的基础建议下一步",
            ].map((question) => (
              <button key={question} onClick={() => p.setMessage(question)}>
                {question}
                <ArrowUpRight size={15} />
              </button>
            ))}
          </div>
        ) : (
          p.messages.map((m, i) => (
            <article
              className={`chat-bubble ${m.role}`}
              aria-label={m.role === "user" ? "用户消息" : "助手回复"}
              key={m.id ?? i}
            >
              {m.role === "assistant" && <ExecutionProgress value={mergeExecutionTraces(m.execution,
                ...(m.actions ?? []).map(a => a.job_id === p.executionJobId && a.status === "queued" && p.execution
                  ? p.execution : a.data.execution as ExecutionTrace | undefined))}
                active={m.actions?.some(a => a.status === "queued")} compact />}
              {m.mock && (
                <small className="assistant-image-name">演示回复</small>
              )}
              {m.imageName && (
                <small className="assistant-image-name">
                  图片 · {m.imageName}
                </small>
              )}
              {m.contextTitle && m.contextTitle !== p.title && (
                <small className="assistant-message-context">
                  {m.contextTitle}
                </small>
              )}
              {m.role === "assistant" ? (
                <Suspense fallback={<p>{m.text}</p>}>
                  <MarkdownAnswer text={m.text} sources={m.result?.sources} />
                </Suspense>
              ) : (
                <p>{m.text}</p>
              )}
              {m.result && (
                <>
                  {m.result.sources.length > 0 && (
                    <details
                      className="assistant-sources"
                      aria-label={m.result.usage.search_calls === 0 && !/\[S\d+\]/.test(m.text) ? "可用资料" : "参考资料"}
                    >
                      <summary>{m.result.usage.search_calls === 0 && !/\[S\d+\]/.test(m.text) ? "可用资料" : "参考资料"} · {displayedSources(m.text, m.result.sources).length}</summary>
                      {displayedSources(m.text, m.result.sources).map((source) => (
                        <a
                          key={source.citation_id}
                          href={source.url}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          <span>
                            [{source.citation_id}] {source.title}
                          </span>
                          <ArrowUpRight size={14} />
                        </a>
                      ))}
                    </details>
                  )}
                  {m.result.warnings.includes(
                    "回答包含未提供的链接或引用，已隐藏；请以下方实际搜索来源为准。",
                  ) && (
                    <details className="assistant-notes">
                      <summary>引用说明</summary>
                      <small>未核实的链接或引用已省略。</small>
                    </details>
                  )}
                </>
              )}
              {m.actions?.map((a) => (
                <AgentActionCard
                  key={a.action_id}
                  action={a}
                  patch={p.patches?.find(
                    (patch) => patch.patch_id === a.patch_id,
                  )}
                  showExecution={false}
                  busy={p.busy}
                  onReview={(action) => p.onReviewAction?.(action)}
                  onRefresh={() => p.onRefreshConversation?.()}
                  onStop={() => a.job_id && p.onStopAction?.(a.job_id)}
                  onDismiss={p.onDismissAction}
                  onVisitNode={p.onVisitNode}
                />
              ))}
              {m.role === "assistant" && <ReplyActions text={m.text} />}
            </article>
          ))
        )}
        {(p.processing ?? p.busy) && !p.execution?.steps.length && !activeJobAttached && (
          <div className="agent-thinking" role="status">
            <i />
            <i />
            <i />
            正在处理{(p.elapsed ?? 0) > 0 ? ` · ${p.elapsed} 秒` : "…"}
          </div>
        )}
        {!activeJobAttached && !executionAlreadyShown && <ExecutionProgress
          value={p.execution}
          active={p.processing ?? p.busy}
          compact
        />}
      </div>
      <form
        className="chat-input agent-composer"
        onSubmit={(e) => {
          e.preventDefault();
          p.onSend();
        }}
      >
        {showLatest && (
          <button
            type="button"
            className="agent-jump-latest"
            onClick={toLatest}
            aria-label="回到最新消息"
          >
            <ArrowDown size={14} />
            最新消息
          </button>
        )}
        {p.error && (
          <div className="assistant-error" role="alert">
            <span>{p.error}</span>
            <button type="button" className="icon-button small" aria-label="关闭提示" onClick={p.onDismissError}><X size={14} /></button>
          </div>
        )}
        {p.statusFailed && (
          <div role="alert" className="assistant-error">
            无法读取服务状态，输入已保留。
            <button
              type="button"
              className="text-button"
              onClick={p.onRefreshStatus}
            >
              刷新服务状态
            </button>
          </div>
        )}
        {(p.cooldown ?? 0) > 0 && (
          <small role="status">{p.cooldown} 秒后可手动发送</small>
        )}
        {p.image && (
          <div className="assistant-attachment">
            <img src={p.image.data_url} alt="待发送的学习图片" />
            <span>{p.image.name}</span>
            <button
              type="button"
              aria-label="移除图片"
              onClick={p.onClearImage}
              disabled={p.busy}
            >
              <X size={15} />
            </button>
          </div>
        )}
        {p.mapTaskRunning && <p role="status">地图生成中，可继续发送；新消息将在地图完成后处理。</p>}
        <textarea
          ref={input}
          aria-label="向 AI 提问"
          placeholder="告诉我你的目标，或继续问一个问题…"
          value={p.message}
          onChange={(e) => p.setMessage(e.target.value)}
          onKeyDown={(e) => {
            if (
              e.key === "Enter" &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault();
              if (!p.busy && (p.message.trim() || p.image)) p.onSend();
            }
          }}
        />
        <footer>
          {p.mapTaskRunning && <button className="text-button" type="button" onClick={p.onStopMap}>停止建图</button>}
          {p.mode === "live" && <details className="agent-attachment-menu">
            <summary aria-label="添加附件" title="添加附件"><Plus size={19} /></summary>
            <label className="assistant-upload" aria-disabled={!p.visionReady || p.busy}>
              <ImagePlus size={15} />添加图片
              <input type="file" aria-label="上传学习图片" accept="image/png,image/jpeg,image/webp"
                disabled={!p.visionReady || p.busy} onChange={(e) => {
                  const file = e.currentTarget.files?.[0]; e.currentTarget.value = "";
                  e.currentTarget.closest("details")?.removeAttribute("open");
                  if (file) void p.onAttach(file);
                }} />
            </label>
          </details>}
          <span className="composer-shortcut">Enter 发送 · Shift + Enter 换行</span>
          <button
            className="primary"
            type={p.canCancel ? "button" : "submit"}
            aria-label={p.canCancel ? "停止" : "发送问题"}
            title={p.canCancel ? "停止" : "发送"}
            onClick={p.canCancel ? (event) => {event.preventDefault();p.onCancel();} : undefined}
            disabled={
              !p.canCancel && (p.busy ||
              p.mode === "unavailable" ||
              (p.cooldown ?? 0) > 0 ||
              (!p.message.trim() && !p.image))
            }
          >
            {p.canCancel ? <Square size={13} fill="currentColor" /> : <Send size={16} />}
          </button>
        </footer>
      </form>
    </aside>
  );
}
