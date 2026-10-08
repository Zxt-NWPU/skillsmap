import {
  lazy,
  Suspense,
  useEffect,
  useRef,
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
  Globe,
  Plus,
} from "lucide-react";
import type { AIChatImage } from "../../../../../packages/contracts/api/contracts";
import type { AssistantMessage } from "./use-ai-chat";
import "./assistant.css";
import RequestDiagnostics, {
  type RequestDiagnostic,
} from "../../shared/components/RequestDiagnostics";
const MarkdownAnswer = lazy(() => import("./MarkdownAnswer"));
type Props = {
  title: string;
  style: string;
  setStyle: (value: string) => void;
  messages: AssistantMessage[];
  mode: "live" | "mock" | "unavailable";
  error: string;
  diagnostic?: RequestDiagnostic | null;
  elapsed?: number;
  cooldown?: number;
  statusFailed?: boolean;
  onRefreshStatus?: () => void;
  image: AIChatImage | null;
  onAttach: (file: File) => Promise<void>;
  onClearImage: () => void;
  visionReady: boolean;
  searchReady: boolean;
  useSearch: boolean;
  onSearch: (value: boolean) => void;
  message: string;
  setMessage: (value: string) => void;
  busy: boolean;
  canCancel: boolean;
  onCancel: () => void;
  onSend: () => void;
  onClose: () => void;
  onNewGoal: () => void;
  width: number;
  minWidth: number;
  maxWidth: number;
  onWidth: (width: number) => void;
  onReset: () => void;
};
export default function AgentPane(p: Props) {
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
  useEffect(() => {
    input.current?.focus({ preventScroll: true });
  }, []);
  useEffect(() => {
    if (scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [p.messages.length, p.busy]);
  const resize = (width: number) =>
    p.onWidth(Math.max(p.minWidth, Math.min(p.maxWidth, width)));
  const start = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    drag.current = { x: event.clientX, width: p.width };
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
          p.onClose();
        }
        if (event.key !== "Tab" || window.innerWidth > 760) return;
        const focusable = [
          ...(pane.current?.querySelectorAll<HTMLElement>(
            'button:not(:disabled), input, textarea, select, [tabindex="0"]',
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
          if (e.currentTarget.hasPointerCapture(e.pointerId))
            e.currentTarget.releasePointerCapture(e.pointerId);
        }}
        onLostPointerCapture={() => {
          drag.current = null;
        }}
      >
        <GripVertical size={15} />
      </div>
      <header className="agent-header">
        <div>
          <Sparkles size={17} />
          <strong>SkillsMap</strong>
          <span>
            {p.mode === "live"
              ? "AI 对话"
              : p.mode === "mock"
                ? "模拟对话"
                : "AI 待配置"}
          </span>
        </div>
        <div>
          <button
            aria-label="创建学习目标"
            title="新目标"
            disabled={p.busy}
            onClick={p.onNewGoal}
          >
            <Plus size={17} />
          </button>
          <button
            aria-label="恢复半屏宽度"
            title="恢复半屏"
            onClick={p.onReset}
          >
            <Columns2 size={17} />
          </button>
          <button aria-label="关闭 AI 对话" onClick={p.onClose}>
            <PanelRightClose size={18} />
          </button>
        </div>
      </header>
      <div className="agent-context">
        <span>上下文</span>
        <strong>{p.title}</strong>
      </div>
      <details className="agent-preferences">
        <summary>讲解方式 · {p.style}</summary>
        <div>
          <label>
            你想怎样听讲？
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
            placeholder="写下自己的讲解偏好"
            onChange={(e) => {
              if (e.target.value) p.setStyle(e.target.value);
            }}
          />
        </div>
      </details>
      <div
        className="chat-messages agent-messages"
        ref={scroll}
        aria-live="polite"
      >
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
            <article className={`chat-bubble ${m.role}`} key={i}>
              <span>
                {m.role === "assistant"
                  ? m.mock
                    ? "SkillsMap · 模拟"
                    : "SkillsMap"
                  : "你"}
              </span>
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
                  <MarkdownAnswer text={m.text} />
                </Suspense>
              ) : (
                <p>{m.text}</p>
              )}
              {m.result && (
                <>
                  {m.result.sources.length > 0 && (
                    <div
                      className="assistant-sources"
                      aria-label="本次搜索资料来源"
                    >
                      <strong>资料来源 · 搜索摘要</strong>
                      {m.result.sources.map((source) => (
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
                    </div>
                  )}
                  {m.result.warnings.length > 0 && (
                    <details className="assistant-notes">
                      <summary>回复说明 · {m.result.warnings.length}</summary>
                      {m.result.warnings.map((warning) => (
                        <small className="assistant-warning" key={warning}>
                          {warning}
                        </small>
                      ))}
                    </details>
                  )}
                </>
              )}
            </article>
          ))
        )}
        {p.busy && (
          <div className="agent-thinking" role="status">
            <i />
            <i />
            <i />
            等待回复{(p.elapsed ?? 0) > 0 ? ` · ${p.elapsed} 秒` : "…"}
          </div>
        )}
      </div>
      <form
        className="chat-input agent-composer"
        onSubmit={(e) => {
          e.preventDefault();
          p.onSend();
        }}
      >
        {p.error && (
          <div className="assistant-error" role="alert">
            {p.error}
          </div>
        )}
        <RequestDiagnostics
          value={p.diagnostic}
          onRefresh={p.onRefreshStatus}
        />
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
        {p.canCancel && (
          <button type="button" className="assistant-stop" onClick={p.onCancel}>
            停止请求
          </button>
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
        {p.mode === "live" && (
          <div className="assistant-tools">
            <label
              className="assistant-upload"
              aria-disabled={!p.visionReady || p.busy}
            >
              <ImagePlus size={15} />
              添加图片
              <input
                type="file"
                aria-label="上传学习图片"
                accept="image/png,image/jpeg,image/webp"
                disabled={!p.visionReady || p.busy}
                onChange={(e) => {
                  const file = e.currentTarget.files?.[0];
                  e.currentTarget.value = "";
                  if (file) void p.onAttach(file);
                }}
              />
            </label>
            <label
              className="assistant-search"
              title="只对本次发送生效；失败重试需重新勾选"
            >
              <input
                type="checkbox"
                aria-label="联网查资料"
                checked={p.useSearch}
                disabled={!p.searchReady || p.busy}
                onChange={(e) => p.onSearch(e.target.checked)}
              />
              <Globe size={15} />
              联网查资料
            </label>
            {!p.searchReady && <small>搜索服务待配置</small>}
          </div>
        )}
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
          <span>Enter 发送 · Shift + Enter 换行</span>
          <button
            className="primary"
            aria-label="发送问题"
            disabled={
              p.busy ||
              p.mode === "unavailable" ||
              (p.cooldown ?? 0) > 0 ||
              (!p.message.trim() && !p.image)
            }
          >
            <Send size={16} />
          </button>
        </footer>
      </form>
    </aside>
  );
}
