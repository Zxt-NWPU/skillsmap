import { useEffect, useState } from "react";
import { createPortal } from "react-dom";

export default function HoverTooltip({ reduced }: { reduced: boolean }) {
  const [tip, setTip] = useState<{ text: string; x: number; y: number } | null>(
    null,
  );
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let target: HTMLElement | null = null;
    const hide = () => {
      clearTimeout(timer);
      target = null;
      setTip(null);
    };
    const show = (event: Event) => {
      const element = (event.target as Element)?.closest<HTMLElement>(
        "[data-tooltip]",
      );
      if (element === target) return;
      hide();
      if (!element?.dataset.tooltip) return;
      target = element;
      timer = setTimeout(() => {
        if (!element.isConnected) return;
        const box = element.getBoundingClientRect();
        setTip({
          text: element.dataset.tooltip!,
          x: Math.min(box.left + 60, window.innerWidth - 160),
          y: Math.max(12, Math.min(box.top + box.height / 2, innerHeight - 25)),
        });
      }, 160);
    };
    const out = (event: Event) => {
      const next = (event as MouseEvent).relatedTarget;
      if (next instanceof Element && next.closest("[data-tooltip]") === target)
        return;
      hide();
    };
    document.addEventListener("pointerover", show);
    document.addEventListener("focusin", show);
    document.addEventListener("pointerout", out);
    document.addEventListener("focusout", hide);
    document.addEventListener("pointerdown", hide);
    window.addEventListener("resize", hide);
    window.addEventListener("scroll", hide, true);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("pointerover", show);
      document.removeEventListener("focusin", show);
      document.removeEventListener("pointerout", out);
      document.removeEventListener("focusout", hide);
      document.removeEventListener("pointerdown", hide);
      window.removeEventListener("resize", hide);
      window.removeEventListener("scroll", hide, true);
    };
  }, []);
  return tip
    ? createPortal(
        <div
          role="tooltip"
          className="glass-tooltip"
          style={{
            left: tip.x,
            top: tip.y,
            animation: reduced ? "none" : undefined,
          }}
        >
          {tip.text}
        </div>,
        document.body,
      )
    : null;
}
