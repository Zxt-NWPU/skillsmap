import { useEffect, useState } from "react";
import {
  mapPerformance,
  type MapPerformanceMode,
} from "../../features/skill-map/map-performance";
const KEY = "skillsmap.ui.map-performance.v1",
  EVENT = "skillsmap-map-performance";
function readMode(): MapPerformanceMode {
  try {
    const value = localStorage.getItem(KEY);
    if (value === "economy" || value === "full") return value;
  } catch {
    /* UI preference only. */
  }
  return "auto";
}
export default function useMapPerformance(
  nodes: number,
  edges: number,
  reduced: boolean,
) {
  const [mode, setMode] = useState(readMode),
    [narrow, setNarrow] = useState(() => innerWidth <= 760),
    [hidden, setHidden] = useState(() => document.hidden);
  useEffect(() => {
    const resize = () => setNarrow(innerWidth <= 760),
      visibility = () => setHidden(document.hidden),
      sync = () => setMode(readMode());
    const storage = (e: StorageEvent) => {
      if (e.key === KEY || e.key === null) sync();
    };
    window.addEventListener("resize", resize);
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener(EVENT, sync);
    window.addEventListener("storage", storage);
    return () => {
      window.removeEventListener("resize", resize);
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener(EVENT, sync);
      window.removeEventListener("storage", storage);
    };
  }, []);
  const memory = (navigator as Navigator & { deviceMemory?: number })
    .deviceMemory;
  const lowPower =
    (navigator.hardwareConcurrency > 0 && navigator.hardwareConcurrency <= 4) ||
    Boolean(memory && memory <= 4);
  const setPreference = (value: MapPerformanceMode) => {
    setMode(value);
    try {
      localStorage.setItem(KEY, value);
      window.dispatchEvent(new Event(EVENT));
    } catch {
      /* In-memory preference still works. */
    }
  };
  return {
    ...mapPerformance({
      mode,
      nodes,
      edges,
      narrow,
      lowPower,
      reduced,
      hidden,
    }),
    mode,
    setPreference,
  };
}
