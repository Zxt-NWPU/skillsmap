import {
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
} from "lucide-react";
type Props = {
  title: string;
  style: string;
  setStyle: (value: string) => void;
  messages: { role: "user" | "assistant"; text: string }[];
  message: string;
  setMessage: (value: string) => void;
  busy: boolean;
  onSend: () => void;
  onClose: () => void;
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
          <strong>SkillsMap Agent</strong>
          <span>模拟对话</span>
        </div>
        <div>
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
        <span>当前讨论</span>
        <strong>{p.title}</strong>
        <small>未接入真实模型</small>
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
            <h2>一起想清楚</h2>
            <p>从一个问题，走向下一步。</p>
            {["这个知识点应该怎么开始学？", "我已有的基础足够吗？"].map(
              (question) => (
                <button key={question} onClick={() => p.setMessage(question)}>
                  {question}
                  <ArrowUpRight size={15} />
                </button>
              ),
            )}
          </div>
        ) : (
          p.messages.map((m, i) => (
            <article className={`chat-bubble ${m.role}`} key={i}>
              <span>{m.role === "assistant" ? "SkillsMap · 模拟" : "你"}</span>
              <p>{m.text}</p>
            </article>
          ))
        )}
        {p.busy && (
          <div className="agent-thinking" role="status">
            <i />
            <i />
            <i />
            正在处理…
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
        <textarea
          ref={input}
          aria-label="向 AI 提问"
          placeholder="告诉我，你卡在哪里了…"
          value={p.message}
          onChange={(e) => p.setMessage(e.target.value)}
          onKeyDown={(e) => {
            if (
              e.key === "Enter" &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault();
              if (!p.busy && p.message.trim()) p.onSend();
            }
          }}
        />
        <footer>
          <span>Enter 发送 · Shift + Enter 换行</span>
          <button
            className="primary"
            aria-label="发送问题"
            disabled={p.busy || !p.message.trim()}
          >
            <Send size={16} />
          </button>
        </footer>
      </form>
    </aside>
  );
}
