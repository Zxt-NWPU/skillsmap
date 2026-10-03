import { useEffect, useState } from "react";
const KEY = "skillsmap.ui.agent-split.v1";
export default function useAgentSplit() {
  const [viewport, setViewport] = useState(window.innerWidth);
  const [ratio, setRatio] = useState(() => {
    try {
      const value = Number(localStorage.getItem(KEY));
      return value >= 0.28 && value <= 0.72 ? value : 0.5;
    } catch {
      return 0.5;
    }
  });
  useEffect(() => {
    const resize = () => setViewport(window.innerWidth);
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  useEffect(() => {
    try {
      localStorage.setItem(KEY, String(ratio));
    } catch {
      /* UI preference only. */
    }
  }, [ratio]);
  const minWidth = viewport <= 760 ? viewport : Math.max(360, viewport * 0.28);
  const maxWidth =
    viewport <= 760
      ? viewport
      : Math.max(minWidth, Math.min(viewport * 0.72, viewport - 360));
  const width =
    viewport <= 760
      ? viewport
      : Math.max(minWidth, Math.min(maxWidth, viewport * ratio));
  return {
    width,
    minWidth,
    maxWidth,
    setWidth: (value: number) =>
      setRatio(Math.max(0.28, Math.min(0.72, value / viewport))),
    reset: () => setRatio(0.5),
  };
}
