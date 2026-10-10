import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";

export default function ReplyActions({ text }: { text: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
    } catch {
      setState("failed");
    }
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setState("idle"), 2000);
  };
  return (
    <div className="agent-reply-actions">
      <button
        type="button"
        aria-label="复制回复"
        title="复制完整回复"
        onClick={() => void copy()}
      >
        {state === "copied" ? <Check size={14} /> : <Copy size={14} />}
        {state === "copied" ? "已复制" : "复制"}
      </button>
      <span role="status">
        {state === "failed"
          ? "复制失败，请选中文字复制。"
          : state === "copied"
            ? "回复已复制"
            : ""}
      </span>
    </div>
  );
}
